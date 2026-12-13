import os
import sqlite3
import time
from typing import Any
from uuid import uuid4

import httpx
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import tool
from pydantic import BaseModel, ConfigDict, Field

from app.llm import retry_delay
from app.tools.quota import reserve_request


class SearchArgs(BaseModel):
    model_config = ConfigDict(strict=True, extra="forbid")
    what: str
    where: str
    country: str = Field(pattern="^[a-z]{2}$")
    page: int = Field(gt=0)
    results_per_page: int = Field(ge=1, le=50)
    max_days_old: int = Field(gt=0)


@tool("search_jobs", args_schema=SearchArgs)
def search_adzuna_jobs(
    what: str,
    where: str,
    config: RunnableConfig,
    country: str = "in",
    page: int = 1,
    results_per_page: int = 50,
    max_days_old: int | None = 30,
) -> dict[str, Any]:
    """Search Adzuna job postings. Returns JSON with results list and count."""
    app_id = os.getenv("ADZUNA_APP_ID")
    app_key = os.getenv("ADZUNA_APP_KEY")
    result = {"results": [], "attempts": 0}
    if not app_id or not app_key:
        return {**result, "error": "ADZUNA_APP_ID or ADZUNA_APP_KEY not configured"}
    run_id = str(config.get("configurable", {}).get("thread_id") or uuid4())
    url = f"https://api.adzuna.com/v1/api/jobs/{country}/search/{page}"
    params: dict[str, Any] = {
        "app_id": app_id,
        "app_key": app_key,
        "what": what,
        "where": where,
        "results_per_page": min(results_per_page, 50),
    }
    if max_days_old is not None:
        params["max_days_old"] = max_days_old
    with httpx.Client(timeout=30.0) as client:
        for attempt in range(2):
            try:
                remaining = reserve_request(run_id)
            except sqlite3.Error:
                return {**result, "error": "Cannot verify local Adzuna quota; request blocked."}
            if remaining is None:
                return {**result, "error": "Adzuna trial or run limit reached; request blocked."}
            trial_left, run_left = remaining
            result.update(attempts=attempt + 1, trial_left=trial_left, run_left=run_left)
            can_retry = attempt == 0 and min(remaining) > 0
            try:
                r = client.get(url, params=params)
            except httpx.TimeoutException:
                if can_retry:
                    time.sleep(1)
                    continue
                return {**result, "error": f"Adzuna timeout after {attempt + 1} attempt(s)."}
            except httpx.HTTPError:
                return {**result, "error": "Adzuna connection failed."}
            if can_retry and (r.status_code == 429 or r.status_code >= 500):
                time.sleep(retry_delay(r.headers.get("Retry-After"), 1))
                continue
            if not r.is_success:
                return {**result, "error": f"Adzuna HTTP {r.status_code} after {attempt + 1} attempt(s)."}
            try:
                data = r.json()
            except ValueError:
                data = None
            if not isinstance(data, dict) or not isinstance(data.get("results"), list):
                return {**result, "error": "Invalid Adzuna response."}
            return {**result, "count": data.get("count"), "results": data["results"]}