"""Local sentence embeddings."""

from typing import Protocol

import numpy as np
from fastembed import TextEmbedding

MODEL_NAME = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
EMBEDDING_DIM = 384


class Embedder(Protocol):
    def embed(self, texts: list[str]) -> list[list[float]]: ...


class LocalEmbedder:
    def __init__(self) -> None:
        self._model: TextEmbedding | None = None

    def embed(self, texts: list[str]) -> list[list[float]]:
        if not texts:
            return []
        if self._model is None:
            self._model = TextEmbedding(model_name=MODEL_NAME)
        vectors = np.array(list(self._model.embed(texts)), dtype=float)
        norms = np.linalg.norm(vectors, axis=1, keepdims=True)
        norms[norms == 0] = 1.0
        return (vectors / norms).tolist()


_embedder: LocalEmbedder | None = None


def build_embedder() -> Embedder:
    global _embedder
    if _embedder is None:
        _embedder = LocalEmbedder()
    return _embedder
