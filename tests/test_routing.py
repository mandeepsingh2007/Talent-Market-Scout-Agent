from app.schemas.search_plan import SearchPlan
from app.utils.routing import has_enough_postings, minimum_threshold, can_broaden


def test_minimum_threshold_caps_at_target():
    plan = SearchPlan(title_variants=["Data Analyst"], location="Bangalore", target_count=10)
    assert minimum_threshold(plan) == 10


def test_minimum_threshold_default_cap():
    plan = SearchPlan(title_variants=["Data Analyst"], location="Bangalore", target_count=50)
    assert minimum_threshold(plan) == 15


def test_broaden_max_two():
    assert can_broaden(0)
    assert can_broaden(1)
    assert not can_broaden(2)


def test_has_enough():
    plan = SearchPlan(title_variants=["Engineer"], location="Texas", target_count=50)
    assert not has_enough_postings(14, plan)
    assert has_enough_postings(15, plan)