from app.nodes.notice import route_after_dedupe_label


def test_route_broaden_when_below_minimum():
    state = {
        "postings": [{"id": "1"}],
        "fetch_retries": 0,
        "fetch_failed": False,
        "search_plan": {
            "title_variants": ["Data Analyst"],
            "location": "Bangalore",
            "target_count": 50,
        },
    }
    assert route_after_dedupe_label(state) == "broaden"


def test_route_analyse_with_some_ads_after_max_broaden():
    state = {
        "postings": [{"id": "1"}] * 5,
        "fetch_retries": 2,
        "fetch_failed": False,
        "search_plan": {
            "title_variants": ["Data Analyst"],
            "location": "Bangalore",
            "target_count": 50,
        },
    }
    assert route_after_dedupe_label(state) == "analyse"