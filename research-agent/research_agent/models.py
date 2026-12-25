"""Every piece of data that moves between stages has a schema."""
from datetime import date, datetime, timezone
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator


def now() -> datetime:
    return datetime.now(timezone.utc)


# ---- user input ----
class Constraints(BaseModel):
    date_from: date | None = None
    date_to: date | None = None
    domains: list[str] = Field(default_factory=list, max_length=10)
    depth: Literal["quick", "standard"] = "standard"
    max_words: int = Field(700, ge=100, le=3000)

    @field_validator("domains")
    @classmethod
    def bare_domains(cls, value: list[str]) -> list[str]:
        cleaned = [d.strip().lower().removeprefix("https://").removeprefix("http://").strip("/") for d in value]
        if any(not d or " " in d or "." not in d for d in cleaned):
            raise ValueError("domains must look like 'example.com'")
        return cleaned

    @model_validator(mode="after")
    def ordered_dates(self):
        if self.date_from and self.date_to and self.date_from > self.date_to:
            raise ValueError("date_from must not be after date_to")
        return self


class ResearchRequest(BaseModel):
    question: str = Field(min_length=8, max_length=500)
    constraints: Constraints = Field(default_factory=Constraints)


# ---- shapes we ask the LLM to return ----
class SubQuestion(BaseModel):
    question: str
    queries: list[str] = Field(min_length=1, max_length=3)


class Plan(BaseModel):
    subquestions: list[SubQuestion] = Field(min_length=1, max_length=5)


class Excerpts(BaseModel):
    excerpts: list[str] = Field(default_factory=list, max_length=5)


class DraftClaim(BaseModel):
    text: str
    evidence_ids: list[str] = Field(default_factory=list)


class Disagreement(BaseModel):
    text: str
    evidence_ids: list[str] = Field(default_factory=list)


class Draft(BaseModel):
    claims: list[DraftClaim] = Field(default_factory=list, max_length=20)
    summary_claims: list[int] = Field(default_factory=list, description="0-based indexes into claims")
    disagreements: list[Disagreement] = Field(default_factory=list, max_length=5)


class Verdict(BaseModel):
    claim: int
    verdict: Literal["supported", "partial", "unsupported"]
    reason: str = ""


class Verdicts(BaseModel):
    verdicts: list[Verdict]


# ---- what we store ----
class Source(BaseModel):
    id: str
    url: str
    title: str
    retrieved_at: datetime
    text: str
    published: str | None = None
    read_level: Literal["full_page", "snippet_only"]
    fetch_error: str | None = None
    subquestions: list[int] = Field(default_factory=list)


class Evidence(BaseModel):
    id: str
    source_id: str
    excerpt: str


class Claim(BaseModel):
    text: str
    evidence_ids: list[str]
    verdict: Literal["supported", "partial", "unsupported"] = "unsupported"
    reason: str = ""


class Report(BaseModel):
    summary: list[str]
    findings: list[Claim]
    unverified: list[Claim]
    disagreements: list[Disagreement]
    uncertainties: list[str]
    markdown: str


class Event(BaseModel):
    at: datetime = Field(default_factory=now)
    step: str
    detail: str


class Run(BaseModel):
    id: str  # also the trace id
    request: ResearchRequest
    status: Literal["planning", "planned", "running", "completed", "failed"] = "planning"
    created_at: datetime = Field(default_factory=now)
    plan: Plan | None = None
    sources: list[Source] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    report: Report | None = None
    events: list[Event] = Field(default_factory=list)
    usage: dict[str, float] = Field(default_factory=dict)
    error: str | None = None
