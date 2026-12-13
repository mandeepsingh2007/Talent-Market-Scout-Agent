import json
from types import SimpleNamespace

import httpx
import pytest
from langgraph.types import Command

from app.graph import build_graph
from app.llm import ModelError
from app.main import save_sample
from app.memory.store import saved_currency
from app.nodes import analyse, brief, clarify, fetch, plan
from app.nodes.analyse import BatchExtractionList
from app.schemas import BatchExtraction, MarketBrief, SearchPlan
from app.schemas.analysis import ClarityAssessment
from app.tools.adzuna import search_adzuna_jobs
from app.tools.quota import reserve_request
from app.utils import llm_structured


@pytest.fixture
def api(monkeypatch):
    api = SimpleNamespace(vague=False, pages=[], calls=[], clarity=0, batches=0, writings=0)

    def clarity(*args):
        api.clarity += 1
        return ClarityAssessment(is_clear=not api.vague, questions=["Which type?"] if api.vague else [])

    def planning(*args, **kwargs):
        return SearchPlan(title_variants=["Engineer", "Engineering associate"], location="Texas", country_code="us")

    def jobs(payload):
        api.calls.append(payload)
        page = api.pages.pop(0)
        if isinstance(page, str):
            return {"results": [], "error": page}
        return {"results": [{"id": str(i), "title": "Engineer", "description": "Postgres PostgreSQL SQL"}
                            for i in page]}

    def analysis(schema, system, human, **kwargs):
        api.batches += 1
        items = [BatchExtraction(posting_id=json.loads(line)["id"], relevant=True,
                                 skills=["Postgres", "PostgreSQL"]) for line in human.splitlines()[1:]]
        return BatchExtractionList(items=items)

    def writing(schema, system, human, **kwargs):
        api.writings += 1
        result = MarketBrief.model_validate(json.loads(human)["brief"])
        kwargs["check"](result)
        return result

    monkeypatch.setattr(clarify, "invoke_structured", clarity)
    monkeypatch.setattr(plan, "invoke_structured", planning)
    monkeypatch.setattr(fetch, "choose_page", lambda options, *args: options[0])
    monkeypatch.setattr(fetch, "search_adzuna_jobs", SimpleNamespace(invoke=jobs))
    monkeypatch.setattr(analyse, "invoke_structured", analysis)
    monkeypatch.setattr(brief, "invoke_structured", writing)
    return api


def config(thread):
    return {"configurable": {"thread_id": thread}}


def test_vague_one_round_invalid_edits_then_approved(api, tmp_path):
    api.vague = True
    g = build_graph()
    cfg = config("same")
    first = g.invoke({"user_request": "Engineer, Texas"}, cfg)
    assert first["__interrupt__"][0].value["questions"] == ["Which type?"]
    state = g.invoke(Command(resume={"Which type?": "unsure"}), cfg)
    approved = state["__interrupt__"][0].value["search_plan"]
    assert api.clarity == 1
    for value in [False, 0, -1, 1.5, "10"]:
        edits = dict(approved, target_count=value)
        state = g.invoke(Command(resume={"approved": True, "search_plan": edits}), cfg)
        assert "target_count" in state["__interrupt__"][0].value["error"]
        assert not api.calls
    state = g.invoke(Command(resume={"approved": False}), cfg)
    assert state["__interrupt__"] and not api.calls
    api.pages = [range(9), [0, 9]]
    edits = dict(approved, target_count=10, location="Austin")
    done = g.invoke(Command(resume={"approved": True, "search_plan": edits}), cfg)
    assert api.clarity == 1 and len(api.calls) == 2
    assert all(c["where"] == "Austin" and c["results_per_page"] == 10 for c in api.calls)
    assert done["fetch_retries"] == 1 and done["result"].postings_analysed == 10
    assert all(i.confidence.value == "Low" for i in done["result"].insights)
    save_sample(done, tmp_path)
    assert json.loads((tmp_path / "questions.json").read_text()) == [{"question": "Which type?", "answer": "unsure"}]
    assert MarketBrief.model_validate_json((tmp_path / "brief.json").read_bytes()) == done["result"]
    assert (tmp_path / "brief.md").read_text(encoding="utf-8") == done["result_markdown"]


