"""CV <-> job posting match analysis: endpoint, parsing and LLM clients."""

import json
from collections.abc import Callable
from typing import Any

import httpx
import pytest
from fakes import CV, JOB, VALID_ANSWER, FakeLLM, make_pdf
from fastapi.testclient import TestClient
from kombu.exceptions import OperationalError
from sqlalchemy import select

import app.tasks as tasks
from app.config import settings
from app.llm import (
    QUOTA_MESSAGE,
    AnthropicClient,
    LLMError,
    LLMQuotaError,
    OpenAIClient,
    build_llm_client,
)
from app.matching import SYSTEM_PROMPT, analyse_match, parse_match_result
from app.models import Chunk, MatchAnalysis
from app.schemas import CV_TEXT_MAX


@pytest.fixture
def use_llm(monkeypatch: pytest.MonkeyPatch) -> Callable[..., FakeLLM]:
    def _install(*answers: str | LLMError) -> FakeLLM:
        fake = FakeLLM(*answers)
        monkeypatch.setattr(settings, "llm_provider", "anthropic")
        monkeypatch.setattr(settings, "anthropic_api_key", "test-key")
        monkeypatch.setattr(tasks, "llm_factory", lambda: fake)
        return fake

    return _install


def _match(client: TestClient, headers: dict[str, str], app_id: int, **body: Any):
    return client.post(
        f"/applications/{app_id}/match", json={"cv_text": CV, **body}, headers=headers
    )


def _get(client: TestClient, headers: dict[str, str], app_id: int, match_id: int):
    return client.get(f"/applications/{app_id}/matches/{match_id}", headers=headers)


def test_match_is_accepted_and_runs_in_background(client, auth_headers, make_application, use_llm):
    fake = use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)

    response = _match(client, auth_headers, application["id"])

    assert response.status_code == 202, response.text
    match_id = response.json()["id"]
    body = _get(client, auth_headers, application["id"], match_id).json()
    assert body["status"] == "done"
    assert body["score"] == 72
    assert body["missing_skills"] == ["Kubernetes"]
    assert body["model"] == "fake-model"
    assert body["application_id"] == application["id"]
    assert body["error"] is None
    system, user = fake.calls[0]
    assert system == SYSTEM_PROMPT
    assert "<cv>" in user and "<job_posting>" in user and "Kubernetes" in user


def test_match_response_never_contains_cv_text(client, auth_headers, make_application, use_llm):
    use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)

    response = _match(client, auth_headers, application["id"])
    single = _get(client, auth_headers, application["id"], response.json()["id"])
    history = client.get(f"/applications/{application['id']}/matches", headers=auth_headers)

    assert "cv_text" not in response.json()
    assert "cv_text" not in single.json()
    assert all("cv_text" not in item for item in history.json())


def test_job_description_in_request_is_saved(client, auth_headers, make_application, use_llm):
    use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers)

    response = _match(client, auth_headers, application["id"], job_description=JOB)

    assert response.status_code == 202
    saved = client.get(f"/applications/{application['id']}", headers=auth_headers).json()
    assert saved["job_description"] == JOB.strip()


def test_job_description_is_kept_when_analysis_fails(
    client, auth_headers, make_application, use_llm
):
    use_llm()
    application = make_application(auth_headers)

    _match(client, auth_headers, application["id"], job_description=JOB)

    saved = client.get(f"/applications/{application['id']}", headers=auth_headers).json()
    assert saved["job_description"] == JOB.strip()


def test_missing_job_description_returns_422(client, auth_headers, make_application, use_llm):
    fake = use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers)

    response = _match(client, auth_headers, application["id"])

    assert response.status_code == 422
    assert fake.calls == []


def test_short_cv_is_rejected(client, auth_headers, make_application, use_llm):
    use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)

    response = client.post(
        f"/applications/{application['id']}/match",
        json={"cv_text": "too short"},
        headers=auth_headers,
    )

    assert response.status_code == 422


def test_other_users_application_returns_404(
    client, auth_headers, other_auth_headers, make_application, use_llm
):
    fake = use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)
    match_id = _match(client, auth_headers, application["id"]).json()["id"]
    calls_before = len(fake.calls)

    assert _match(client, other_auth_headers, application["id"]).status_code == 404
    lists = client.get(f"/applications/{application['id']}/matches", headers=other_auth_headers)
    assert lists.status_code == 404
    assert _get(client, other_auth_headers, application["id"], match_id).status_code == 404
    assert len(fake.calls) == calls_before


