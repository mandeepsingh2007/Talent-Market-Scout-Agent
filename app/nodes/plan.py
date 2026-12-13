import json

from langgraph.types import interrupt
from pydantic import ValidationError

from app.prompts import load_prompt
from app.schemas.search_plan import SearchPlan
from app.state import ScoutState
from app.utils.llm_structured import invoke_structured


def check_scope(plan: SearchPlan):
    if len(plan.title_variants) < 2:
        raise ValueError("Provide a main title and at least one approved variant.")
    if "country_code" not in plan.model_fields_set:
        raise ValueError("Confirm the Adzuna country_code.")


def plan_search(state: ScoutState) -> dict:
    answers = state["clarifying_answers"]
    context = {k: state[k] for k in ("user_request", "role", "location", "assumptions")}
    context.update(answers=answers, details=state["details"].model_dump())
    plan = invoke_structured(SearchPlan, load_prompt("search_plan.txt"), json.dumps(context), check=check_scope)
    notes = [*state["run_notes"], f"Clarifications: {json.dumps(answers)}"]
    if answers:
        notes.append("One clarification round only; unresolved details use the approved scope.")
    return {"search_plan": plan, "plan_approved": False, "run_notes": notes}


def plan_interrupt(state: ScoutState) -> dict:
    original = state["search_plan"].model_dump()
    payload = {"type": "plan_approval", "search_plan": original}
    while True:
        resume = interrupt(payload)
        if not isinstance(resume, dict) or resume.get("approved") is not True:
            payload = {**payload, "error": "Explicit approval is required before search."}
            continue
        edits = resume.get("search_plan", payload["search_plan"])
        try:
            plan = SearchPlan.model_validate(edits)
            check_scope(plan)
        except ValueError as exc:
            message = str(exc)
            if isinstance(exc, ValidationError):
                issue = exc.errors()[0]
                message = f"{issue['loc']}: {issue['msg']}"
            payload = {**payload, "error": message}
            if isinstance(edits, dict):
                payload["search_plan"] = edits
            continue
        break
    changes = [k for k, v in plan.model_dump().items() if original[k] != v]
    notes = [*state["run_notes"], f"Approved plan: {plan.model_dump_json()}",
             f"Edited fields: {', '.join(changes) or 'none'}",
             f"Currency preference: {state['details'].currency or 'none'} (no FX conversion)."]
    return {"plan_approved": True, "search_plan": plan, "role": plan.title_variants[0],
            "location": plan.location, "run_notes": notes, "assumptions": plan.assumptions}