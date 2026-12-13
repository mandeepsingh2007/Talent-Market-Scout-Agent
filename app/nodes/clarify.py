import json
import re

from langgraph.types import interrupt

from app.prompts import load_prompt
from app.schemas.analysis import ClarityAssessment
from app.schemas.search_plan import HiringDetails
from app.state import ScoutState
from app.utils.llm_structured import invoke_structured


def assess_clarity(state: ScoutState) -> dict:
    assessment = invoke_structured(
        ClarityAssessment,
        load_prompt("clarity.txt"),
        json.dumps({"request": state["user_request"], "role": state.get("role"),
                    "location": state.get("location"), "details": state["details"].model_dump()}),
    )
    details = assessment.details.model_dump(exclude_none=True)
    details.update(state["details"].model_dump(exclude_none=True))
    requested = state.get("requested_currency")
    if not requested and assessment.details.currency and re.search(
        rf"\b{assessment.details.currency}\b", state["user_request"].upper()
    ):
        requested = assessment.details.currency
    details["currency"] = requested or state["details"].currency
    return {
        "role": state.get("role") or assessment.role,
        "location": state.get("location") or assessment.location,
        "details": HiringDetails.model_validate(details),
        "requested_currency": requested,
        "is_clear": assessment.is_clear,
        "clarifying_questions": assessment.questions[:3],
        "assumptions": assessment.assumptions,
    }


def clarify_interrupt(state: ScoutState) -> dict:
    questions = state.get("clarifying_questions") or []
    payload = {"type": "clarification", "questions": questions}
    answers = interrupt(payload)
    if not isinstance(answers, dict):
        answers = {}
    return {"clarifying_answers": {q: str(answers.get(q) or "").strip() for q in questions}}