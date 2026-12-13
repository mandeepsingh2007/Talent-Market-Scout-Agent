import math
import os
import threading
import time
from email.utils import parsedate_to_datetime
from functools import lru_cache

import groq
import httpx
from langchain_groq import ChatGroq


class ModelError(RuntimeError):
    """Safe to show in the UI: never include the raw provider response."""


def groq_model_name() -> str:
    return os.getenv("GROQ_MODEL", "qwen/qwen3.8-27b")


def groq_tpm_budget() -> int:
    try:
        limit = int(os.getenv("GROQ_TPM_BUDGET", "6000"))
        if limit > 0:
            return limit
    except ValueError:
        pass
    raise ModelError("GROQ_TPM_BUDGET must be a positive integer.")


def estimate_tokens(text: str) -> int:
    return max(1, math.ceil(len(text.encode("utf-8")) / 3))


def retry_delay(value: str | None, default: float) -> float:
    if value:
        try:
            seconds = float(value)
            if math.isfinite(seconds):
                return max(0, seconds)
        except ValueError:
            try:
                return max(0, parsedate_to_datetime(value).timestamp() - time.time())
            except (TypeError, ValueError, OverflowError):
                pass
    return default


class TokenBudget:
    def __init__(self, limit: int):
        self.limit = limit
        self.lock = threading.Lock()
        self.reset = time.monotonic() + 60
        self.used = 0
        self.blocked_until = 0
        self.provider_remaining = None

    def reserve(self, tokens: int) -> float:
        if tokens > min(self.limit, 131072):
            raise ModelError("Request exceeds Groq token budget. Shorten input or review TPM.")
        while True:
            with self.lock:
                now = time.monotonic()
                if now >= self.reset:
                    self.used, self.provider_remaining, self.reset = 0, None, now + 60
                wait_until = self.blocked_until
                if self.used + tokens > self.limit or (
                    self.provider_remaining is not None and tokens > self.provider_remaining
                ):
                    wait_until = max(wait_until, self.reset)
                if now >= wait_until:
                    self.used += tokens
                    if self.provider_remaining is not None:
                        self.provider_remaining -= tokens
                    return self.reset
            time.sleep(wait_until - now)

    def reconcile(self, window: float, estimate: int, actual: int):
        with self.lock:
            if window == self.reset:
                self.used += actual - estimate

    def headers(self, response: httpx.Response):
        remaining = response.headers.get("x-ratelimit-remaining-tokens", "")
        if remaining.isdigit():
            with self.lock:
                self.provider_remaining = int(remaining)

    def throttle(self, header: str | None):
        with self.lock:
            now = time.monotonic()
            delay = retry_delay(header, self.reset - now if now < self.reset else 60)
            self.blocked_until = max(self.blocked_until, now + delay)


@lru_cache(maxsize=1)
def shared_budget() -> TokenBudget:
    return TokenBudget(groq_tpm_budget())


@lru_cache(maxsize=1)
def get_llm() -> ChatGroq:
    if not os.getenv("GROQ_API_KEY"):
        raise ModelError("GROQ_API_KEY is not set.")
    name = groq_model_name()
    return ChatGroq(
        model=name, temperature=0, max_retries=0, timeout=45,
        reasoning_effort="none" if name == "qwen/qwen3.8-27b" else None,
        http_client=httpx.Client(event_hooks={"response": [shared_budget().headers]}),
    )


def invoke_groq(runnable, system: str, human: str, overhead: int, output: int):
    budget = shared_budget()
    estimate = estimate_tokens(system + human) + overhead + output
    for attempt in range(2):
        window = budget.reserve(estimate)
        try:
            result = runnable.invoke([("system", system), ("human", human)])
        except groq.RateLimitError as exc:
            budget.throttle(exc.response.headers.get("retry-after"))
            if attempt:
                raise ModelError("Groq rate limit persisted after one retry.") from None
            continue
        except groq.APIStatusError as exc:
            # Groq can put the validation code under error.code rather than on the exception.
            body = exc.body if isinstance(exc.body, dict) else {}
            error = body.get("error", body)
            code = getattr(exc, "code", None) or (error.get("code") if isinstance(error, dict) else None)
            if exc.status_code == 400 and code in ("tool_use_failed", "json_validate_failed"):
                raise ValueError("Response did not match the required schema") from None
            raise ModelError(f"Groq HTTP {exc.status_code}: check key and access to {groq_model_name()}.") from None
        except groq.GroqError:
            raise ModelError("Groq connection failed. Check network and configuration.") from None
        raw = result.get("raw") if isinstance(result, dict) else result
        usage = getattr(raw, "usage_metadata", None) or {}
        budget.reconcile(window, estimate, usage.get("total_tokens", estimate))
        return result