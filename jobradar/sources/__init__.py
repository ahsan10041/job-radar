from __future__ import annotations

import re
from dataclasses import dataclass, field

_URL_DETAIL = re.compile(r"(with url: |url: )?\S*[?/]\S*")
_SPACES = re.compile(r"\s+")


def _signature(message: str) -> str:
    return _SPACES.sub(" ", _URL_DETAIL.sub("", message)).strip().lower()[:120]


@dataclass
class SourceReport:
    """Per-source health information shown at the bottom of the digest."""

    name: str
    fetched: int = 0
    _problems: dict[str, list] = field(default_factory=dict, repr=False)

    def error(self, message: str) -> None:
        key = _signature(message)
        if key in self._problems:
            self._problems[key][1] += 1
        else:
            self._problems[key] = [_SPACES.sub(" ", _URL_DETAIL.sub("", message)).strip()[:200], 1]

    @property
    def errors(self) -> list[str]:
        return [msg if count == 1 else f"{msg} (x{count})" for msg, count in self._problems.values()]
