from app.schemas.brief import ConfidenceLevel


def posting_confidence(n_postings: int, incomplete: bool = False) -> ConfidenceLevel:
    if n_postings >= 40 and not incomplete:
        return ConfidenceLevel.High
    if n_postings >= 15:
        return ConfidenceLevel.Medium
    return ConfidenceLevel.Low


def hiring_outlook(total: int, recent_7d: int, employer_count: int) -> tuple[str, str]:
    evidence = f"{recent_7d}/{total} posted within 7 days; {employer_count} known employers."
    if total < 15 or not employer_count:
        return "Competitive", evidence + " Limited evidence; competition is uncertain."
    ratio = recent_7d / total
    if ratio >= 0.35 and employer_count >= 5:
        return "Hard to fill", evidence + " Broad recent demand suggests stronger competition."
    if ratio < 0.15 and employer_count < 5:
        return "Favourable", evidence + " Less competing demand visible in this sample."
    return "Competitive", evidence + " Mixed signals of competing demand."