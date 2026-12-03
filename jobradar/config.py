from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

REGIONS = ("italy", "pakistan")
JOBSPY_SITES = ("linkedin", "indeed", "glassdoor", "google")


@dataclass
class SearchBlock:
    name: str
    region: str
    sites: list[str]
    queries: list[str]
    location: str | None = None
    remote: bool = False
    country_indeed: str | None = None


@dataclass
class ScrapingConfig:
    results_per_query: int = 20
    hours_old: int = 26
    query_delay_seconds: float = 4.0


@dataclass
class RozeeConfig:
    enabled: bool = True
    queries: list[str] = field(default_factory=list)
    max_detail_pages: int = 40
    delay_seconds: float = 1.5


@dataclass
class MustakbilConfig:
    enabled: bool = True
    feed_url: str = "https://rss.mustakbil.com/jobs-rss?c=162"
    category_pattern: str = r"\bIT\b|software|computer|data|web|engineer"


@dataclass
class FilterConfig:
    max_age_days: int = 4
    max_years_required: int = 3
    title_include: list[re.Pattern] = field(default_factory=list)
    title_exclude: list[re.Pattern] = field(default_factory=list)
    italian_required_patterns: list[re.Pattern] = field(default_factory=list)


@dataclass
class ScoringConfig:
    models: list[str] = field(default_factory=lambda: ["gemini-flash-latest"])
    batch_size: int = 8
    max_description_chars: int = 1800
    min_score: int = 55


@dataclass
class DigestConfig:
    subject_prefix: str = "Job Radar"
    max_per_region: int = 15
    send_when_empty: bool = True
    cv_labels: dict[str, dict[str, str]] = field(default_factory=dict)


@dataclass
class StateConfig:
    path: Path = Path("state/seen.json")
    ttl_days: int = 60


@dataclass
class Settings:
    profile: str
    scraping: ScrapingConfig
    searches: list[SearchBlock]
    rozee: RozeeConfig
    mustakbil: MustakbilConfig
    filters: FilterConfig
    scoring: ScoringConfig
    digest: DigestConfig
    state: StateConfig


class ConfigError(ValueError):
    pass


def _compile(patterns: list[str], label: str) -> list[re.Pattern]:
    compiled = []
    for pattern in patterns or []:
        try:
            compiled.append(re.compile(pattern, re.IGNORECASE))
        except re.error as exc:
            raise ConfigError(f"Invalid regex in {label}: {pattern!r} ({exc})") from exc
    return compiled


def _search_block(raw: dict) -> SearchBlock:
    block = SearchBlock(
        name=raw["name"],
        region=raw["region"],
        sites=[s.lower() for s in raw.get("sites", [])],
        queries=list(raw.get("queries", [])),
        location=raw.get("location"),
        remote=bool(raw.get("remote", False)),
        country_indeed=raw.get("country_indeed"),
    )
    if block.region not in REGIONS:
        raise ConfigError(f"Search '{block.name}': region must be one of {REGIONS}")
    unknown = set(block.sites) - set(JOBSPY_SITES)
    if unknown:
        raise ConfigError(f"Search '{block.name}': unsupported sites {sorted(unknown)}")
    if not block.queries:
        raise ConfigError(f"Search '{block.name}': at least one query is required")
    if {"indeed", "glassdoor"} & set(block.sites) and not block.country_indeed:
        raise ConfigError(f"Search '{block.name}': country_indeed is required for Indeed/Glassdoor")
    return block


def load_settings(path: str | Path) -> Settings:
    path = Path(path)
    with path.open(encoding="utf-8") as fh:
        raw = yaml.safe_load(fh) or {}

    profile = (raw.get("profile") or "").strip()
    if not profile:
        raise ConfigError("'profile' must describe the candidate for scoring")

    filters_raw = raw.get("filters", {})
    state_raw = raw.get("state", {})
    state_path = Path(state_raw.get("path", "state/seen.json"))
    if not state_path.is_absolute():
        state_path = path.parent.parent / state_path

    return Settings(
        profile=profile,
        scraping=ScrapingConfig(**raw.get("scraping", {})),
        searches=[_search_block(b) for b in raw.get("searches", [])],
        rozee=RozeeConfig(**raw.get("rozee", {})),
        mustakbil=MustakbilConfig(**raw.get("mustakbil", {})),
        filters=FilterConfig(
            max_age_days=filters_raw.get("max_age_days", 4),
            max_years_required=filters_raw.get("max_years_required", 3),
            title_include=_compile(filters_raw.get("title_include"), "title_include"),
            title_exclude=_compile(filters_raw.get("title_exclude"), "title_exclude"),
            italian_required_patterns=_compile(
                filters_raw.get("italian_required_patterns"), "italian_required_patterns"
            ),
        ),
        scoring=ScoringConfig(**raw.get("scoring", {})),
        digest=DigestConfig(**raw.get("digest", {})),
        state=StateConfig(path=state_path, ttl_days=state_raw.get("ttl_days", 60)),
    )
