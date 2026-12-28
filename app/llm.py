"""Anthropic and OpenAI clients over plain httpx."""

from typing import Protocol

import httpx

from app.config import settings

ANTHROPIC_URL = "https://api.anthropic.com/v1/messages"
ANTHROPIC_VERSION = "2023-06-01"
OPENAI_URL = "https://api.openai.com/v1/chat/completions"
MAX_OUTPUT_TOKENS = 2048
TRUNCATED = "the model's answer was cut off by the output token limit"


QUOTA_MESSAGE = (
    "The free daily analysis quota is used up. "
    "Free matching still works; try the analysis again tomorrow."
)


class LLMError(Exception):
    """The provider failed or returned something unusable."""


class LLMQuotaError(LLMError):
    """The provider refused the call because a rate limit or quota is used up."""


class LLMClient(Protocol):
    model: str

    def complete(self, system: str, user: str) -> str:
        """Return the model's text answer for one system + user prompt."""
        ...

    def close(self) -> None: ...


class _HttpClientMixin:
    _http: httpx.Client

    def close(self) -> None:
        self._http.close()


class AnthropicClient(_HttpClientMixin):
    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.model = model
        self._http = httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={
                "x-api-key": api_key,
                "anthropic-version": ANTHROPIC_VERSION,
                "content-type": "application/json",
            },
        )

    def complete(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "temperature": 0,
            "system": system,
            "messages": [{"role": "user", "content": user}],
        }
        data = _post_json(self._http, ANTHROPIC_URL, payload)
        if data.get("stop_reason") == "max_tokens":
            raise LLMError(TRUNCATED)
        try:
            return "".join(
                block["text"] for block in data["content"] if block.get("type") == "text"
            )
        except (KeyError, TypeError) as exc:
            raise LLMError("unexpected Anthropic response shape") from exc


class OpenAIClient(_HttpClientMixin):
    def __init__(
        self,
        api_key: str,
        model: str,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
        base_url: str | None = None,
        json_mode: bool = True,
    ) -> None:
        self.model = model
        self.url = f"{base_url.rstrip('/')}/chat/completions" if base_url else OPENAI_URL
        self.json_mode = json_mode
        self._http = httpx.Client(
            timeout=timeout,
            transport=transport,
            headers={"authorization": f"Bearer {api_key}", "content-type": "application/json"},
        )

    def complete(self, system: str, user: str) -> str:
        payload = {
            "model": self.model,
            "max_tokens": MAX_OUTPUT_TOKENS,
            "temperature": 0,
            "messages": [
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
        }
        if self.json_mode:
            payload["response_format"] = {"type": "json_object"}
        data = _post_json(self._http, self.url, payload)
        try:
            choice = data["choices"][0]
            if choice.get("finish_reason") == "length":
                raise LLMError(TRUNCATED)
            return choice["message"]["content"]
        except (KeyError, IndexError, TypeError) as exc:
            raise LLMError("unexpected OpenAI response shape") from exc


def _post_json(http: httpx.Client, url: str, payload: dict) -> dict:
    try:
        response = http.post(url, json=payload)
    except httpx.HTTPError as exc:
        raise LLMError(f"could not reach the LLM provider: {exc.__class__.__name__}") from exc
    if response.status_code == 429:
        raise LLMQuotaError(QUOTA_MESSAGE)
    if response.status_code != 200:
        raise LLMError(f"LLM provider returned HTTP {response.status_code}")
    try:
        data = response.json()
    except ValueError as exc:
        raise LLMError("LLM provider returned invalid JSON") from exc
    if not isinstance(data, dict):
        raise LLMError("unexpected LLM provider response shape")
    return data


def _api_key() -> str | None:
    if settings.llm_provider == "anthropic":
        return settings.anthropic_api_key
    return settings.openai_api_key


def llm_is_configured() -> bool:
    return bool(_api_key())


def build_llm_client() -> AnthropicClient | OpenAIClient | None:
    key = _api_key()
    if not key:
        return None
    model = settings.resolved_llm_model
    timeout = settings.llm_timeout_seconds
    if settings.llm_provider == "anthropic":
        return AnthropicClient(key, model, timeout)
    return OpenAIClient(
        key, model, timeout, base_url=settings.llm_base_url, json_mode=settings.llm_json_mode
    )
