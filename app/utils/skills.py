CANONICAL_SKILLS: dict[str, str] = {
    "python": "Python",
    "sql": "SQL",
    "power bi": "Power BI",
    "powerbi": "Power BI",
    "tableau": "Tableau",
    "excel": "Excel",
    "aws": "AWS",
    "azure": "Azure",
    "gcp": "GCP",
    "java": "Java",
    "javascript": "JavaScript",
    "typescript": "TypeScript",
    "react": "React",
    "pandas": "Pandas",
    "spark": "Spark",
    "scala": "Scala",
    "r": "R",
    "postgres": "PostgreSQL",
    "postgresql": "PostgreSQL",
    "ai": "AI",
    "machine learning": "Machine Learning",
    "ml": "Machine Learning",
    "data analysis": "Data Analysis",
}


def normalize_skill(s: str) -> str:
    key = " ".join(s.casefold().split())
    return CANONICAL_SKILLS.get(key, key.title())


def merge_skill_counts(
    batch_extractions: list[tuple[str, list[str]]],
    top_n: int = 10,
) -> list[tuple[str, int, list[str]]]:
    """(posting_id, skills) -> [(skill, count, source_ids)]"""
    sources: dict[str, set[str]] = {}
    for pid, skills in batch_extractions:
        for raw in skills:
            norm = normalize_skill(raw)
            if norm:
                sources.setdefault(norm, set()).add(pid)
    ranked = sorted(sources, key=lambda s: (-len(sources[s]), s))
    return [(s, len(sources[s]), sorted(sources[s])) for s in ranked[:top_n]]