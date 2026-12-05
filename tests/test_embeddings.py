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
