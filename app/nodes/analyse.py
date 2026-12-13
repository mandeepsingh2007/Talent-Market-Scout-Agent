import json
import re
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from typing import TypedDict

from langgraph.types import Send
from pydantic import BaseModel, Field

from app.llm import ModelError, estimate_tokens, groq_tpm_budget
from app.prompts import load_prompt
from app.schemas.analysis import BatchExtraction, BatchResult, MarketAnalysis, PayStats, SkillCount
from app.state import ScoutState
from app.utils.llm_structured import invoke_structured, schema_cost
from app.utils.routing import can_broaden, has_enough_postings
from app.utils.salary import global_pay_stats, normalize_annual_salary
from app.utils.skills import merge_skill_counts


class BatchExtractionList(BaseModel):
    items: list[BatchExtraction] = Field(min_length=1, max_length=50)


class Batch(TypedDict):
    index: int
    ids: list[str]
    prompt: str
    output: int


def dispatch_batches(state: ScoutState) -> list[Send] | str:
    limit = min(groq_tpm_budget(), 131072)
    prefix = json.dumps({"roles": state["search_plan"].title_variants}) + "\n"
    fixed = schema_cost(BatchExtractionList) + estimate_tokens(load_prompt("batch_analyse.txt") + prefix) + 160
    sends = []
    ids, rows = [], []
    used = fixed
    reviewed = state.get("reviewed_ids", set())
    offset = len(state.get("analysis_batches", []))

    def send():
        return Send("analyse_batch", Batch(index=offset + len(sends), ids=ids, prompt=prefix + "\n".join(rows),
                                            output=100 * len(ids) + 40))

    for p in state["postings"]:
        if p.id in reviewed:
            continue
        row = p.model_dump(exclude={"redirect_url", "description"}, exclude_none=True)
        row["description"] = p.description[:1200]
        text = json.dumps(row, ensure_ascii=False)
        cost = estimate_tokens(text + "\n") + 100
        if ids and (len(ids) == 50 or used + cost > limit):
            sends.append(send())
            ids, rows, used = [], [], fixed
        ids.append(p.id)
        rows.append(text)
        used += cost
    if ids:
        sends.append(send())
    return sends or "merge_analysis"


def analyse_batch(state: Batch) -> dict:
    def check(response: BatchExtractionList):
        if sorted(x.posting_id for x in response.items) != sorted(state["ids"]):
            raise ValueError("items.posting_id must cover every input ID exactly once.")

    try:
        response = invoke_structured(BatchExtractionList, load_prompt("batch_analyse.txt"),
                                     state["prompt"], output=state["output"], check=check, use_json_schema=True)
        result = BatchResult(batch_index=state["index"], extractions=response.items)
    except ModelError as exc:
        result = BatchResult(batch_index=state["index"], failed=True, error=str(exc))
    return {"analysis_batches": [result]}


def review_relevance(state: ScoutState) -> dict:
    """Recheck the search threshold after the model rejects keyword false positives."""
    rejected = {ex.posting_id for batch in state["analysis_batches"]
                for ex in batch.extractions if not ex.relevant}
    posts = [p for p in state["postings"] if p.id not in rejected]
    reviewed = state.get("reviewed_ids", set()).union(p.id for p in state["postings"])
    notes = list(state["run_notes"])
    removed = len(state["postings"]) - len(posts)
    if removed:
        notes.append(f"Role review excluded {removed} off-role ads; {len(posts)} matches remain.")
    update = {"postings": posts, "reviewed_ids": reviewed, "run_notes": notes}
    if (state.get("quota_exhausted") and not state["fetch_failed"]
            and can_broaden(state["fetch_retries"])
            and not has_enough_postings(len(posts), state["search_plan"])):
        error = "Adzuna request limit reached before the next broaden step."
        notes.append(f"Search incomplete: {error}")
        update.update(fetch_failed=True, error=error)
    return update


