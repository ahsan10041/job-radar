from __future__ import annotations

import logging
import math
import time
from datetime import date, datetime
from typing import Any, Callable

from jobradar.config import ScrapingConfig, SearchBlock
from jobradar.models import Job
from jobradar.sources import SourceReport

log = logging.getLogger(__name__)

ScrapeFn = Callable[..., Any]

SITE_LABELS = {
    "linkedin": "LinkedIn",
    "indeed": "Indeed",
}


def _default_scrape(**kwargs):
    from jobspy import scrape_jobs

    return scrape_jobs(**kwargs)


def _clean(value: Any) -> Any:
    if value is None:
        return None
    if isinstance(value, float) and math.isnan(value):
        return None
    if value.__class__.__name__ in {"NaTType", "NAType"}:
        return None
    return value


def _as_date(value: Any) -> date | None:
    value = _clean(value)
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value)[:10])
    except ValueError:
        return None


def _rows(frame) -> list[dict]:
    if frame is None or len(frame) == 0:
        return []
    return frame.to_dict(orient="records")


def _to_job(row: dict, block: SearchBlock) -> Job | None:
    title = _clean(row.get("title"))
    url = _clean(row.get("job_url"))
    if not title or not url:
        return None
    return Job(
        source=SITE_LABELS.get(str(row.get("site")), str(row.get("site") or "unknown")),
        region=block.region,
        title=str(title).strip(),
        company=str(_clean(row.get("company")) or "").strip(),
        location=str(_clean(row.get("location")) or "").strip(),
        url=str(url),
        apply_url=_clean(row.get("job_url_direct")),
        description=str(_clean(row.get("description")) or ""),
        date_posted=_as_date(row.get("date_posted")),
        is_remote=bool(_clean(row.get("is_remote")) or block.remote),
    )


def _is_rate_limited(message: str) -> bool:
    return "429" in message or "rate limit" in message.lower()


def _record(frame, block: SearchBlock, reports: dict[str, SourceReport], jobs: list[Job]) -> int:
    rows = _rows(frame)
    for row in rows:
        job = _to_job(row, block)
        if job is None:
            continue
        site = str(row.get("site"))
        if site in reports:
            reports[site].fetched += 1
        jobs.append(job)
    return len(rows)


def fetch_search_block(
    block: SearchBlock,
    scraping: ScrapingConfig,
    scrape: ScrapeFn = _default_scrape,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[Job], list[SourceReport]]:
    reports = {site: SourceReport(f"{SITE_LABELS[site]} ({block.name})") for site in block.sites}
    jobs: list[Job] = []

    for index, query in enumerate(block.queries):
        if index:
            sleep(scraping.query_delay_seconds)
        kwargs = dict(
            site_name=list(block.sites),
            search_term=query,
            location=block.location,
            results_wanted=scraping.results_per_query,
            hours_old=scraping.hours_old,
            fetch_description=True,
            description_format="markdown",
            verbose=0,
        )
        if block.country_indeed:
            kwargs["country_indeed"] = block.country_indeed
        if block.remote:
            kwargs["is_remote"] = True

        try:
            frame = scrape(**kwargs)
        except Exception as exc:
            log.warning("%s: query %r failed: %s", block.name, query, exc)
            for site in block.sites:
                reports[site].error(f"{type(exc).__name__}: {str(exc)[:160]}")
            continue

        errors = dict((getattr(frame, "attrs", {}) or {}).get("errors", {}) or {})
        count = _record(frame, block, reports, jobs)

        limited = [site for site, message in errors.items() if message and _is_rate_limited(str(message))]
        if limited:
            log.info("%s: %s rate limited on %r, waiting %.0fs before one retry",
                     block.name, ", ".join(limited), query, scraping.rate_limit_backoff_seconds)
            sleep(scraping.rate_limit_backoff_seconds)
            try:
                retry = scrape(**{**kwargs, "site_name": limited})
            except Exception as exc:
                retry = None
                for site in limited:
                    errors[site] = f"{type(exc).__name__}: {exc}"
            if retry is not None:
                retry_errors = (getattr(retry, "attrs", {}) or {}).get("errors", {}) or {}
                for site in limited:
                    errors[site] = retry_errors.get(site)
                count += _record(retry, block, reports, jobs)

        for site, message in errors.items():
            if site in reports and message:
                reports[site].error(str(message)[:160])
        log.info("%s: %r returned %d rows", block.name, query, count)

    return jobs, list(reports.values())