def test_match_of_another_application_returns_404(client, auth_headers, make_application, use_llm):
    use_llm(json.dumps(VALID_ANSWER))
    first = make_application(auth_headers, job_description=JOB)
    second = make_application(auth_headers, job_description=JOB)
    match_id = _match(client, auth_headers, first["id"]).json()["id"]

    assert _get(client, auth_headers, second["id"], match_id).status_code == 404


def test_match_requires_authentication(client, make_application, auth_headers, use_llm):
    use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)

    assert (
        client.post(f"/applications/{application['id']}/match", json={"cv_text": CV}).status_code
        == 401
    )


def test_invalid_answer_is_retried_once(client, auth_headers, make_application, use_llm):
    fake = use_llm("Sure! Here is my analysis: not json", json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)

    match_id = _match(client, auth_headers, application["id"]).json()["id"]

    assert _get(client, auth_headers, application["id"], match_id).json()["status"] == "done"
    assert len(fake.calls) == 2


def test_invalid_answers_mark_the_analysis_failed(client, auth_headers, make_application, use_llm):
    bad = json.dumps({**VALID_ANSWER, "score": 250})
    use_llm(bad, bad)
    application = make_application(auth_headers, job_description=JOB)

    response = _match(client, auth_headers, application["id"])

    assert response.status_code == 202
    body = _get(client, auth_headers, application["id"], response.json()["id"]).json()
    assert body["status"] == "failed"
    assert body["error"]
    assert body["score"] is None


def test_provider_error_marks_the_analysis_failed(client, auth_headers, make_application, use_llm):
    use_llm(LLMError("HTTP 500"), LLMError("HTTP 500"), LLMError("HTTP 500"))
    application = make_application(auth_headers, job_description=JOB)

    match_id = _match(client, auth_headers, application["id"]).json()["id"]

    body = _get(client, auth_headers, application["id"], match_id).json()
    assert body["status"] == "failed"
    assert body["error"] == "HTTP 500"


def test_queue_down_returns_503_and_marks_failed(
    client, auth_headers, make_application, use_llm, monkeypatch
):
    fake = use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)

    def broker_down(*args: Any, **kwargs: Any) -> None:
        raise OperationalError("connection refused")

    monkeypatch.setattr(tasks.run_match_analysis, "delay", broker_down)

    response = _match(client, auth_headers, application["id"])

    assert response.status_code == 503
    history = client.get(f"/applications/{application['id']}/matches", headers=auth_headers)
    assert [item["status"] for item in history.json()] == ["failed"]
    assert fake.calls == []


def test_history_is_newest_first(client, auth_headers, make_application, use_llm):
    use_llm(json.dumps(VALID_ANSWER), json.dumps({**VALID_ANSWER, "score": 90}))
    application = make_application(auth_headers, job_description=JOB)
    _match(client, auth_headers, application["id"])
    _match(client, auth_headers, application["id"])

    history = client.get(f"/applications/{application['id']}/matches", headers=auth_headers)

    assert history.status_code == 200
    assert [item["score"] for item in history.json()] == [90, 72]


def test_deleting_application_deletes_its_analyses(client, auth_headers, make_application, use_llm):
    use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)
    _match(client, auth_headers, application["id"])

    response = client.delete(f"/applications/{application['id']}", headers=auth_headers)

    assert response.status_code == 204
    assert (
        client.get(f"/applications/{application['id']}/matches", headers=auth_headers).status_code
        == 404
    )


def test_without_api_key_returns_503(client, auth_headers, make_application, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "openai_api_key", None)
    application = make_application(auth_headers, job_description=JOB)

    assert _match(client, auth_headers, application["id"]).status_code == 503
    history = client.get(f"/applications/{application['id']}/matches", headers=auth_headers)
    assert history.json() == []


def test_unknown_application_returns_404_even_without_api_key(client, auth_headers, monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "openai_api_key", None)

    assert _match(client, auth_headers, 9999).status_code == 404


def test_parse_accepts_json_wrapped_in_text_or_code_fence():
    raw = "```json\n" + json.dumps(VALID_ANSWER) + "\n```"
    assert parse_match_result(raw).score == 72


