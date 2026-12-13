from app.schemas.search_plan import SearchPlan


def minimum_threshold(plan: SearchPlan | None) -> int:
    """D9: minimum = min(15, approved target_count)."""
    if plan is None:
        return 15
    return min(15, plan.target_count)


def has_enough_postings(n: int, plan: SearchPlan | None) -> bool:
    return n >= minimum_threshold(plan)


def can_broaden(fetch_retries: int) -> bool:
    return fetch_retries < 2