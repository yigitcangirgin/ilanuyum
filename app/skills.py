"""Rule-based skill, experience and seniority extraction from job postings."""

import re
from dataclasses import dataclass
from typing import Literal

Seniority = Literal["junior", "mid", "senior"]

_I = re.IGNORECASE

SKILL_PATTERNS: dict[str, re.Pattern[str]] = {
    "Python": re.compile(r"\bpython\b", _I),
    "Java": re.compile(r"\bjava\b", _I),
    "C#": re.compile(r"(?<![\w#])c#(?![\w#])|\bc\s?sharp\b", _I),
    ".NET": re.compile(r"(?<![\w.])\.net\b|\basp\.net\b|\bdotnet\b", _I),
    "JavaScript": re.compile(r"\bjavascript\b|(?<![\w.])js\b", _I),
    "TypeScript": re.compile(r"\btypescript\b", _I),
    "Go": re.compile(r"\bGo\b(?!-)|\b[Gg]olang\b"),
    "SQL": re.compile(r"\bsql\b", _I),
    "PostgreSQL": re.compile(r"\bpostgres(?:ql)?\b", _I),
    "MSSQL": re.compile(r"\bms\s?sql\b|\bsql\s?server\b", _I),
    "MongoDB": re.compile(r"\bmongo(?:db)?\b", _I),
    "Redis": re.compile(r"\bredis\b", _I),
    "Django": re.compile(r"\bdjango\b", _I),
    "FastAPI": re.compile(r"\bfast\s?api\b", _I),
    "Flask": re.compile(r"\bflask\b", _I),
    "Spring": re.compile(r"\bspring(?:\s?boot)?\b", _I),
    "React": re.compile(r"\bReact(?:\.?js)?\b|\breactjs\b"),
    "State management": re.compile(
        r"\bstate[\s-]management\b|\bredux\b|\bzustand\b|\bmobx\b|\bngrx\b|\bpinia\b|\bvuex\b", _I
    ),
    "Node.js": re.compile(r"\bnode(?:\.?js)?\b", _I),
    "SQLAlchemy": re.compile(r"\bsqlalchemy\b", _I),
    "Celery": re.compile(r"\bcelery\b", _I),
    "Docker": re.compile(r"\bdocker\b", _I),
    "Kubernetes": re.compile(r"\bkubernetes\b|\bk8s\b", _I),
    "AWS": re.compile(r"\baws\b|\bamazon web services\b", _I),
    "Azure": re.compile(r"\bazure\b", _I),
    "GCP": re.compile(r"\bgcp\b|\bgoogle cloud\b", _I),
    "Linux": re.compile(r"\blinux\b", _I),
    "Git": re.compile(r"\bgit\b", _I),
    "CI/CD": re.compile(r"\bci\s?/\s?cd\b|\bcicd\b", _I),
    "REST": re.compile(r"\bREST\b|(?i:\brestful\b|\brest[\s-]?api\b)"),
    "Microservices": re.compile(r"\bmicro[\s-]?services?\b|\bmikro[\s-]?servis", _I),
    "Kafka": re.compile(r"\bkafka\b", _I),
    "RabbitMQ": re.compile(r"\brabbit\s?mq\b", _I),
    "LLM": re.compile(r"\bllms?\b|\blarge language models?\b|\bbüyük dil model", _I),
    "RAG": re.compile(r"\bRAG\b|(?i:\bretrieval[\s-]augmented\b)"),
    "pytest": re.compile(r"\bpytest\b", _I),
}

# A CV that names one of these shows the skill without spelling it out.
SHOWN_BY: dict[str, tuple[str, ...]] = {
    "SQL": ("PostgreSQL", "MSSQL"),
    "JavaScript": ("TypeScript", "React", "Node.js"),
    "Python": ("Django", "FastAPI", "Flask"),
    "Java": ("Spring",),
    "State management": ("React",),
    "C#": (".NET",),
    ".NET": ("C#",),
}

_YEARS = re.compile(
    r"(?<!\d)(\d{1,2})\s*\+?\s*(?:(?:-|–|—|to|ila)\s*\d{1,2}\s*\+?\s*)?(?:years?|yrs?|yıl)", _I
)
_MAX_YEARS = 30
_COMPANY_AGE = re.compile(r"d[ıi]r\b|\s+ago\b|[\s-]+old\b|l[ıi]k\s+geçmiş", _I)

_SENIORITY_WORDS: dict[Seniority, re.Pattern[str]] = {
    "junior": re.compile(
        r"\bjunior\b|\bjr\b|\byeni mezun|\bnew[\s-]grad\b|\bentry[\s-]level\b", _I
    ),
    "mid": re.compile(r"\bmid[\s-]?level\b|\bintermediate\b|\borta seviye", _I),
    "senior": re.compile(r"\bsenior\b|\bsr\b|\bkıdemli\b", _I),
}


@dataclass(frozen=True)
class Extraction:
    skills: list[str]
    experience_years: int | None
    seniority: Seniority | None


def _experience_years(text: str) -> int | None:
    years = [
        int(m.group(1)) for m in _YEARS.finditer(text) if not _COMPANY_AGE.match(text, m.end())
    ]
    years = [y for y in years if y <= _MAX_YEARS]
    return max(years) if years else None


def _seniority(text: str, years: int | None) -> Seniority | None:
    found = [
        (m.start(), level)
        for level, pattern in _SENIORITY_WORDS.items()
        if (m := pattern.search(text))
    ]
    if found:
        return min(found)[1]
    if years is None:
        return None
    if years <= 1:
        return "junior"
    return "mid" if years <= 4 else "senior"


def extract(text: str) -> Extraction:
    skills = sorted(
        (name for name, pattern in SKILL_PATTERNS.items() if pattern.search(text)), key=str.casefold
    )
    years = _experience_years(text)
    return Extraction(skills=skills, experience_years=years, seniority=_seniority(text, years))


def shown_skills(cv_text: str) -> set[str]:
    """Skills a CV names, plus the ones they imply."""
    named = set(extract(cv_text).skills)
    return named | {skill for skill, by in SHOWN_BY.items() if not named.isdisjoint(by)}
