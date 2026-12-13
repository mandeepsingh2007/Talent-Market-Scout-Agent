from app.schemas.run_notice import RunNotice, RunNoticeStatus
from app.schemas.search_plan import SearchPlan
from app.state import ScoutState
from app.utils.markdown import run_notice_to_markdown
from app.utils.routing import can_broaden, has_enough_postings


def route_after_dedupe_label(state: ScoutState) -> str:
    n = len(state["postings"])
    if state.get("fetch_failed"):
        return "analyse" if n else "fetch_failed"
    plan = SearchPlan.model_validate(state["search_plan"])
    if not has_enough_postings(n, plan) and can_broaden(state["fetch_retries"]):
        return "broaden"
    return "analyse" if n else "insufficient"


def build_run_notice(state: ScoutState) -> dict:
    if state["fetch_failed"]:
        status = RunNoticeStatus.fetch_failed
        reason = f"Search could not finish: {state['error']} Check configuration or retry later."
    else:
        status = RunNoticeStatus.insufficient_evidence
        reason = "No matching ads under the approved filters. This does not mean the market has no jobs."
    notes = [*state["run_notes"], "Analysed: 0."]
    notice = RunNotice(status=status, reason=reason, run_notes=notes)
    return {"result": notice, "result_markdown": run_notice_to_markdown(notice),
            "run_route": status.value, "run_notes": notes}
