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
    "glassdoor": "Glassdoor",
    "google": "Google Jobs",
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


def fetch_search_block(
    block: SearchBlock,
    scraping: ScrapingConfig,
    scrape: ScrapeFn = _default_scrape,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[Job], list[SourceReport]]:
    reports = {site: SourceReport(f"{SITE_LABELS[site]} ({block.name})") for site in block.sites}
    jobs: list[Job] = []
    board_sites = [s for s in block.sites if s != "google"]

    calls: list[tuple[list[str], dict]] = []
    for query in block.queries:
        if board_sites:
            kwargs = dict(
                site_name=board_sites,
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
            calls.append((board_sites, kwargs))
        if "google" in block.sites:
            where = f" in {block.location}" if block.location else ""
            calls.append(
                (
                    ["google"],
                    dict(
                        site_name=["google"],
                        google_search_term=f"{query} jobs{where} since yesterday",
                        results_wanted=scraping.results_per_query,
                        verbose=0,
                    ),
                )
            )

    for index, (sites, kwargs) in enumerate(calls):
        if index:
            sleep(scraping.query_delay_seconds)
        query = kwargs.get("search_term") or kwargs.get("google_search_term")
        try:
            frame = scrape(**kwargs)
        except Exception as exc:
            log.warning("%s: query %r failed: %s", block.name, query, exc)
            for site in sites:
                reports[site].error(f"{type(exc).__name__}: {str(exc)[:160]}")
            continue

        for site, message in (getattr(frame, "attrs", {}) or {}).get("errors", {}).items():
            if site in reports and message:
                reports[site].error(str(message)[:160])

        for row in _rows(frame):
            job = _to_job(row, block)
            if job is None:
                continue
            site = str(row.get("site"))
            if site in reports:
                reports[site].fetched += 1
            jobs.append(job)
        log.info("%s: %r returned %d rows", block.name, query, len(_rows(frame)))

    return jobs, list(reports.values())
