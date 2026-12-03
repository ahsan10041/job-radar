from __future__ import annotations

import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, timedelta

from langdetect import DetectorFactory, LangDetectException, detect

from jobradar.config import FilterConfig
from jobradar.models import Job

DetectorFactory.seed = 0

_YEARS_RE = re.compile(
    r"(?P<low>\d{1,2})\s*(?:\+|plus)?\s*(?:(?:-|–|to|a)\s*(?P<high>\d{1,2})\s*)?"
    r"(?:years?|yrs?|anni|anno)\b",
    re.IGNORECASE,
)
_EXPERIENCE_CONTEXT = re.compile(r"experience|esperienza|exp\b|background|working", re.IGNORECASE)
_EXCLUDE_CONTEXT = re.compile(r"\b(company|founded|history|since|old|age|warranty|contract)\b", re.IGNORECASE)


@dataclass
class FilterStats:
    dropped: Counter = field(default_factory=Counter)

    def drop(self, reason: str) -> None:
        self.dropped[reason] += 1


def title_matches(title: str, config: FilterConfig) -> bool:
    if not any(p.search(title) for p in config.title_include):
        return False
    return not any(p.search(title) for p in config.title_exclude)


def required_years(text: str) -> int | None:
    """Smallest number of years of experience a description asks for, if stated."""
    found: list[int] = []
    for match in _YEARS_RE.finditer(text or ""):
        window = text[max(0, match.start() - 80): match.end() + 80]
        if not _EXPERIENCE_CONTEXT.search(window) or _EXCLUDE_CONTEXT.search(window):
            continue
        low = int(match.group("low"))
        if 0 < low <= 20:
            found.append(low)
    return min(found) if found else None


def requires_italian(text: str, config: FilterConfig) -> bool:
    return any(p.search(text or "") for p in config.italian_required_patterns)


def detect_language(text: str) -> str | None:
    sample = (text or "").strip()[:2000]
    if len(sample) < 80:
        return None
    try:
        return detect(sample)
    except LangDetectException:
        return None


def apply_rules(jobs: list[Job], config: FilterConfig, today: date | None = None) -> tuple[list[Job], FilterStats]:
    today = today or date.today()
    oldest = today - timedelta(days=config.max_age_days)
    stats = FilterStats()
    kept: list[Job] = []
    for job in jobs:
        if not title_matches(job.title, config):
            stats.drop("title not relevant")
            continue
        if job.date_posted and job.date_posted < oldest:
            stats.drop("older than max_age_days")
            continue
        years = job.experience_years if job.experience_years is not None else required_years(job.description)
        if years is not None and years > config.max_years_required:
            stats.drop("too much experience required")
            continue
        if requires_italian(job.description, config):
            stats.drop("fluent Italian required")
            continue
        job.experience_years = years
        job.language = detect_language(job.description)
        if job.language == "it":
            job.flags.append("Posting in Italian")
        if job.is_remote:
            job.flags.append("Remote")
        kept.append(job)
    return kept, stats
