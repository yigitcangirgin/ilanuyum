"""Requirement coverage score between a job posting and a CV."""

from dataclasses import dataclass

import numpy as np

from app.config import settings

COVER_THRESHOLD = 0.55
# Gemini vectors sit closer together (unrelated text ~0.80, matches ~0.84-0.90),
# so the cut-off was measured separately on real postings.
GEMINI_COVER_THRESHOLD = 0.835


def cover_threshold() -> float:
    """The cut-off that fits the configured embedding model."""
    if settings.embedding_provider == "gemini":
        return GEMINI_COVER_THRESHOLD
    return COVER_THRESHOLD


@dataclass(frozen=True)
class Evidence:
    requirement: str
    cv_text: str
    similarity: float
    covered: bool


@dataclass(frozen=True)
class Coverage:
    score: int
    covered: int
    total: int
    evidence: list[Evidence]


def _unit(rows: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(rows, axis=1, keepdims=True)
    norms[norms == 0] = 1.0
    return rows / norms


def best_similarities(rows: list[list[float]], others: list[list[float]]) -> list[float]:
    """For each row, its highest cosine similarity to any of the other vectors."""
    if not rows or not others:
        return [0.0] * len(rows)
    sims = _unit(np.array(rows, dtype=float)) @ _unit(np.array(others, dtype=float)).T
    return [float(v) for v in sims.max(axis=1)]


def coverage(
    requirements: list[tuple[str, list[float]]],
    cv: list[tuple[str, list[float]]],
    threshold: float = COVER_THRESHOLD,
) -> Coverage:
    if not requirements or not cv:
        return Coverage(0, 0, len(requirements), [])
    reqs = _unit(np.array([v for _, v in requirements], dtype=float))
    chunks = _unit(np.array([v for _, v in cv], dtype=float))
    sims = reqs @ chunks.T
    best = sims.argmax(axis=1)
    best_sim = sims.max(axis=1)
    evidence = [
        Evidence(
            requirements[i][0],
            cv[int(best[i])][0],
            float(best_sim[i]),
            bool(best_sim[i] >= threshold),
        )
        for i in range(len(requirements))
    ]
    evidence.sort(key=lambda e: e.similarity, reverse=True)
    covered = int((best_sim >= threshold).sum())
    total = len(requirements)
    return Coverage(round(100 * covered / total), covered, total, evidence)