@pytest.mark.parametrize("pages,route,n", [
    ([[], [], []], "insufficient_evidence", 0),
    ([[], [], range(3)], "brief", 3),
    (["timeout"], "fetch_failed", 0),
    ([range(3), "timeout"], "brief", 3),
    ([range(15)], "brief", 15),
    ([range(14), [0, 14]], "brief", 15),
    ([list(range(12)) + list(range(8)), range(12, 15)], "brief", 15),
])
def test_search_routes(api, pages, route, n):
    api.pages = list(pages)
    g, cfg = build_graph(), config("clear")
    paused = g.invoke({"user_request": "Electrical engineer, Austin"}, cfg)
    assert paused["__interrupt__"][0].value["type"] == "plan_approval" and not api.calls
    state = g.invoke(Command(resume={"approved": True}), cfg)
    assert state["run_route"] == route and state["result"].postings_analysed == n
    assert not api.pages and state["fetch_retries"] <= 2
    assert all(c["where"] == "Texas" for c in api.calls)
    if len(pages) == 3:
        assert [c["max_days_old"] for c in api.calls] == [30, 30, 60]
        assert [c["what"] for c in api.calls[:2]] == ["Engineer", "Engineering associate"]
    if not n:
        assert api.batches == api.writings == 0
        assert state["result"].status.value == route and route in state["result_markdown"]
        assert "hiring_outlook" not in state["result"].model_dump()
    else:
        assert api.writings == 1 and api.batches
        assert state["merged_analysis"].skills[0].count == n
        assert len(set(state["result"].insights[0].source_posting_ids)) == n
        if n < 15:
            assert all(i.confidence.value == "Low" for i in state["result"].insights)
    if "timeout" in pages:
        assert "timeout" in state["result_markdown"]


def test_user_preferences_not_thread_history(api):
    g = build_graph()
    for thread, uid, chosen, expected in [("one", "A", "INR", "INR"), ("two", "A", None, "INR"),
                                          ("three", "B", None, None), ("four", "A", "USD", "USD")]:
        cfg = config(thread)
        first = g.invoke({"user_request": "Engineer", "user_id": uid, "details": {"currency": chosen}}, cfg)
        assert first["details"].currency == expected
        assert not first["postings"] and not first["analysis_batches"]
        api.pages = [range(15)]
        g.invoke(Command(resume={"approved": True}), cfg)
        assert saved_currency(g.store, uid) == expected
    assert saved_currency(build_graph().store, "A") is None


@pytest.mark.parametrize("remaining", [0, 5])
def test_recheck_relevance_retains_good_ids_and_only_reviews_new_ads(api, monkeypatch, remaining):
    api.pages = [range(15), [0, 15, 16], [1, 15, *range(17, 30)]]
    seen = []
    extract = analyse.invoke_structured

    def review(*args, **kwargs):
        batch = extract(*args, **kwargs)
        for item in batch.items:
            seen.append(item.posting_id)
            item.relevant = int(item.posting_id) >= 15 - remaining
        return batch

    monkeypatch.setattr(analyse, "invoke_structured", review)
    g, cfg = build_graph(), config("review")
    paused = g.invoke({"user_request": "Engineer, Texas"}, cfg)
    edits = dict(paused["__interrupt__"][0].value["search_plan"], target_count=15)
    done = g.invoke(Command(resume={"approved": True, "search_plan": edits}), cfg)
    assert [c["max_days_old"] for c in api.calls] == [30, 30, 60]
    assert len(seen) == len(set(seen)) == 30 - remaining
    assert done["merged_analysis"].source_ids == [str(i) for i in range(15 - remaining, 30 - remaining)]
    assert done["merged_analysis"].skills[0].count == 15 and api.writings == 1
    assert "off-role" in done["result_markdown"]


@pytest.mark.parametrize("accepted,route", [(0, "insufficient_evidence"), (2, "brief")])
def test_only_repeated_ads_after_review(api, monkeypatch, accepted, route):
    api.pages = [range(15)] * 3
    extract = analyse.invoke_structured

    def review(*args, **kwargs):
        batch = extract(*args, **kwargs)
        for item in batch.items:
            item.relevant = int(item.posting_id) < accepted
        return batch

    monkeypatch.setattr(analyse, "invoke_structured", review)
    monkeypatch.setenv("GROQ_TPM_BUDGET", "20000")
    g, cfg = build_graph(), config("repeat")
    g.invoke({"user_request": "Engineer, Texas"}, cfg)
    done = g.invoke(Command(resume={"approved": True}), cfg)
    assert done["run_route"] == route and done["result"].postings_analysed == accepted
    assert done["fetch_retries"] == 2 and api.batches == 1 and len(api.calls) == 3


def test_no_broaden_after_review_if_quota_exhausted(api, monkeypatch):
    api.pages = [range(15)]
    fetch_page = fetch.search_adzuna_jobs.invoke
    extract = analyse.invoke_structured

    def review(*args, **kwargs):
        batch = extract(*args, **kwargs)
        for item in batch.items:
            item.relevant = False
        return batch

    monkeypatch.setattr(fetch.search_adzuna_jobs, "invoke", lambda payload: {
        **fetch_page(payload), "trial_left": 0, "run_left": 2,
    })
    monkeypatch.setattr(analyse, "invoke_structured", review)
    g, cfg = build_graph(), config("last-slot")
    g.invoke({"user_request": "Engineer, Texas"}, cfg)
    done = g.invoke(Command(resume={"approved": True}), cfg)
    assert done["run_route"] == "fetch_failed" and "limit reached" in done["result_markdown"]
    assert len(api.calls) == 1 and not api.writings