@pytest.mark.parametrize(
    "raw",
    [
        "no json here",
        "{not valid json}",
        json.dumps({**VALID_ANSWER, "score": -1}),
        json.dumps({k: v for k, v in VALID_ANSWER.items() if k != "summary"}),
    ],
)
def test_parse_rejects_bad_answers(raw):
    with pytest.raises(ValueError):
        parse_match_result(raw)


def test_the_model_is_told_the_language_first_and_last():
    llm = FakeLLM(json.dumps({"language": "English", **VALID_ANSWER}))
    result = analyse_match(llm, "cv", "job", "Dev", "Acme")
    system, user = llm.calls[0]
    assert system.index('"language"') < system.index('"score"')
    assert user.endswith("Write the answer in the language of the job posting.")
    assert result.summary


def test_analyse_match_gives_up_after_two_bad_answers():
    fake = FakeLLM("nope", "still nope")
    with pytest.raises(LLMError):
        analyse_match(fake, CV, JOB, "Backend Developer", "Acme")
    assert len(fake.calls) == 2


def _transport(status: int, body: dict, seen: list[httpx.Request]) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(status, json=body)

    return httpx.MockTransport(handler)


def test_anthropic_client_request_and_response():
    seen: list[httpx.Request] = []
    body = {"content": [{"type": "text", "text": '{"score": 1}'}]}
    client = AnthropicClient("key-123", "claude-test", transport=_transport(200, body, seen))

    assert client.complete("sys", "hello") == '{"score": 1}'
    request = seen[0]
    assert str(request.url) == "https://api.anthropic.com/v1/messages"
    assert request.headers["x-api-key"] == "key-123"
    assert request.headers["anthropic-version"] == "2023-06-01"
    sent = json.loads(request.content)
    assert sent["model"] == "claude-test"
    assert sent["system"] == "sys"
    assert sent["messages"] == [{"role": "user", "content": "hello"}]


def test_openai_client_request_and_response():
    seen: list[httpx.Request] = []
    body = {"choices": [{"message": {"content": '{"score": 2}'}}]}
    client = OpenAIClient("key-456", "gpt-test", transport=_transport(200, body, seen))

    assert client.complete("sys", "hello") == '{"score": 2}'
    request = seen[0]
    assert str(request.url) == "https://api.openai.com/v1/chat/completions"
    assert request.headers["authorization"] == "Bearer key-456"
    sent = json.loads(request.content)
    assert sent["response_format"] == {"type": "json_object"}
    assert sent["messages"][0] == {"role": "system", "content": "sys"}


@pytest.mark.parametrize("client_cls", [AnthropicClient, OpenAIClient])
def test_clients_raise_llm_error_on_http_error(client_cls):
    client = client_cls("k", "m", transport=_transport(500, {"error": "server error"}, []))
    with pytest.raises(LLMError, match="500"):
        client.complete("sys", "hello")


@pytest.mark.parametrize("client_cls", [AnthropicClient, OpenAIClient])
def test_clients_raise_llm_error_on_unexpected_shape(client_cls):
    client = client_cls("k", "m", transport=_transport(200, {"unexpected": True}, []))
    with pytest.raises(LLMError):
        client.complete("sys", "hello")


@pytest.mark.parametrize("client_cls", [AnthropicClient, OpenAIClient])
def test_clients_ask_for_enough_output_tokens(client_cls):
    seen: list[httpx.Request] = []
    body = {
        "content": [{"type": "text", "text": "{}"}],
        "choices": [{"message": {"content": "{}"}}],
    }
    client_cls("k", "m", transport=_transport(200, body, seen)).complete("sys", "hello")
    assert json.loads(seen[0].content)["max_tokens"] >= 2048


def test_anthropic_truncated_answer_raises_clear_error():
    body = {"content": [{"type": "text", "text": '{"score": 7'}], "stop_reason": "max_tokens"}
    client = AnthropicClient("k", "m", transport=_transport(200, body, []))
    with pytest.raises(LLMError, match="cut off"):
        client.complete("sys", "hello")


def test_openai_truncated_answer_raises_clear_error():
    body = {"choices": [{"message": {"content": '{"score": 7'}, "finish_reason": "length"}]}
    client = OpenAIClient("k", "m", transport=_transport(200, body, []))
    with pytest.raises(LLMError, match="cut off"):
        client.complete("sys", "hello")


