import json
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import Mock

import groq
import httpx
import pytest
from langchain_groq import ChatGroq

from app import llm
from app.nodes import fetch
from app.nodes.analyse import BatchExtractionList
from app.schemas.analysis import ClarityAssessment
from app.tools.adzuna import SearchArgs, search_adzuna_jobs
from app.tools.quota import reserve_request
from app.utils import llm_structured


ARGS = SearchArgs(what="Analyst", where="Austin", country="us", page=1, results_per_page=10, max_days_old=30)


@pytest.fixture
def clock(monkeypatch):
    ticks = [0]
    monkeypatch.setattr(llm, "time", Mock(monotonic=lambda: sum(ticks), sleep=ticks.append))
    budget = llm.TokenBudget(6000)
    monkeypatch.setattr(llm, "shared_budget", lambda: budget)
    return ticks


def test_shared_tpm_and_reset(clock):
    budget = llm.shared_budget()
    budget.reserve(3500)
    budget.reserve(3500)
    assert clock == [0, 60]
    window = budget.reserve(100)
    budget.headers(httpx.Response(200, headers={"x-ratelimit-remaining-tokens": "15"}))
    budget.reconcile(window, 100, 50)
    budget.reserve(30)
    assert clock == [0, 60, 60]
    with pytest.raises(llm.ModelError):
        budget.reserve(6001)


@pytest.mark.parametrize("headers,wait", [({}, 60), ({"retry-after": "4"}, 4)])
def test_groq_one_retry(clock, headers, wait):
    runner = Mock()
    response = httpx.Response(429, request=httpx.Request("POST", "https://example.invalid"), headers=headers)
    runner.invoke.side_effect = groq.RateLimitError("busy", response=response, body=None)
    with pytest.raises(llm.ModelError, match="rate limit"):
        llm.invoke_groq(runner, "sys", "test", 50, 100)
    assert runner.invoke.call_count == 2 and clock == [0, wait]


@pytest.mark.parametrize("status,attempts", [(401, 1), (400, 1), (429, 2), (503, 2), ("timeout", 2)])
def test_adzuna_redacted_retries(monkeypatch, status, attempts):
    calls, waits = [], []

    def request(client, url, params):
        calls.append(params)
        if status == "timeout":
            raise httpx.ReadTimeout("app_key=do-not-leak")
        return httpx.Response(status, headers={"Retry-After": "3"}, text="do-not-leak")

    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "do-not-leak")
    monkeypatch.setattr(httpx.Client, "get", request)
    monkeypatch.setattr("app.tools.adzuna.time.sleep", waits.append)
    data = search_adzuna_jobs.invoke(ARGS.model_dump())
    assert "error" in data and "do-not-leak" not in str(data)
    assert len(calls) == attempts and calls[0] == calls[-1]
    assert waits == ([] if attempts == 1 else [1 if status == "timeout" else 3])


def test_trial_concurrent_runs_share_25_slots():
    with ThreadPoolExecutor(max_workers=5) as pool:
        reservations = list(pool.map(reserve_request, [f"thread-{i}" for i in range(30)]))
    assert sorted(r[0] for r in reservations if r is not None) == list(range(25))
    assert reserve_request("new-session") is None


def test_quota_storage_failure_blocks_http(tmp_path, monkeypatch):
    monkeypatch.setenv("ADZUNA_APP_ID", "id")
    monkeypatch.setenv("ADZUNA_APP_KEY", "test")
    monkeypatch.setattr("app.tools.quota.DATABASE", tmp_path / "missing" / "quota.sqlite3")
    get = Mock()
    monkeypatch.setattr(httpx.Client, "get", get)
    data = search_adzuna_jobs.invoke(ARGS.model_dump())
    assert "blocked" in data["error"] and data["attempts"] == 0
    get.assert_not_called()


def test_chatgroq_structured_and_tool_wire_format(monkeypatch, clock):
    requests = []

    def handler(request):
        payload = json.loads(request.content)
        requests.append(payload)
        if "response_format" in payload:
            fmt = payload["response_format"]
            assert fmt["type"] == "json_schema" and fmt["json_schema"]["name"] == "BatchExtractionList"
            item = {"posting_id": "1", "relevant": True, "skills": ["SQL"]}
            message = {"role": "assistant", "content": json.dumps({"items": [item]})}
        else:
            name = payload["tools"][0]["function"]["name"]
            args = {"is_clear": True} if name == "ClarityAssessment" else ARGS.model_dump()
            if len(requests) == 3:
                args["where"] = "Dallas"
            call = {"id": "call_1", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}
            message = {"role": "assistant", "content": None, "tool_calls": [call]}
        return httpx.Response(200, json={
            "id": "result", "model": llm.groq_model_name(), "created": 123, "object": "chat.completion",
            "choices": [{"index": 0, "message": message, "finish_reason": "stop" if message["content"] else "tool_calls"}],
            "usage": {"prompt_tokens": 80, "completion_tokens": 20, "total_tokens": 100},
        })

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        model = ChatGroq(api_key="test-only", model=llm.groq_model_name(), http_client=client, max_retries=0)
        monkeypatch.setattr(llm_structured, "get_llm", lambda: model)
        monkeypatch.setattr(fetch, "get_llm", lambda: model)
        assert llm_structured.invoke_structured(ClarityAssessment, "system", "input").is_clear
        assert len(requests) == 1
        assert requests[0].get("max_tokens", requests[0].get("max_completion_tokens")) == 600
        batch = llm_structured.invoke_structured(BatchExtractionList, "system", "input", use_json_schema=True)
        assert batch.items[0].skills == ["SQL"]
        assert fetch.choose_page([ARGS], 0, "") == ARGS
        assert len(requests) == 4
        assert requests[2].get("max_tokens", requests[2].get("max_completion_tokens")) == 220
        assert llm.shared_budget().used < 1000


def test_repeated_or_invalid_tool_page_rejected(monkeypatch):
    model = Mock()
    monkeypatch.setattr(fetch, "get_llm", lambda: model)
    invalid = Mock(tool_calls=[{"name": "search_jobs", "args": ARGS.model_dump()}])
    calls = Mock(return_value=invalid)
    monkeypatch.setattr(fetch, "invoke_groq", calls)
    with pytest.raises(llm.ModelError):
        fetch.choose_page([ARGS.model_copy(update={"page": 2})], 5, "")
    assert calls.call_count == 2


@pytest.mark.parametrize("code", ["tool_use_failed", "json_validate_failed"])
def test_groq_nested_validation_error_gets_one_repair(monkeypatch, clock, code):
    response = httpx.Response(400, request=httpx.Request("POST", "https://example.invalid"))
    invalid = groq.BadRequestError("validation", response=response,
                                   body={"error": {"code": code}})
    runner = Mock()
    runner.invoke.side_effect = [invalid, Mock(
        tool_calls=[{"name": "search_jobs", "args": ARGS.model_dump()}], usage_metadata={}
    )]
    model = Mock()
    model.bind_tools.return_value = runner
    monkeypatch.setattr(fetch, "get_llm", lambda: model)
    assert fetch.choose_page([ARGS], 0, "") == ARGS
    assert runner.invoke.call_count == 2