@pytest.mark.parametrize("prior,expected,route", [(0, 3, "brief"), (24, 1, "fetch_failed"), (25, 0, "fetch_failed")])
def test_graph_counts_http_retries_and_preserves_partial_ads(api, monkeypatch, prior, expected, route):
    for i in range(prior):
        reserve_request(f"old-{i}")
    monkeypatch.setenv("ADZUNA_APP_ID", "test")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test")
    monkeypatch.setattr(fetch, "search_adzuna_jobs", search_adzuna_jobs)
    monkeypatch.setattr("app.tools.adzuna.time.sleep", lambda _: None)

    def request(client, url, params):
        api.calls.append(params)
        if len(api.calls) == 1:
            return httpx.Response(503)
        return httpx.Response(200, json={"results": [{"id": "1", "title": "Engineer"}]})

    monkeypatch.setattr(httpx.Client, "get", request)
    g, cfg = build_graph(), config("quota")
    g.invoke({"user_request": "Engineer, Texas"}, cfg)
    assert not api.calls
    done = g.invoke(Command(resume={"approved": True}), cfg)
    assert len(api.calls) == expected and done["run_route"] == route
    if prior == 0:
        assert done["result"].postings_analysed == 1
        assert done["fetch_retries"] == 1 and "0/3 this run" in done["result_markdown"]
        assert "limit reached" in done["result_markdown"]
    else:
        assert not api.batches
        assert reserve_request("next-session") is None


def test_malformed_brief_repair_never_refetches(api, monkeypatch):
    api.pages = [range(15)]
    monkeypatch.setattr(brief, "invoke_structured", llm_structured.invoke_structured)
    calls = []

    def fake(model, system, human, *args):
        calls.append(system)
        draft = json.loads(human)["brief"]
        draft["summary"] = "There were 999999 jobs."
        return {"parsed": draft}

    monkeypatch.setattr(llm_structured, "invoke_groq", fake)
    model = FakeModel()
    monkeypatch.setattr(llm_structured, "get_llm", lambda: model)
    graph, cfg = build_graph(), config("repair")
    graph.invoke({"user_request": "Engineer"}, cfg)
    state = graph.invoke(Command(resume={"approved": True}), cfg)
    assert len(calls) == 2 and "summary" in calls[1] and len(api.calls) == 1
    assert model.methods == ["function_calling", "json_schema"]
    assert "999999" not in state["result_markdown"] and "verified metrics" in state["result_markdown"]


class FakeModel:
    def __init__(self):
        self.methods = []

    def with_structured_output(self, schema, **kwargs):
        self.methods.append(kwargs["method"])
        return self

    def model_copy(self, **kwargs):
        return self


def test_ui_two_pauses_and_new_request(api):
    from streamlit.testing.v1 import AppTest

    api.vague = True
    api.pages = [range(15)]
    app = AppTest.from_file("ui/streamlit_app.py", default_timeout=30).run()
    app.text_input[0].input("Engineer, Texas")
    app.text_input[1].input("INR")
    app.button[0].click().run()
    app.text_input[0].input("Electrical")
    app.button[0].click().run()
    assert app.text_area and not api.calls
    app.button[0].click().run()
    assert not app.exception and len(app.get("download_button")) == 2
    assert app.text_input[1].value == "INR"
    app.run()
    assert len(api.calls) == 1


def test_201_send_partial_failure_and_order_independent_merge(api, monkeypatch):
    from threading import Barrier, Lock

    api.pages = [range(i, min(i + 50, 201)) for i in range(0, 201, 50)]
    monkeypatch.setenv("ADZUNA_RUN_LIMIT", "7")
    monkeypatch.setenv("GROQ_TPM_BUDGET", "20000")
    worker = analyse.invoke_structured
    sizes = []
    lock, barrier = Lock(), Barrier(2, timeout=5)
    active = peak = 0

    def run(schema, system, human, **kwargs):
        nonlocal active, peak
        with lock:
            active += 1
            peak = max(peak, active)
            sizes.append(len(human.splitlines()) - 1)
            index = len(sizes)
        try:
            if index <= 2:
                barrier.wait()
            if index == 3:
                raise ModelError("test failure")
            return worker(schema, system, human, **kwargs)
        finally:
            with lock:
                active -= 1

    monkeypatch.setattr(analyse, "invoke_structured", run)
    g, cfg = build_graph(), config("201")
    paused = g.invoke({"user_request": "Engineer"}, cfg)
    edits = dict(paused["__interrupt__"][0].value["search_plan"], target_count=201)
    state = g.invoke(Command(resume={"approved": True, "search_plan": edits}), cfg)
    assert peak == 2 and len(sizes) >= 5 and max(sizes) <= 50 and sum(sizes) == 201
    merged = state["merged_analysis"]
    assert merged.total_relevant == len(set(merged.source_ids)) == 201
    assert merged.skills[0].count == 201 - sizes[2]
    assert "test failure" in state["result_markdown"]
    assert state["result"].insights[0].confidence.value == "Medium"
    state["analysis_batches"].reverse()
    assert analyse.merge_analysis(state)["merged_analysis"] == merged
