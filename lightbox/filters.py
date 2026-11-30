"""Display filters based on photo metadata."""

import datetime as dt
import re
from dataclasses import dataclass
from typing import FrozenSet, Optional, Tuple

from .constants import KINDS
from .labels import ALL_LABEL_KEYS

RATING_MODES = (
    ("any", "Any rating"),
    ("at_least", "At least"),
    ("exactly", "Exactly"),
    ("at_most", "At most"),
    ("rejected", "Rejected photos only"),
)


@dataclass(frozen=True)
class FilterCriteria:
    rating_mode: str = "any"
    rating_value: int = 1               # 0 (no rating) to 5
    hide_rejected: bool = False
    labels: FrozenSet[str] = ALL_LABEL_KEYS
    kinds: FrozenSet[str] = frozenset(KINDS)
    keywords: Tuple[str, ...] = ()
    keyword_mode: str = "any"           # "any" or "all"
    no_keywords_only: bool = False
    camera: str = ""
    lens: str = ""
    date_from: Optional[dt.date] = None
    date_to: Optional[dt.date] = None
    name_contains: str = ""

    def is_active(self):
        return self != FilterCriteria()


def parse_date(text):
    """Parse "YYYY-MM-DD" (also "YYYY-MM" and "YYYY"). None if empty or invalid."""
    text = (text or "").strip()
    m = re.fullmatch(r"(\d{4})(?:[-/.](\d{1,2})(?:[-/.](\d{1,2}))?)?", text)
    if not m:
        return None
    year, month, day = m.groups()
    try:
        return dt.date(int(year), int(month or 1), int(day or 1))
    except ValueError:
        return None


def split_keywords(text):
    return tuple(w.strip() for w in (text or "").split(",") if w.strip())


def matches(item, c, scheme):
    meta = item.meta
    rating = meta.rating if meta else 0

    if c.rating_mode == "rejected":
        if rating != -1:
            return False
    else:
        if c.hide_rejected and rating == -1:
            return False
        if c.rating_mode in ("at_least", "exactly", "at_most") and rating == -1:
            return False
        if c.rating_mode == "at_least" and rating < c.rating_value:
            return False
        if c.rating_mode == "exactly" and rating != c.rating_value:
            return False
        if c.rating_mode == "at_most" and rating > c.rating_value:
            return False

    if c.labels != ALL_LABEL_KEYS:
        if scheme.filter_key(meta.label if meta else "") not in c.labels:
            return False

    if item.kind not in c.kinds:
        return False

    have = {w.casefold() for w in (meta.keywords if meta else [])}
    if c.no_keywords_only:
        if have:
            return False
    elif c.keywords:
        wanted = {w.casefold() for w in c.keywords}
        if c.keyword_mode == "all":
            if not wanted <= have:
                return False
        elif not wanted & have:
            return False

    if c.camera and (meta.camera if meta else "") != c.camera:
        return False
    if c.lens and (meta.lens if meta else "") != c.lens:
        return False

    if c.date_from or c.date_to:
        taken = meta.date_taken if meta else None
        if taken is None:
            return False
        day = taken.date()
        if c.date_from and day < c.date_from:
            return False
        if c.date_to and day > c.date_to:
            return False

    if c.name_contains and c.name_contains.casefold() not in item.name.casefold():
        return False
    return True
