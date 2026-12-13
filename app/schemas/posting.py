from typing import Any

from pydantic import BaseModel, Field


class Posting(BaseModel):
    id: str
    title: str = Field(min_length=1)
    company: str = ""
    location_display: str = ""
    description: str = ""
    created: str | None = None
    redirect_url: str = ""
    salary_min: float | None = None
    salary_max: float | None = None
    salary_is_predicted: bool = False
    currency: str | None = None
    contract_time: str | None = None
    pay_period: str | None = None

    @classmethod
    def from_adzuna(cls, item: dict[str, Any]) -> "Posting":
        company = item.get("company") or {}
        loc = item.get("location") or {}
        return cls(
            id=str(item.get("id") or "").strip(),
            title=(item.get("title") or "").strip(),
            company=str(company.get("display_name") or "" if isinstance(company, dict) else company),
            location_display=str(loc.get("display_name", "") if isinstance(loc, dict) else ""),
            description=str(item.get("description") or ""),
            created=item.get("created"),
            redirect_url=str(item.get("redirect_url", "")),
            salary_min=item.get("salary_min"),
            salary_max=item.get("salary_max"),
            salary_is_predicted=item.get("salary_is_predicted") or False,
            currency=item.get("salary_currency") or item.get("currency"),
            pay_period=item.get("salary_period") or item.get("pay_period"),
            contract_time=item.get("contract_time"),
        )