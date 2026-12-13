from math import isfinite
from statistics import median

PERIOD_TO_ANNUAL = {
    "year": 1.0,
    "annual": 1.0,
    "month": 12.0,
    "week": 52.0,
    "day": 260.0,
    "hour": 2080.0,
}


def normalize_annual_salary(
    salary_min: float | None,
    salary_max: float | None,
    pay_period: str | None,
    contract_time: str | None = None,
) -> float | None:
    period = (pay_period or "").casefold().strip()
    period = {"hourly": "hour", "yearly": "year", "monthly": "month",
              "daily": "day", "weekly": "week"}.get(period, period)
    if period not in PERIOD_TO_ANNUAL:
        return None
    if period in {"hour", "day"} and (contract_time or "").casefold().replace("-", "_").replace(" ", "_") != "full_time":
        return None
    if any(x is not None and (x <= 0 or not isfinite(x)) for x in (salary_min, salary_max)):
        return None
    mid = None
    if salary_min is not None and salary_max is not None:
        mid = (salary_min + salary_max) / 2
    elif salary_min is not None:
        mid = float(salary_min)
    elif salary_max is not None:
        mid = float(salary_max)
    if mid is None:
        return None
    return mid * PERIOD_TO_ANNUAL[period]


def percentile(sorted_vals: list[float], p: float) -> float | None:
    if not sorted_vals:
        return None
    if len(sorted_vals) == 1:
        return sorted_vals[0]
    k = (len(sorted_vals) - 1) * p
    f = int(k)
    c = min(f + 1, len(sorted_vals) - 1)
    if f == c:
        return sorted_vals[f]
    return sorted_vals[f] + (sorted_vals[c] - sorted_vals[f]) * (k - f)


def global_pay_stats(
    rows: list[tuple[str, float, str]],
) -> dict | None:
    """rows: (posting_id, annual_amount, currency)"""
    if not rows:
        return None
    by_currency: dict[str, list[tuple[str, float]]] = {}
    for pid, amt, cur in rows:
        if cur:
            by_currency.setdefault(cur, []).append((pid, amt))
    if not by_currency:
        return None
    best_cur = max(sorted(by_currency), key=lambda c: len(by_currency[c]))
    pairs = by_currency[best_cur]
    amounts = sorted(a for _, a in pairs)
    ids = [p for p, _ in pairs]
    return {
        "currency": best_cur,
        "n_with_pay": len(amounts),
        "median_annual": median(amounts),
        "p25_annual": percentile(amounts, 0.25),
        "p75_annual": percentile(amounts, 0.75),
        "source_ids": ids,
    }