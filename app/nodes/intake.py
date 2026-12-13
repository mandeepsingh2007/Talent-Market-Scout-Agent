from langgraph.store.base import BaseStore

from app.memory.store import saved_currency
from app.schemas.search_plan import HiringDetails
from app.state import ScoutState


def intake_request(state: ScoutState, *, store: BaseStore) -> dict:
    text = (state.get("user_request") or "").strip()
    details = HiringDetails.model_validate(state.get("details", {}))
    currency = state.get("requested_currency") or details.currency
    if not currency and state.get("user_id"):
        details.currency = saved_currency(store, state["user_id"])
    return {
        "user_request": text, "details": details, "requested_currency": currency,
        "fetch_retries": 0, "postings": [], "plan_approved": False,
        "run_notes": [f"Request: {text}"], "clarifying_answers": {},
    }
