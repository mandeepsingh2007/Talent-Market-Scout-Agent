import hashlib
import unicodedata

from app.schemas.posting import Posting


def _fingerprint(p: Posting) -> str:
    fields = (p.title, p.company, p.location_display)
    normalized = "|".join(" ".join(unicodedata.normalize("NFKC", s).casefold().split()) for s in fields)
    return "fallback-" + hashlib.sha256(normalized.encode()).hexdigest()[:20]


def dedupe_postings(postings: list[Posting]) -> list[Posting]:
    unique: dict[str, Posting] = {}
    known = {_fingerprint(p) for p in postings if p.id and not p.id.startswith("fallback-")}
    for p in postings:
        if not p.id:
            p = p.model_copy(update={"id": _fingerprint(p)})
        if p.id not in known:
            unique.setdefault(p.id, p)
    return list(unique.values())