def test_parse_ignores_braces_after_the_json_object():
    raw = json.dumps(VALID_ANSWER) + "\nNote: skills like {Docker} were inferred."
    assert parse_match_result(raw).score == 72


def test_parse_skips_braces_before_the_json_object():
    raw = "Here is {my} analysis:\n" + json.dumps(VALID_ANSWER)
    assert parse_match_result(raw).score == 72


def test_parse_trims_over_long_items_instead_of_failing():
    answer = {
        **VALID_ANSWER,
        "missing_skills": ["x" * 140],
        "suggestions": [f"suggestion {i}" for i in range(14)],
    }
    result = parse_match_result(json.dumps(answer))
    assert result.missing_skills == ["x" * 99 + "…"]
    assert len(result.suggestions) == 10


@pytest.mark.parametrize(
    ("provider", "key_field", "client_cls"),
    [
        ("anthropic", "anthropic_api_key", AnthropicClient),
        ("openai", "openai_api_key", OpenAIClient),
    ],
)
def test_build_llm_client_uses_selected_provider(monkeypatch, provider, key_field, client_cls):
    monkeypatch.setattr(settings, "llm_provider", provider)
    monkeypatch.setattr(settings, key_field, "key")
    llm = build_llm_client()
    assert isinstance(llm, client_cls)
    llm.close()


def test_build_llm_client_without_key_returns_none(monkeypatch):
    monkeypatch.setattr(settings, "anthropic_api_key", None)
    monkeypatch.setattr(settings, "openai_api_key", None)
    assert build_llm_client() is None


def test_job_description_in_match_request_updates_skills(
    client, auth_headers, make_application, use_llm
):
    use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers)

    _match(client, auth_headers, application["id"], job_description=JOB)

    saved = client.get(f"/applications/{application['id']}", headers=auth_headers).json()
    assert saved["skills"] == ["FastAPI", "Kubernetes", "PostgreSQL"]


@pytest.mark.parametrize("client_cls", [AnthropicClient, OpenAIClient])
def test_clients_raise_llm_error_on_non_object_json(client_cls):
    client = client_cls("k", "m", transport=_transport(200, ["not", "an", "object"], []))
    with pytest.raises(LLMError):
        client.complete("sys", "hello")


# ---------- uploaded CV and cited chunks ----------

PDF_CV = "\n".join(
    [
        "Python backend developer with five years of experience.",
        "Built REST APIs with FastAPI and SQLAlchemy on PostgreSQL.",
        "Deployed services with Docker and wrote tests with pytest.",
    ]
)
PDF_JOB = "\n".join(
    [
        "We need a backend developer with FastAPI and PostgreSQL experience.",
        "Kubernetes and Docker knowledge is a strong plus for this role.",
    ]
)


def _upload_cv(client: TestClient, headers: dict[str, str]) -> None:
    response = client.post(
        "/me/cv", files={"file": ("cv.pdf", make_pdf(PDF_CV), "application/pdf")}, headers=headers
    )
    assert response.status_code == 202, response.text


def _chunks(session_maker, **where: Any) -> list[Chunk]:
    with session_maker() as db:
        return list(db.scalars(select(Chunk).filter_by(**where).order_by(Chunk.id)).all())


def _post(client: TestClient, headers: dict[str, str], app_id: int, **body: Any):
    return client.post(f"/applications/{app_id}/match", json=body, headers=headers)


def test_match_uses_uploaded_cv_when_cv_text_missing(
    client, auth_headers, make_application, use_llm
):
    fake = use_llm(json.dumps(VALID_ANSWER))
    _upload_cv(client, auth_headers)
    application = make_application(auth_headers, job_description=PDF_JOB)

    response = _post(client, auth_headers, application["id"])

    assert response.status_code == 202, response.text
    assert "FastAPI and SQLAlchemy on PostgreSQL" in fake.calls[0][1]


def test_match_without_cv_or_cv_text_returns_422(client, auth_headers, make_application, use_llm):
    fake = use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)

    response = _post(client, auth_headers, application["id"])

    assert response.status_code == 422
    assert response.json()["detail"] == "Upload a CV or send cv_text"
    assert fake.calls == []


def test_prompt_lists_chunk_ids_when_indexed(
    client, auth_headers, make_application, use_llm, session_maker
):
    fake = use_llm(json.dumps(VALID_ANSWER))
    _upload_cv(client, auth_headers)
    application = make_application(auth_headers, job_description=PDF_JOB)

    _post(client, auth_headers, application["id"])

    prompt = fake.calls[0][1]
    for chunk in _chunks(session_maker):
        assert f"[C{chunk.id}] {chunk.text}" in prompt


