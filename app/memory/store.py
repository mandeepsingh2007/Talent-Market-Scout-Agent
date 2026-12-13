"""LangGraph Store for cross-thread prefs (stretch D24)."""

from langgraph.store.base import BaseStore
from langgraph.store.memory import InMemoryStore


def get_store() -> InMemoryStore:
    return InMemoryStore()


def saved_currency(store: BaseStore, user_id: str) -> str | None:
    item = store.get(("user_prefs", user_id), "currency")
    return item.value["currency"] if item else None