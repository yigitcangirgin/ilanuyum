"""Sentence embeddings: a local model, or the Gemini API for small hosted machines."""

from typing import Any, Protocol

import httpx
import numpy as np

from app.config import settings

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBEDDING_DIM = 384

GEMINI_MODEL = "models/gemini-embedding-001"
GEMINI_URL = f"https://generativelanguage.googleapis.com/v1beta/{GEMINI_MODEL}:batchEmbedContents"
GEMINI_BATCH = 100


class EmbeddingError(Exception):
    """The embedding service could not produce vectors."""


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


def _normalize(vectors: Any) -> list[list[float]]:
    array = np.array(vectors, dtype=float)
    norms = np.linalg.norm(array, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return (array / norms).tolist()


def TextEmbedding(model_name: str) -> Any:  # noqa: N802 - stands in for the fastembed class
    # Imported on first use so a hosted instance using the API never loads the model runtime.
    from fastembed import TextEmbedding as _TextEmbedding

    return _TextEmbedding(model_name=model_name)


class LocalEmbedder:
    def __init__(self) -> None:
        self._model: Any = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self._model is None:
            self._model = TextEmbedding(model_name=MODEL_NAME)
        return _normalize(list(self._model.embed(texts)))


class GeminiEmbedder:
    """Gemini embeddings cut to EMBEDDING_DIM, so stored vectors keep the same size."""

    def __init__(
        self,
        api_key: str,
        timeout: float = 30.0,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self.api_key = api_key
        self._http = httpx.Client(timeout=timeout, transport=transport)

    def embed(self, texts: list[str]) -> list[list[float]]:
        vectors: list[list[float]] = []
        for start in range(0, len(texts), GEMINI_BATCH):
            vectors.extend(self._embed_batch(texts[start : start + GEMINI_BATCH]))
        return _normalize(vectors) if vectors else []

    def _embed_batch(self, texts: list[str]) -> list[list[float]]:
        body = {
            "requests": [
                {
                    "model": GEMINI_MODEL,
                    "content": {"parts": [{"text": text}]},
                    "taskType": "SEMANTIC_SIMILARITY",
                    "outputDimensionality": EMBEDDING_DIM,
                }
                for text in texts
            ]
        }
        try:
            response = self._http.post(
                GEMINI_URL, json=body, headers={"x-goog-api-key": self.api_key}
            )
            response.raise_for_status()
            return [item["values"] for item in response.json()["embeddings"]]
        except (httpx.HTTPError, KeyError, TypeError, ValueError) as exc:
            raise EmbeddingError(f"Gemini embedding request failed: {exc}") from exc


_embedder: Embedder | None = None


def build_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        if settings.embedding_provider == "gemini":
            _embedder = GeminiEmbedder(settings.gemini_api_key or settings.openai_api_key or "")
        else:
            _embedder = LocalEmbedder()
    return _embedder
