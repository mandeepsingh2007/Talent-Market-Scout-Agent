from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field, model_validator


class ConfidenceLevel(str, Enum):
    High = "High"
    Medium = "Medium"
    Low = "Low"


class Insight(BaseModel):
    finding: str
    confidence: ConfidenceLevel
    n_postings: int = Field(gt=0)
    source_posting_ids: list[str]

    @model_validator(mode="after")
    def unique_sources(self):
        if len(self.source_posting_ids) != self.n_postings or len(set(self.source_posting_ids)) != self.n_postings:
            raise ValueError("n_postings must equal the number of unique source_posting_ids")
        return self


class SalaryBand(BaseModel):
    currency: str | None = None
    low_annual: float | None = None
    high_annual: float | None = None
    median_annual: float | None = None
    unavailable: bool = False
    note: str = ""


class Recommendations(BaseModel):
    suggested_job_title: str
    salary_band: SalaryBand
    top_skills_for_jd: list[str] = Field(default_factory=list)


class HiringOutlook(str, Enum):
    Favourable = "Favourable"
    Competitive = "Competitive"
    Hard_to_fill = "Hard to fill"


class MarketBrief(BaseModel):
    summary: str
    insights: list[Insight] = Field(min_length=1)
    recommendations: Recommendations
    hiring_outlook: HiringOutlook
    hiring_outlook_reason: str
    run_notes: list[str] = Field(default_factory=list)
    postings_analysed: int = Field(gt=0)

    kind: Literal["market_brief"] = "market_brief"