from typing import Literal

from pydantic import BaseModel, Field, model_validator

from app.schemas.search_plan import HiringDetails, Text


class BatchExtraction(BaseModel):
    posting_id: str
    relevant: bool
    skills: list[Text] = Field(max_length=8)
    pay_period: Literal["year", "hour", "month", "week", "day"] | None = None
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")
    employer: Text | None = None


class BatchResult(BaseModel):
    batch_index: int
    extractions: list[BatchExtraction] = Field(default_factory=list)
    failed: bool = False
    error: str | None = None


class PayStats(BaseModel):
    currency: str
    disclosure_pct: float
    median_annual: float | None = None
    p25_annual: float | None = None
    p75_annual: float | None = None
    n_with_pay: int = 0
    source_ids: list[str] = Field(default_factory=list)


class SkillCount(BaseModel):
    skill: str
    count: int
    source_ids: list[str] = Field(default_factory=list)


class MarketAnalysis(BaseModel):
    total_relevant: int
    source_ids: list[str]
    recent_ids: list[str]
    employer_ids: dict[str, list[str]]
    disclosed_ids: list[str]
    incomplete: bool
    recent_7d: int
    top_employers: list[tuple[str, int]] = Field(default_factory=list)
    pay: PayStats | None = None
    skills: list[SkillCount] = Field(default_factory=list)
    employer_count: int = 0


class ClarityAssessment(BaseModel):
    is_clear: bool
    role: str = ""
    location: str = ""
    details: HiringDetails = Field(default_factory=HiringDetails)
    questions: list[Text] = Field(default_factory=list, max_length=3)
    assumptions: list[str] = Field(default_factory=list)

    @model_validator(mode="after")
    def targeted_questions(self):
        if self.is_clear == bool(self.questions) or len(set(self.questions)) != len(self.questions):
            raise ValueError("Clear requests need no questions; otherwise ask 1-3 distinct questions")
        return self