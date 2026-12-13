from langgraph.store.base import BaseStore

from app.state import ScoutState


def persist_prefs(state: ScoutState, *, store: BaseStore) -> dict:
    currency = state.get("requested_currency")
    if currency and state.get("user_id"):
        store.put(("user_prefs", state["user_id"]), "currency", {"currency": currency})
    return {}