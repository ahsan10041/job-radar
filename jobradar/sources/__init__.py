from __future__ import annotations

import re
from dataclasses import dataclass, field

_URL_DETAIL = re.compile(r"(with url: |url: )?\S*[?/]\S*")
_SPACES = re.compile(r"\s+")
_FRIENDLY = [
    (re.compile(r"\b429\b|rate.?limit", re.I), "Rate limited by the site"),
    (re.compile(r"\b403\b|blocked", re.I), "Blocked by the site"),
    (re.compile(r"no job data returned", re.I), "No results returned"),
    (re.compile(r"timed? ?out|timeout", re.I), "Timed out"),
    (re.compile(r"\b5\d\d\b", re.I), "Site error"),
]


def friendly(message: str) -> str:
    """Turn raw scraper errors into short, readable notes for the digest."""
    cleaned = _SPACES.sub(" ", _URL_DETAIL.sub("", message)).strip()
    for pattern, label in _FRIENDLY:
        if pattern.search(message):
            return label
    return cleaned[:160] or "Unknown error"


@dataclass
class SourceReport:
    """Per-source health information shown at the bottom of the digest."""

    name: str
    fetched: int = 0
    _problems: dict[str, int] = field(default_factory=dict, repr=False)

    def error(self, message: str) -> None:
        key = friendly(message)
        self._problems[key] = self._problems.get(key, 0) + 1

    @property
    def errors(self) -> list[str]:
        return [msg if count == 1 else f"{msg} ({count} searches)" for msg, count in self._problems.items()]

    @property
    def ok(self) -> bool:
        return not self._problems
