from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator

Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=150)]
Positive = Annotated[int, Field(strict=True, gt=0)]


class HiringDetails(BaseModel):
    seniority: Text | None = None
    work_mode: Text | None = None
    currency: str | None = Field(default=None, pattern="^[A-Z]{3}$")


class BroadenStep(BaseModel):
    model_config = ConfigDict(extra="forbid")
    kind: Literal["title_variants", "date_window"]
    max_days_old: Positive | None = None


class SearchPlan(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title_variants: list[Text] = Field(min_length=1, max_length=4)
    location: Text
    country_code: str = Field(default="in", pattern="^[a-z]{2}$")
    max_days_old: Positive = 30
    target_count: Positive = 50
    broaden_steps: list[BroadenStep] = [
        BroadenStep(kind="title_variants"),
        BroadenStep(kind="date_window", max_days_old=60),
    ]
    assumptions: list[Text] = []

    @model_validator(mode="after")
    def validate_scope(self):
        if len(set(t.casefold() for t in self.title_variants)) != len(self.title_variants):
            raise ValueError("Titles must be distinct")
        if [s.kind for s in self.broaden_steps] != ["title_variants", "date_window"]:
            raise ValueError("Broaden by title_variants, then date_window")
        titles, dates = self.broaden_steps
        if titles.max_days_old is not None or (dates.max_days_old or 0) <= self.max_days_old:
            raise ValueError("Only the date_window step may extend max_days_old")
        return self