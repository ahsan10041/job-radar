from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from datetime import date

_NON_ALNUM = re.compile(r"[^a-z0-9]+")
_COMPANY_SUFFIX = re.compile(
    r"\b(s\.?r\.?l\.?|s\.?p\.?a\.?|ltd|limited|pvt|private|inc|llc|gmbh|plc|co)\b\.?"
)


def normalize(text: str) -> str:
    text = unicodedata.normalize("NFKD", text or "").encode("ascii", "ignore").decode()
    return _NON_ALNUM.sub(" ", text.lower()).strip()


def normalize_company(text: str) -> str:
    return normalize(_COMPANY_SUFFIX.sub(" ", (text or "").lower()))


@dataclass
class Job:
    source: str
    region: str
    title: str
    company: str
    location: str
    url: str
    description: str = ""
    date_posted: date | None = None
    is_remote: bool = False
    apply_url: str | None = None
    experience_years: int | None = None
    language: str | None = None
    score: int | None = None
    track: str | None = None
    seniority: str | None = None
    italian_required: bool = False
    reason: str = ""
    flags: list[str] = field(default_factory=list)

    @property
    def identity(self) -> str:
        """Stable key used to recognise the same opening across sources and days."""
        return f"{normalize_company(self.company)}|{normalize(self.title)}|{self.region}"

    @property
    def url_key(self) -> str:
        return self.url.split("?")[0].rstrip("/").lower()
