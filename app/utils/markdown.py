from app.schemas.brief import MarketBrief
from app.schemas.run_notice import RunNotice


def brief_to_markdown(brief: MarketBrief) -> str:
    lines = [
        "# Talent Market Brief",
        "",
        brief.summary,
        "",
        "## Insights",
    ]
    for ins in brief.insights:
        lines.append(f"- **{ins.finding}** ({ins.confidence.value}, n={ins.n_postings})")
        lines.append("  Sources: " + ", ".join(ins.source_posting_ids))
    lines.extend(
        [
            "",
            "## Recommendations",
            f"- **Suggested title:** {brief.recommendations.suggested_job_title}",
        ]
    )
    sb = brief.recommendations.salary_band
    if sb.unavailable:
        lines.append(f"- **Salary:** {sb.note or 'Not enough disclosed pay data.'}")
    else:
        lines.append(
            f"- **Annual salary ({sb.currency}):** "
            f"median {sb.median_annual}, P25–P75 {sb.low_annual}–{sb.high_annual}. {sb.note}"
        )
    if brief.recommendations.top_skills_for_jd:
        lines.append("- **Top skills:** " + ", ".join(brief.recommendations.top_skills_for_jd))
    lines.extend(
        [
            "",
            "## Hiring outlook",
            f"**{brief.hiring_outlook.value}** — {brief.hiring_outlook_reason}",
            "",
            f"_Postings analysed: {brief.postings_analysed}_",
        ]
    )
    if brief.run_notes:
        lines.append("")
        lines.append("## Run notes")
        for n in brief.run_notes:
            lines.append(f"- {n}")
    return "\n".join(lines)


def run_notice_to_markdown(notice: RunNotice) -> str:
    lines = [
        "# Run notice",
        "",
        f"**Status:** {notice.status.value}",
        "",
        notice.reason,
        "",
        f"_Postings analysed: {notice.postings_analysed}_",
    ]
    if notice.run_notes:
        lines.append("")
        for n in notice.run_notes:
            lines.append(f"- {n}")
    return "\n".join(lines)