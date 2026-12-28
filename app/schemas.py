"""Pydantic schemas (request and response bodies)."""

from datetime import UTC, date, datetime
from typing import Annotated

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)

from app.match_status import MatchStatus
from app.models import ApplicationStatus

JOB_DESCRIPTION_MAX = 20_000
CV_TEXT_MAX = 20_000

# Largest value the INTEGER id columns can hold.
DB_INT_MAX = 2**31 - 1


def _assume_utc(value: datetime) -> datetime:
    # SQLite drops the timezone; every stored time is UTC.
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _reject_timestamp(value: object) -> object:
    # Pydantic would read a number as seconds since 1970.
    if isinstance(value, int | float):
        raise ValueError("use a YYYY-MM-DD date")
    return value


UtcDatetime = Annotated[datetime, AfterValidator(_assume_utc)]
Day = Annotated[date, BeforeValidator(_reject_timestamp)]
Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=200)]


def _clean_job_url(value: str | None) -> str | None:
    if value is None:
        return None
    value = value.strip()
    if not value:
        return None
    if not value.startswith(("http://", "https://")):
        raise ValueError("job_url must start with http:// or https://")
    return value


class TextBody(BaseModel):
    """Base for bodies with free text: PostgreSQL cannot store NUL characters."""

    @field_validator("*", mode="before")
    @classmethod
    def drop_nul(cls, value: object) -> object:
        return value.replace("\x00", "") if isinstance(value, str) else value


class UserCreate(BaseModel):
    email: EmailStr
    password: str = Field(min_length=8, max_length=128)


class UserRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    created_at: UtcDatetime


class Token(BaseModel):
    access_token: str
    token_type: str = "bearer"


class ApplicationBase(TextBody):
    company: Name
    position: Name
    job_url: str | None = Field(default=None, max_length=500)
    status: ApplicationStatus = ApplicationStatus.APPLIED
    applied_at: Day = Field(default_factory=date.today)
    notes: str | None = Field(default=None, max_length=5000)
    job_description: str | None = Field(default=None, max_length=JOB_DESCRIPTION_MAX)

    @field_validator("job_url")
    @classmethod
    def validate_job_url(cls, value: str | None) -> str | None:
        return _clean_job_url(value)


class ApplicationCreate(ApplicationBase):
    """Body for POST and PUT (full replace)."""


class ApplicationUpdate(TextBody):
    """Body for PATCH: every field optional."""

    company: Name | None = None
    position: Name | None = None
    job_url: str | None = Field(default=None, max_length=500)
    status: ApplicationStatus | None = None
    applied_at: Day | None = None
    notes: str | None = Field(default=None, max_length=5000)
    job_description: str | None = Field(default=None, max_length=JOB_DESCRIPTION_MAX)

    @field_validator("job_url")
    @classmethod
    def validate_job_url(cls, value: str | None) -> str | None:
        return _clean_job_url(value)

    @field_validator("company", "position", "status", "applied_at")
    @classmethod
    def reject_null(cls, value: object) -> object:
        # Bu kolonlar NOT NULL; PATCH ile açıkça null gönderilmesini engelle.
        if value is None:
            raise ValueError("this field cannot be null")
        return value


class ApplicationRead(ApplicationBase):
    model_config = ConfigDict(from_attributes=True)

    id: int
    skills: list[str] | None = None
    experience_years: int | None = None
    seniority: str | None = None
    created_at: UtcDatetime
    updated_at: UtcDatetime


class StatsRead(BaseModel):
    total: int
    by_status: dict[str, int]


class SkillCount(BaseModel):
    skill: str
    count: int
    # None while there is no CV to compare with.
    in_cv: bool | None = None


def _trimmed(max_items: int, max_chars: int) -> BeforeValidator:
    def trim(value: object) -> object:
        if not isinstance(value, list):
            return value
        items = value[:max_items]
        return [
            item[: max_chars - 1] + "…" if isinstance(item, str) and len(item) > max_chars else item
            for item in items
        ]

    return BeforeValidator(trim)


SkillList = Annotated[
    list[Annotated[str, StringConstraints(max_length=100)]],
    Field(max_length=20),
    _trimmed(20, 100),
]
SuggestionList = Annotated[
    list[Annotated[str, StringConstraints(max_length=300)]],
    Field(max_length=10),
    _trimmed(10, 300),
]


class MatchRequest(TextBody):
    """Body for POST /applications/{id}/match."""

    cv_text: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=50, max_length=CV_TEXT_MAX)
        ]
        | None
    ) = None
    job_description: (
        Annotated[
            str,
            StringConstraints(strip_whitespace=True, min_length=50, max_length=JOB_DESCRIPTION_MAX),
        ]
        | None
    ) = None


class EvidenceItem(BaseModel):
    skill: str
    chunk_id: str
    text: str


class MatchResult(BaseModel):
    score: int = Field(ge=0, le=100)
    summary: str = Field(min_length=1, max_length=1000)
    matched_skills: SkillList = Field(default_factory=list)
    missing_skills: SkillList = Field(default_factory=list)
    suggestions: SuggestionList = Field(default_factory=list)
    evidence: list[EvidenceItem] = Field(default_factory=list)


class MatchRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    application_id: int
    status: MatchStatus
    score: int | None = None
    summary: str | None = None
    matched_skills: list[str] = Field(default_factory=list)
    missing_skills: list[str] = Field(default_factory=list)
    suggestions: list[str] = Field(default_factory=list)
    evidence: Annotated[list[EvidenceItem], BeforeValidator(lambda v: v or [])] = Field(
        default_factory=list
    )
    error: str | None = None
    model: str
    created_at: UtcDatetime


class CVRead(BaseModel):
    id: int
    filename: str
    indexed: bool
    chunk_count: int
    created_at: UtcDatetime


class EvidenceRead(BaseModel):
    requirement: str
    cv_text: str
    similarity: float
    covered: bool


class RankedApplication(BaseModel):
    application_id: int
    company: str
    position: str
    score: int
    covered: int
    total: int
    evidence: list[EvidenceRead]


class RankingRead(BaseModel):
    items: list[RankedApplication]
    not_indexed: list[int]
