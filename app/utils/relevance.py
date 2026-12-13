import re

from app.schemas.posting import Posting


def is_relevant(posting: Posting, title_variants: list[str]) -> bool:
    title_l = posting.title.lower()
    desc_l = (posting.description or "")[:2000].lower()
    for variant in title_variants:
        v = variant.lower().strip()
        if not v:
            continue
        tokens = [t for t in re.split(r"[\s,/]+", v) if t]
        if not tokens:
            continue
        if all(re.search(r"(?<!\w)" + re.escape(t) + r"(?!\w)", title_l + " " + desc_l) for t in tokens):
            return True
    return False


def filter_relevant(postings: list[Posting], title_variants: list[str]) -> list[Posting]:
    return [p for p in postings if is_relevant(p, title_variants)]