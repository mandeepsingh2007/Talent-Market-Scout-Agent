import operator
from typing import Annotated, Literal

from typing_extensions import TypedDict

from app.schemas.analysis import BatchResult, MarketAnalysis
from app.schemas.brief import MarketBrief
from app.schemas.posting import Posting
from app.schemas.run_notice import RunNotice
from app.schemas.search_plan import HiringDetails, SearchPlan


class ScoutState(TypedDict, total=False):
    user_request: str
    user_id: str
    role: str
    location: str
    details: HiringDetails
    requested_currency: str | None
    is_clear: bool
    clarifying_questions: list[str]
    clarifying_answers: dict[str, str]
    assumptions: list[str]
    search_plan: SearchPlan
    plan_approved: bool
    postings: list[Posting]
    reviewed_ids: set[str]
    fetch_retries: int
    fetch_failed: bool
    quota_exhausted: bool
    error: str | None
    analysis_batches: Annotated[list[BatchResult], operator.add]
    merged_analysis: MarketAnalysis
    result: MarketBrief | RunNotice
    result_markdown: str
    run_route: Literal["brief", "insufficient_evidence", "fetch_failed"] | None
    run_notes: list[str]