import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))


@pytest.fixture(autouse=True)
def isolated_adzuna_quota(tmp_path, monkeypatch):
    monkeypatch.setattr("app.tools.quota.DATABASE", tmp_path / "quota.sqlite3")
    monkeypatch.delenv("ADZUNA_RUN_LIMIT", raising=False)