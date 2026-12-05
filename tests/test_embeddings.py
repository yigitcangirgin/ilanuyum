import math

import numpy as np

import app.embeddings as embeddings
from app.embeddings import EMBEDDING_DIM, LocalEmbedder, build_embedder
from tests.fakes import FakeEmbedder


def test_fake_embedder_is_deterministic_and_normalized():
    fake = FakeEmbedder()
    a, b, c = fake.embed(["Python FastAPI", "python fastapi", "kubernetes"])
    assert len(a) == EMBEDDING_DIM
    assert a == b
    assert math.isclose(sum(x * x for x in a), 1.0, rel_tol=1e-6)
    assert float(np.dot(a, c)) == 0.0
    assert fake.calls == [["Python FastAPI", "python fastapi", "kubernetes"]]


def test_fake_embedder_shared_words_are_similar():
    a, b = FakeEmbedder().embed(["python backend", "python docker"])
    assert float(np.dot(a, b)) > 0


def test_build_embedder_returns_a_singleton():
    assert build_embedder() is build_embedder()
    assert isinstance(build_embedder(), LocalEmbedder)


def test_local_embedder_loads_model_lazily_and_normalizes(monkeypatch):
    created = []

    class FakeTextEmbedding:
        def __init__(self, model_name):
            created.append(model_name)

        def embed(self, texts):
            return (np.array([3.0, 4.0]) for _ in texts)

    monkeypatch.setattr(embeddings, "TextEmbedding", FakeTextEmbedding)
    embedder = LocalEmbedder()
    assert created == []
    vectors = embedder.embed(["a", "b"])
    assert created == [embeddings.MODEL_NAME]
    assert vectors == [[0.6, 0.8], [0.6, 0.8]]
    embedder.embed(["c"])
    assert len(created) == 1


def _gemini_transport(seen: list, status: int = 200):
    import json

    import httpx

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if status != 200:
            return httpx.Response(status, json={"error": {"message": "nope"}})
        body = json.loads(request.content)
        return httpx.Response(
            200, json={"embeddings": [{"values": [3.0, 4.0]} for _ in body["requests"]]}
        )

    return httpx.MockTransport(handler)


def test_gemini_embedder_posts_batch_and_normalizes():
    import json

    from app.embeddings import GeminiEmbedder

    seen: list = []
    embedder = GeminiEmbedder("test-key", transport=_gemini_transport(seen))
    vectors = embedder.embed(["a", "b"])

    assert vectors == [[0.6, 0.8], [0.6, 0.8]]
    (request,) = seen
    assert str(request.url).endswith("models/gemini-embedding-001:batchEmbedContents")
    assert request.headers["x-goog-api-key"] == "test-key"
    body = json.loads(request.content)
    assert [r["content"]["parts"][0]["text"] for r in body["requests"]] == ["a", "b"]
    assert all(r["outputDimensionality"] == EMBEDDING_DIM for r in body["requests"])
    assert all(r["model"] == "models/gemini-embedding-001" for r in body["requests"])


def test_gemini_embedder_splits_batches_of_100():
    from app.embeddings import GeminiEmbedder

    seen: list = []
    vectors = GeminiEmbedder("k", transport=_gemini_transport(seen)).embed(["x"] * 150)
    assert len(vectors) == 150
    assert len(seen) == 2


def test_gemini_embedder_skips_empty_input():
    from app.embeddings import GeminiEmbedder

    seen: list = []
    assert GeminiEmbedder("k", transport=_gemini_transport(seen)).embed([]) == []
    assert seen == []


def test_gemini_embedder_raises_on_http_error():
    import pytest

    from app.embeddings import EmbeddingError, GeminiEmbedder

    with pytest.raises(EmbeddingError):
        GeminiEmbedder("k", transport=_gemini_transport([], status=429)).embed(["a"])


def test_build_embedder_uses_provider_setting(monkeypatch):
    from app.config import settings
    from app.embeddings import GeminiEmbedder

    monkeypatch.setattr(embeddings, "_embedder", None)
    monkeypatch.setattr(settings, "embedding_provider", "gemini")
    monkeypatch.setattr(settings, "gemini_api_key", None)
    monkeypatch.setattr(settings, "openai_api_key", "shared-key")
    built = build_embedder()
    assert isinstance(built, GeminiEmbedder)
    assert built.api_key == "shared-key"
    monkeypatch.setattr(embeddings, "_embedder", None)