def test_prompt_without_indexed_cv_has_no_chunk_blocks(
    client, auth_headers, make_application, use_llm
):
    fake = use_llm(json.dumps(VALID_ANSWER))
    application = make_application(auth_headers, job_description=JOB)

    _match(client, auth_headers, application["id"])

    assert "[C" not in fake.calls[0][1]


def test_pasted_cv_text_skips_uploaded_cv_chunks(client, auth_headers, make_application, use_llm):
    fake = use_llm(json.dumps(VALID_ANSWER))
    _upload_cv(client, auth_headers)
    application = make_application(auth_headers, job_description=PDF_JOB)

    response = _post(client, auth_headers, application["id"], cv_text=CV)

    assert response.status_code == 202, response.text
    prompt = fake.calls[0][1]
    assert "<cv_chunks>" not in prompt
    assert "<posting_chunks>" not in prompt
    body = _get(client, auth_headers, application["id"], response.json()["id"]).json()
    assert body["evidence"] == []


def test_prompt_keeps_only_the_eight_most_relevant_chunks(
    client, auth_headers, make_application, use_llm, session_maker
):
    fake = use_llm(json.dumps(VALID_ANSWER))
    many = "\n".join(f"Line number {i} about topic{i} and tools{i} used daily." for i in range(12))
    client.post(
        "/me/cv",
        files={"file": ("cv.pdf", make_pdf(many), "application/pdf")},
        headers=auth_headers,
    )
    application = make_application(auth_headers, job_description=many)

    _post(client, auth_headers, application["id"])

    assert fake.calls[0][1].count("[C") == 16


def test_unknown_chunk_ids_are_dropped(
    client, auth_headers, other_auth_headers, make_application, use_llm, session_maker
):
    _upload_cv(client, auth_headers)
    _upload_cv(client, other_auth_headers)
    application = make_application(auth_headers, job_description=PDF_JOB)
    own = _chunks(session_maker, application_id=application["id"])[0]
    foreign = _chunks(session_maker, owner_id=2)[0]
    answer = {
        **VALID_ANSWER,
        "evidence": [
            {"skill": "FastAPI", "chunk_id": f"C{own.id}"},
            {"skill": "X", "chunk_id": "C99999"},
            {"skill": "Y", "chunk_id": f"C{foreign.id}"},
            {"skill": "Z", "chunk_id": "nonsense"},
            {"skill": "W", "chunk_id": 12},
            "garbage",
        ],
    }
    use_llm(json.dumps(answer))

    response = _post(client, auth_headers, application["id"])

    body = _get(client, auth_headers, application["id"], response.json()["id"]).json()
    assert [e["chunk_id"] for e in body["evidence"]] == [f"C{own.id}"]


def test_evidence_text_is_resolved_from_chunks(
    client, auth_headers, make_application, use_llm, session_maker
):
    _upload_cv(client, auth_headers)
    application = make_application(auth_headers, job_description=PDF_JOB)
    cv_chunk = _chunks(session_maker, application_id=None)[0]
    answer = {
        **VALID_ANSWER,
        "evidence": [{"skill": "Python", "chunk_id": f"C{cv_chunk.id}", "text": "invented"}],
    }
    use_llm(json.dumps(answer))

    response = _post(client, auth_headers, application["id"])

    body = _get(client, auth_headers, application["id"], response.json()["id"]).json()
    assert body["evidence"] == [
        {"skill": "Python", "chunk_id": f"C{cv_chunk.id}", "text": cv_chunk.text}
    ]


def test_other_users_chunks_never_reach_the_prompt(
    client, auth_headers, other_auth_headers, make_application, use_llm, session_maker
):
    fake = use_llm(json.dumps(VALID_ANSWER))
    client.post(
        "/me/cv",
        files={
            "file": (
                "cv.pdf",
                make_pdf("Secret chef who bakes sourdough bread."),
                "application/pdf",
            )
        },
        headers=other_auth_headers,
    )
    _upload_cv(client, auth_headers)
    application = make_application(auth_headers, job_description=PDF_JOB)
    foreign = _chunks(session_maker, owner_id=2)

    with session_maker() as db:
        db.add(
            Chunk(
                owner_id=2,
                application_id=application["id"],
                position=9,
                text="Leaked posting chunk from another user",
                embedding=foreign[0].embedding,
            )
        )
        db.commit()
    _post(client, auth_headers, application["id"])

    prompt = fake.calls[0][1]
    assert "sourdough" not in prompt and "Leaked" not in prompt


