import os
import sqlite3
from contextlib import closing
from pathlib import Path


TRIAL_LIMIT = 25
DATABASE = Path(__file__).resolve().parents[2] / ".adzuna-quota.sqlite3"


def run_limit() -> int:
    try:
        limit = int(os.getenv("ADZUNA_RUN_LIMIT", "3"))
    except ValueError:
        return 3
    return limit if 1 <= limit <= TRIAL_LIMIT else 3


def reserve_request(run_id: str) -> tuple[int, int] | None:
    """Commit one slot before HTTP. Separate CLI processes and UI sessions share this lock."""
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS requests (run_id TEXT NOT NULL)")
        total, current = db.execute(
            "SELECT COUNT(*), COUNT(CASE WHEN run_id = ? THEN 1 END) FROM requests", (run_id,)
        ).fetchone()
        if total >= TRIAL_LIMIT or current >= run_limit():
            return None
        db.execute("INSERT INTO requests VALUES (?)", (run_id,))
        return TRIAL_LIMIT - total - 1, run_limit() - current - 1
