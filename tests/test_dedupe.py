from app.schemas.posting import Posting
from app.utils.dedupe import dedupe_postings


def test_dedupe_by_id_and_fingerprint():
    a = Posting(id="1", title="Data Analyst", company="Acme")
    b = Posting(id="1", title="Data Analyst", company="Acme")
    c = Posting(id="2", title="Data Analyst", company="Acme")
    out = dedupe_postings([a, b, c, Posting(id="", title="data  analyst", company="ACME")])
    assert [p.id for p in out] == ["1", "2"]


def test_missing_ids_keep_distinct_locations():
    jobs = [Posting(id="", title="Engineer", company="Acme", location_display=s)
            for s in ("Austin", "  AUSTIN ", "Dallas")]
    out = dedupe_postings(jobs)
    assert len({p.id for p in out}) == 2 and all(p.id for p in out)