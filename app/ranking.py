"""Requirement coverage score between a job posting and a CV."""

import re
from dataclasses import dataclass

import numpy as np

from app.chunking import is_heading
from app.config import settings
from app.skills import SKILL_PATTERNS, extract, shown_skills

COVER_THRESHOLD = 0.55
# Gemini vectors sit closer together (unrelated text ~0.80, matches ~0.84-0.90),
# so the cut-off was measured separately on real postings.
GEMINI_COVER_THRESHOLD = 0.835
# In a short line such as "Run background jobs on Celery" a named skill is the requirement itself.
SHORT_LINE_WORDS = 10
# A longer line may mention a skill in passing, so it must also be somewhat close to the CV.
SKILL_MIN_SIMILARITY = 0.45
GEMINI_SKILL_MIN_SIMILARITY = 0.80

_I = re.IGNORECASE
# Lines that describe the job, the team or the company rather than what the candidate needs.
_NOT_REQUIREMENT = re.compile(
    r"^(?:(?:we|wij|wir)(?!\s+(?:require|expect|need|erwarten|verwachten|vragen)\b)|"
    r"we're|our|onze|ons|unser\w*|"
    r"you will|you'll|je gaat|jij gaat|du wirst|"
    r"(?:you|je|jij|du)\s+(?!have\b|bring\b|are\b|know\b|speak\b|can\b|hold\b|must\b|should\b|need\b|possess\b|(?:already|also|ideally)\b|"
    r"hebt\b|heb\b|bent\b|beschikt\b|spreekt\b|kent\b|kunt\b|moet\b|beheerst\b|"
    r"hast\b|bist\b|bringst\b|verfügst\b|sprichst\b|kennst\b|kannst\b|musst\b|solltest\b|besitzt\b|beherrschst\b)\w+)\b",
    _I,
)
# "Join the team behind our product": about the job, unless it also names a skill.
_ABOUT_US = re.compile(
    r"^(?:join|help|build|shape|grow|work(?!\s+(?:experience|permit)))\b.*\bour\b", _I
)
# Asks for nothing, so no CV can miss it.
_NO_EXPERIENCE = re.compile(
    r"^(?:no|keine?|geen)\s+(?:[\w-]+\s+){0,3}(?:experience|\w*erfahrung|ervaring)\b"
    r"(?!.*\b(?:but|however|aber|jedoch|sondern|maar|echter)\b)",
    _I,
)
_ANY_OF = re.compile(r"\b(?:or|oder|veya|ya da)\b", _I)


def cover_threshold() -> float:
    """The cut-off that fits the configured embedding model."""
    if settings.embedding_provider == "gemini":
        return GEMINI_COVER_THRESHOLD
    return COVER_THRESHOLD


def skill_min_similarity() -> float:
    """How close a line must be before a skill named in both texts counts."""
    if settings.embedding_provider == "gemini":
        return GEMINI_SKILL_MIN_SIMILARITY
    return SKILL_MIN_SIMILARITY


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


def is_requirement(text: str) -> bool:
    if is_heading(text) or _NOT_REQUIREMENT.match(text):
        return False
    found = extract(text)
    if found.skills:
        return True
    return not (found.experience_years == 0 or _NO_EXPERIENCE.match(text) or _ABOUT_US.match(text))


def _skill_match(requirement: str, cv_skills: dict[str, list[int]]) -> list[int] | None:
    """CV chunk indexes naming the requirement's skills, or None if the CV lacks them."""
    named = extract(requirement).skills
    if not named:
        return None
    found = [name for name in named if name in cv_skills]
    enough = found if _ANY_OF.search(requirement) else len(found) == len(named)
    if not enough:
        return None
    return sorted({i for name in found for i in cv_skills[name]})


def _lacks_named_skills(requirement: str, shown: set[str]) -> bool:
    """True when the requirement names skills and the CV shows none of them."""
    named = extract(requirement).skills
    return bool(named) and shown.isdisjoint(named)


def coverage(
    requirements: list[tuple[str, list[float]]],
    cv: list[tuple[str, list[float]]],
    threshold: float = COVER_THRESHOLD,
    skill_floor: float = SKILL_MIN_SIMILARITY,
) -> Coverage:
    """Share of posting requirements the CV covers.

    A requirement is covered when a CV chunk is semantically close to it or when the CV
    names the skills it asks for (any of them for "X or Y", all of them otherwise). A line
    of more than SHORT_LINE_WORDS must also be somewhat close to the CV (skill_floor). A
    shorter line whose skills are all missing from the CV is a gap, however close it is. A
    requirement that asks for N years of experience also needs the CV to state N years.
    """
    requirements = [r for r in requirements if is_requirement(r[0])]
    if not requirements or not cv:
        return Coverage(0, 0, len(requirements), [])
    sims = (
        _unit(np.array([v for _, v in requirements], dtype=float))
        @ _unit(np.array([v for _, v in cv], dtype=float)).T
    )
    cv_skills: dict[str, list[int]] = {}
    for i, (text, _) in enumerate(cv):
        for name, pattern in SKILL_PATTERNS.items():
            if pattern.search(text):
                cv_skills.setdefault(name, []).append(i)
    cv_text = "\n".join(text for text, _ in cv)
    cv_years = extract(cv_text).experience_years or 0
    shown = shown_skills(cv_text)

    evidence = []
    for i, (text, _) in enumerate(requirements):
        best = int(sims[i].argmax())
        covered = bool(sims[i, best] >= threshold)
        hits = _skill_match(text, cv_skills)
        is_short = len(text.split()) <= SHORT_LINE_WORDS
        if hits is not None and (is_short or sims[i, best] >= skill_floor):
            covered = True
            best = max(hits, key=lambda j: sims[i, j])
        elif is_short and _lacks_named_skills(text, shown):
            covered = False
        if (years := extract(text).experience_years) is not None and cv_years < years:
            covered = False
        evidence.append(Evidence(text, cv[best][0], float(sims[i, best]), covered))
    evidence.sort(key=lambda e: (e.covered, e.similarity), reverse=True)
    covered_count = sum(e.covered for e in evidence)
    total = len(requirements)
    return Coverage(round(100 * covered_count / total), covered_count, total, evidence)