def test_old_analyses_without_evidence_still_serialize(
    client, auth_headers, make_application, session_maker
):
    application = make_application(auth_headers)
    with session_maker() as db:
        db.add(MatchAnalysis(application_id=application["id"], status="done", model="m"))
        db.commit()

    history = client.get(f"/applications/{application['id']}/matches", headers=auth_headers)

    assert history.json()[0]["evidence"] == []


def test_uploaded_cv_text_is_capped_in_the_prompt(client, auth_headers, make_application, use_llm):
    fake = use_llm(json.dumps(VALID_ANSWER))
    long_cv = "\n".join(
        f"Worked on project number {i} using Python and FastAPI." for i in range(700)
    )
    files = {"file": ("cv.pdf", make_pdf(long_cv), "application/pdf")}
    assert client.post("/me/cv", files=files, headers=auth_headers).status_code == 202
    application = make_application(auth_headers, job_description=PDF_JOB)

    _post(client, auth_headers, application["id"])

    prompt = fake.calls[0][1]
    cv_part = prompt.split("<cv>\n", 1)[1].split("\n</cv>", 1)[0]
    assert len(long_cv) > CV_TEXT_MAX
    assert 0 < len(cv_part) <= CV_TEXT_MAX


GEMINI_BASE = "https://generativelanguage.googleapis.com/v1beta/openai/"
OK_BODY = {"choices": [{"message": {"content": "{}"}, "finish_reason": "stop"}]}


def test_openai_client_uses_base_url():
    seen: list[httpx.Request] = []
    client = OpenAIClient("k", "m", transport=_transport(200, OK_BODY, seen), base_url=GEMINI_BASE)
    client.complete("s", "u")
    assert str(seen[0].url) == GEMINI_BASE + "chat/completions"


def test_openai_client_json_mode_off_omits_response_format():
    seen: list[httpx.Request] = []
    client = OpenAIClient("k", "m", transport=_transport(200, OK_BODY, seen), json_mode=False)
    client.complete("s", "u")
    assert "response_format" not in json.loads(seen[0].content)


def test_build_llm_client_passes_base_url_and_json_mode(monkeypatch):
    monkeypatch.setattr(settings, "llm_provider", "openai")
    monkeypatch.setattr(settings, "openai_api_key", "k")
    monkeypatch.setattr(settings, "llm_base_url", "https://example.test/v1")
    monkeypatch.setattr(settings, "llm_json_mode", False)
    client = build_llm_client()
    assert isinstance(client, OpenAIClient)
    assert client.url == "https://example.test/v1/chat/completions"
    assert client.json_mode is False


def test_post_json_429_raises_quota_error():
    client = OpenAIClient("k", "m", transport=_transport(429, {"error": "quota"}, []))
    with pytest.raises(LLMQuotaError, match="quota is used up"):
        client.complete("s", "u")


def test_quota_error_fails_without_retry(client, auth_headers, make_application, use_llm):
    fake = use_llm(LLMQuotaError(QUOTA_MESSAGE), VALID_ANSWER)
    application = make_application(auth_headers, job_description=JOB)

    match_id = _match(client, auth_headers, application["id"]).json()["id"]

    body = _get(client, auth_headers, application["id"], match_id).json()
    assert body["status"] == "failed"
    assert body["error"] == QUOTA_MESSAGE
    assert len(fake.calls) == 1


def test_daily_limit_is_shared_by_all_users(
    client, auth_headers, other_auth_headers, make_application, use_llm, monkeypatch
):
    use_llm(VALID_ANSWER, VALID_ANSWER)
    monkeypatch.setattr(settings, "match_daily_limit", 1)
    first = make_application(auth_headers, job_description=JOB)
    second = make_application(other_auth_headers, job_description=JOB)

    assert _match(client, auth_headers, first["id"]).status_code == 202
    response = _match(client, other_auth_headers, second["id"])

    assert response.status_code == 429
    assert "daily analysis limit" in response.json()["detail"]
    assert "Retry-After" in response.headers
