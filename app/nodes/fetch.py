import json

from app.llm import ModelError, estimate_tokens, get_llm, invoke_groq
from app.schemas.posting import Posting
from app.state import ScoutState
from app.tools.adzuna import SearchArgs, search_adzuna_jobs
from app.tools.quota import TRIAL_LIMIT, run_limit
from app.utils.dedupe import dedupe_postings
from app.utils.relevance import filter_relevant
from app.utils.routing import can_broaden, has_enough_postings


def choose_page(options: list[SearchArgs], count: int, last: str) -> SearchArgs:
    model = get_llm().bind_tools([search_adzuna_jobs], tool_choice=search_adzuna_jobs.name, max_tokens=220)
    system = (
        "Choose one search from allowed, then call search_jobs exactly once. "
        "Copy all six fields verbatim: what (title), where (location), country, "
        "page, results_per_page and max_days_old. The last three must be integers. "
        "Do not rename fields or wrap the arguments in another object."
    )
    human = json.dumps({"allowed": [o.model_dump() for o in options], "unique": count, "last": last})
    for attempt in range(2):
        try:
            msg = invoke_groq(model, system, human, estimate_tokens(str(SearchArgs.model_json_schema())) + 80, 220)
            if len(msg.tool_calls) != 1 or msg.tool_calls[0]["name"] != search_adzuna_jobs.name:
                raise ValueError("Expected one search_jobs call")
            args = SearchArgs.model_validate(msg.tool_calls[0]["args"])
            if args not in options:
                raise ValueError("Unapproved scope or repeated page")
            return args
        except (ValueError, KeyError, TypeError):
            if attempt:
                raise ModelError("Invalid search tool arguments after one repair; search stopped.") from None
            system += " Repair invalid arguments: use exact approved title, location, dates, page and size."


def fetch_postings(state: ScoutState) -> dict:
    if state.get("plan_approved") is not True:
        raise ValueError("Search requires approval.")
    plan = state["search_plan"]
    step = state["fetch_retries"]
    days = plan.max_days_old if step < 2 else plan.broaden_steps[1].max_days_old
    titles = (plan.title_variants[:1], plan.title_variants[1:], plan.title_variants)[step]
    pages = dict.fromkeys(titles, 1)
    posts = list(state["postings"])
    before = len(posts)
    page_size = min(50, plan.target_count)
    notes = list(state["run_notes"])
    error = None
    exhausted = False
    # Previously rejected IDs must not fill the target again on a wider search.
    rejected = state.get("reviewed_ids", set()).difference(p.id for p in posts)
    last = "First page of this round"
    # Stable page sizes prevent overlap when only a few more results are needed.
    # Leave one attempt for each broaden step under the default three-call budget.
    for _ in range(min(6, max(1, run_limit() - 2))):
        if not pages or len(posts) >= plan.target_count:
            break
        options = [SearchArgs(what=t, where=plan.location, country=plan.country_code, page=p,
                              max_days_old=days, results_per_page=page_size) for t, p in pages.items()]
        try:
            args = choose_page(options, len(posts), last)
        except ModelError as exc:
            error = str(exc)
            break
        data = search_adzuna_jobs.invoke(args.model_dump())
        rows = data["results"]
        last = f"{args.what}, page {args.page}: {len(rows)} returned"
        notes.append(f"{last}; HTTP attempts: {data.get('attempts', 1)}.")
        if "trial_left" in data:
            exhausted = min(data["trial_left"], data["run_left"]) == 0
            notes.append(f"Adzuna remaining: {data['trial_left']}/{TRIAL_LIMIT} local trial, "
                         f"{data['run_left']}/{run_limit()} this run.")
        if data.get("error"):
            error = data["error"]
            break
        parsed = []
        for item in rows:
            try:
                parsed.append(Posting.from_adzuna(item))
            except (ValueError, AttributeError, TypeError):
                continue
        if len(parsed) != len(rows):
            notes.append(f"Skipped {len(rows) - len(parsed)} malformed ads.")
            if not parsed:
                error = "Page contained no readable ads."
                break
        candidates = dedupe_postings(posts + filter_relevant(parsed, plan.title_variants))
        posts = [p for p in candidates if p.id not in rejected][:plan.target_count]
        if exhausted:
            if can_broaden(step) and not has_enough_postings(len(posts), plan):
                error = "Adzuna request limit reached before the next broaden step."
            break
        total = data.get("count")
        if len(rows) < page_size or (isinstance(total, int) and total <= args.page * page_size):
            del pages[args.what]
        else:
            pages[args.what] += 1
    notes.append(f"Round {step + 1}: {days} days, {len(posts) - before} new unique ads; "
                 f"{len(posts)} total, approved target {plan.target_count}.")
    if error:
        notes.append(f"Search incomplete: {error}")
    return {"postings": posts, "fetch_failed": bool(error), "error": error,
            "quota_exhausted": exhausted, "run_notes": notes}


def broaden_search(state: ScoutState) -> dict:
    return {"fetch_retries": state["fetch_retries"] + 1}
