from enum import Enum
from typing import Literal

from pydantic import BaseModel, Field


class RunNoticeStatus(str, Enum):
    insufficient_evidence = "insufficient_evidence"
    fetch_failed = "fetch_failed"


class RunNotice(BaseModel):
    status: RunNoticeStatus
    reason: str
    run_notes: list[str] = Field(default_factory=list)
    postings_analysed: int = 0

    kind: Literal["run_notice"] = "run_notice"