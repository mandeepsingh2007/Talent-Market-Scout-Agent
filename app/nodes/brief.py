import json

from app.llm import ModelError, estimate_tokens
from app.prompts import load_prompt
from app.schemas.brief import Insight, MarketBrief, Recommendations, SalaryBand
from app.state import ScoutState
from app.utils.confidence import hiring_outlook, posting_confidence
from app.utils.llm_structured import invoke_structured
from app.utils.markdown import brief_to_markdown


def write_brief(state: ScoutState) -> dict:
    a = state["merged_analysis"]
    n = a.total_relevant
    plan = state["search_plan"]
    title = plan.title_variants[0]
    notes = list(state["run_notes"])
    findings = []

    def add(finding: str, ids: list[str]):
        if ids:
            findings.append(Insight(finding=finding, n_postings=len(ids), source_posting_ids=ids,
                                    confidence=posting_confidence(len(ids), a.incomplete)))

    lead = f"The search found {n} unique {title} ads in {plan.location}."
    activity = f"{a.recent_7d} appeared in the last 7 days across a sample with {a.employer_count} known employers."
    add(f"{n} relevant ads; {a.employer_count} identified employers.", a.source_ids)
    add(f"{a.recent_7d} published in the last 7 days.", a.recent_ids)
    for name, count in a.top_employers[:3]:
        add(f"{name}: {count} ads.", a.employer_ids[name])
    disclosure = f"Pay disclosed in {len(a.disclosed_ids)}/{n} ads ({100 * len(a.disclosed_ids) / n:.1f}%)."
    add(disclosure, a.disclosed_ids)
    band = SalaryBand(unavailable=True, note=f"No comparable disclosed pay. {disclosure}")
    if a.pay:
        p = a.pay
        band = SalaryBand(currency=p.currency, low_annual=p.p25_annual, high_annual=p.p75_annual,
                          median_annual=p.median_annual, note=disclosure)
        add(f"Annual {p.currency} median {p.median_annual:,.2f}; "
            f"P25–P75 {p.p25_annual:,.2f}–{p.p75_annual:,.2f}.", p.source_ids)
    for skill in a.skills[:5]:
        add(f"{skill.skill} mentioned in {skill.count} ads.", skill.source_ids)
    label, reason = hiring_outlook(n, a.recent_7d, a.employer_count)
    summaries = [lead + " " + activity, lead + " " + disclosure]
    if a.skills:
        summaries.append(lead + " " + f"{a.skills[0].skill} appears in {a.skills[0].count} ads.")
    verified = MarketBrief(
        summary=summaries[0], insights=findings, postings_analysed=n,
        recommendations=Recommendations(suggested_job_title=title, salary_band=band,
                                        top_skills_for_jd=[s.skill for s in a.skills[:5]]),
        hiring_outlook=label, hiring_outlook_reason=reason,
    )

    def check(candidate: MarketBrief):
        if candidate.summary not in summaries:
            raise ValueError("summary must match one verified option")
        if sorted(i.model_dump_json() for i in candidate.insights) != sorted(i.model_dump_json() for i in findings):
            raise ValueError("insights must preserve verified findings, counts, confidence and source IDs")
        for key in ("postings_analysed", "recommendations", "hiring_outlook", "hiring_outlook_reason", "run_notes"):
            if getattr(candidate, key) != getattr(verified, key):
                raise ValueError(f"{key} must match the verified value")

    payload = json.dumps({"brief": verified.model_dump(mode="json"), "summary_options": summaries}, ensure_ascii=False)
    # Qwen can use one token per digit in Adzuna IDs, more than the prose estimate.
    id_chars = sum(len(pid) for finding in findings for pid in finding.source_posting_ids)
    output = estimate_tokens(verified.model_dump_json()) + (2 * id_chars + 2) // 3 + 200
    try:
        brief = invoke_structured(MarketBrief, load_prompt("brief.txt"), payload, check=check,
                                  output=min(output, 16384))
    except ModelError as exc:
        notes.append(f"Used verified metrics for the brief: {exc}")
        brief = verified
    brief.run_notes = notes
    return {"result": brief, "result_markdown": brief_to_markdown(brief), "run_route": "brief", "run_notes": notes}