def merge_analysis(state: ScoutState) -> dict:
    notes = list(state["run_notes"])
    evidence = {}
    incomplete = state["fetch_failed"]
    for batch in sorted(state["analysis_batches"], key=lambda b: b.batch_index):
        if batch.failed:
            incomplete = True
            notes.append(f"Batch {batch.batch_index} failed: {batch.error} Using listing fields only.")
        else:
            evidence.update((x.posting_id, x) for x in batch.extractions)

    ids, recent, disclosed, salaries, skills = [], [], [], [], []
    employers = defaultdict(list)
    now = datetime.now(timezone.utc)
    predicted = missing = unknown = hourly = undated = 0
    preference = state["details"].currency
    for p in state["postings"]:
        ex = evidence.get(p.id)
        if ex and not ex.relevant:
            continue
        ids.append(p.id)
        text = f"{p.title} {p.description}".casefold()
        employer = p.company.strip()
        if not employer and ex and ex.employer and ex.employer.casefold() in text:
            employer = ex.employer
        if employer:
            employers[employer].append(p.id)
        try:
            created = datetime.fromisoformat(p.created or "")
            if created.tzinfo is None:
                created = created.replace(tzinfo=timezone.utc)
            if now - timedelta(days=7) <= created <= now:
                recent.append(p.id)
        except ValueError:
            undated += 1
        if ex:
            skills.append((p.id, [s for s in ex.skills if re.search(
                r"(?<!\w)" + re.escape(s.casefold()) + r"(?!\w)", text)]))
        if p.salary_is_predicted:
            predicted += 1
            continue
        values = [x for x in (p.salary_min, p.salary_max) if x is not None]
        if not values or min(values) <= 0:
            missing += 1
            continue
        disclosed.append(p.id)
        period = p.pay_period or (ex.pay_period if ex else None)
        currency = (p.currency or (ex.currency if ex else None) or "").upper()
        annual = normalize_annual_salary(p.salary_min, p.salary_max, period, p.contract_time)
        if annual is None or not re.fullmatch("[A-Z]{3}", currency) or currency in {"UNK", "XXX"}:
            unknown += 1
            continue
        if period in ("hour", "hourly"):
            hourly += 1
        salaries.append((p.id, annual, currency))

    total = len(ids)
    notes.append(f"Analysed: {total}; excluded as off-role: {sum(not x.relevant for x in evidence.values())}.")
    if undated:
        notes.append(f"{undated} ads lack usable dates; excluded from 7-day count.")
    if 0 < total < 15:
        notes.append("Thin sample: fewer than 15 relevant ads. All findings have Low confidence.")
    notes.append(f"Pay exclusions: {missing} missing/invalid, {predicted} predicted, "
                 f"{unknown} unclear currency, period or full-time status.")
    if hourly:
        notes.append("Hourly full-time pay annualised at 40 hours × 52 weeks (2,080 hours).")
    selected = [row for row in salaries if row[2] == preference] if preference else salaries
    stats = global_pay_stats(selected)
    excluded = len(salaries) - (stats["n_with_pay"] if stats else 0)
    if excluded:
        notes.append(f"Excluded {excluded} ads in other currencies; no conversion.")
    pay = PayStats(**stats, disclosure_pct=100 * len(disclosed) / total) if stats else None
    ranked = sorted(((name, len(pids)) for name, pids in employers.items()), key=lambda r: (-r[1], r[0]))
    analysis = MarketAnalysis(
        total_relevant=total, source_ids=ids, recent_ids=recent, recent_7d=len(recent),
        top_employers=ranked[:8], employer_ids=employers, employer_count=len(employers),
        disclosed_ids=disclosed, pay=pay, incomplete=incomplete or bool(excluded or unknown or undated),
        skills=[SkillCount(skill=s, count=n, source_ids=source) for s, n, source in merge_skill_counts(skills)],
    )
    return {"merged_analysis": analysis, "run_notes": notes}
