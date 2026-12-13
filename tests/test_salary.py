from app.nodes.analyse import merge_analysis
from app.schemas.posting import Posting
from app.schemas.search_plan import HiringDetails
from app.utils.confidence import posting_confidence
from app.utils.salary import normalize_annual_salary, global_pay_stats
from app.utils.skills import merge_skill_counts


def test_monthly_to_annual():
    assert normalize_annual_salary(5000, 5000, "month") == 60000.0


def test_global_pay_median():
    rows = [("a", 100.0, "USD"), ("b", 200.0, "USD"), ("c", 300.0, "USD")]
    stats = global_pay_stats(rows)
    assert stats is not None
    assert stats["median_annual"] == 200.0
    assert stats["n_with_pay"] == 3


def test_disclosure_and_comparable_salary_are_different():
    base = {"title": "Analyst", "salary_currency": "USD", "salary_is_predicted": "0",
            "salary_period": "year", "salary_min": 62400}
    rows = [
        {}, {"salary_min": 30, "salary_period": "hour", "contract_time": "full_time"},
        {"salary_min": 60000, "salary_max": 68000}, {"salary_min": None},
        {"salary_is_predicted": "1"}, {"salary_period": None}, {"salary_currency": "INR"},
        {"salary_period": "hour", "contract_time": "part_time"}, {"salary_currency": None},
    ]
    postings = [Posting.from_adzuna(dict(base | row, id=str(i))) for i, row in enumerate(rows)]
    state = merge_analysis({"postings": postings, "analysis_batches": [], "fetch_failed": False,
                            "details": HiringDetails(currency="USD"), "run_notes": []})
    pay = state["merged_analysis"].pay
    assert pay.source_ids == ["0", "1", "2"]
    assert pay.median_annual == 62400 and pay.p25_annual == 62400 and pay.p75_annual == 63200
    assert pay.disclosure_pct == 700 / 9
    notes = " ".join(state["run_notes"])
    assert "1 missing" in notes and "1 predicted" in notes and "2,080" in notes


def test_confidence_boundaries_and_unique_skills():
    assert [posting_confidence(n).value for n in (14, 15, 39, 40)] == ["Low", "Medium", "Medium", "High"]
    assert posting_confidence(50, incomplete=True).value == "Medium"
    rows = [("1", ["Java", "JavaScript", "Postgres", "POSTGRESQL"]), ("1", ["postgres"]), ("2", ["Postgres"])]
    assert merge_skill_counts(rows) == [
        ("PostgreSQL", 2, ["1", "2"]), ("Java", 1, ["1"]), ("JavaScript", 1, ["1"])
    ]