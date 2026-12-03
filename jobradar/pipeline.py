from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Callable

from jobradar.config import Settings
from jobradar.digest import Digest, build_digest
from jobradar.filters import FilterStats, apply_rules, title_matches
from jobradar.models import Job
from jobradar.scoring import GenerateFn, Scorer, ScoringReport
from jobradar.sources import SourceReport
from jobradar.sources import jobspy_source, mustakbil, rozee
from jobradar.state import SeenStore, dedupe

log = logging.getLogger(__name__)


@dataclass
class Hooks:
    """Injection points so tests can run the pipeline without network access."""

    scrape: Callable | None = None
    rozee_get: Callable[[str], str] | None = None
    mustakbil_get: Callable[[str], bytes] | None = None
    generate: GenerateFn | None = None
    sleep: Callable[[float], None] | None = None


@dataclass
class RunResult:
    digest: Digest
    scored: list[Job]
    sources: list[SourceReport]
    filter_stats: FilterStats
    scoring: ScoringReport
    store: SeenStore
    considered: int
    errors: list[str] = field(default_factory=list)

    def commit_state(self) -> None:
        for job in self.scored:
            self.store.add(job)
        self.store.save()


def _kwargs(**pairs):
    return {k: v for k, v in pairs.items() if v is not None}


def collect(settings: Settings, store: SeenStore, hooks: Hooks) -> tuple[list[Job], list[SourceReport]]:
    jobs: list[Job] = []
    reports: list[SourceReport] = []
    sleep_kw = _kwargs(sleep=hooks.sleep)

    for block in settings.searches:
        found, block_reports = jobspy_source.fetch_search_block(
            block, settings.scraping, **_kwargs(scrape=hooks.scrape), **sleep_kw
        )
        jobs += found
        reports += block_reports

    def title_ok(title: str) -> bool:
        return title_matches(title, settings.filters)

    found, report = rozee.fetch_rozee(
        settings.rozee, title_ok, store.has_url, **_kwargs(fetch=hooks.rozee_get), **sleep_kw
    )
    jobs += found
    reports.append(report)

    found, report = mustakbil.fetch_mustakbil(settings.mustakbil, title_ok, **_kwargs(fetch=hooks.mustakbil_get))
    jobs += found
    reports.append(report)
    return jobs, reports


def run(settings: Settings, today: date | None = None, hooks: Hooks | None = None) -> RunResult:
    today = today or date.today()
    hooks = hooks or Hooks()
    store = SeenStore(settings.state.path, settings.state.ttl_days, today)

    collected, reports = collect(settings, store, hooks)
    unique = dedupe(collected)
    new = [job for job in unique if not store.has(job)]
    log.info("Collected %d postings, %d unique, %d not seen before", len(collected), len(unique), len(new))

    kept, filter_stats = apply_rules(new, settings.filters, today)
    log.info("%d postings passed the rule filters", len(kept))

    scorer = Scorer(settings.scoring, settings.profile, hooks.generate, **_kwargs(sleep=hooks.sleep))
    scoring = scorer.score(kept)

    digest = build_digest(
        kept,
        settings.digest,
        settings.scoring.min_score,
        reports,
        filter_stats,
        scoring,
        considered=len(new),
        run_date=today,
    )
    return RunResult(
        digest=digest,
        scored=kept,
        sources=reports,
        filter_stats=filter_stats,
        scoring=scoring,
        store=store,
        considered=len(new),
    )


def write_outputs(result: RunResult, out_dir: Path) -> None:
    out_dir.mkdir(parents=True, exist_ok=True)
    (out_dir / "digest.html").write_text(result.digest.html, encoding="utf-8")
    (out_dir / "digest.txt").write_text(result.digest.text, encoding="utf-8")
    records = []
    for job in sorted(result.scored, key=lambda j: -(j.score or 0)):
        record = asdict(job)
        record["date_posted"] = job.date_posted.isoformat() if job.date_posted else None
        record["description"] = (job.description or "")[:500]
        records.append(record)
    (out_dir / "jobs.json").write_text(json.dumps(records, indent=2, ensure_ascii=False), encoding="utf-8")
