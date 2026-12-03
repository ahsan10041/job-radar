from __future__ import annotations

import html
import logging
import re
import time
from datetime import datetime
from typing import Callable
from urllib.parse import quote

import requests
from bs4 import BeautifulSoup

from jobradar.config import RozeeConfig
from jobradar.models import Job
from jobradar.sources import SourceReport

log = logging.getLogger(__name__)

SEARCH_URL = "https://www.rozee.pk/job/jsearch/q/{query}"
JOB_URL = "https://www.rozee.pk/{slug}-jobs-{job_id}"
USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0 Safari/537.36"
)

LINK_RE = re.compile(r"(?:https?:)?//(?:www\.)?rozee\.pk/([a-z0-9-]+?)-jobs-(\d+)", re.IGNORECASE)
TITLE_RE = re.compile(r"^(?P<title>.+?) Jobs?, (?P<city>[^,]+), (?P<company>.+?)(?: - ROZEE\.PK)?$")
LABEL_RE = {
    "posted": re.compile(r"Posting Date:?\s*([A-Z][a-z]{2} \d{1,2}, \d{4})"),
    "location": re.compile(r"Job Location:?\s*([^\n]+)"),
    "career_level": re.compile(r"Career Level:?\s*([^\n]+)"),
    "job_type": re.compile(r"Job Type:?\s*([^\n]+)"),
    "min_experience": re.compile(r"Minimum Experience:?\s*(Fresh|\d+)", re.IGNORECASE),
    "max_experience": re.compile(r"Maximum Experience:?\s*(Fresh|\d+)", re.IGNORECASE),
}
REMOTE_RE = re.compile(r"\b(remote|work from home|wfh)\b", re.IGNORECASE)

Fetch = Callable[[str], str]


def _http_get(url: str) -> str:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=25)
    response.raise_for_status()
    return response.text


def extract_listing_links(page: str) -> list[tuple[str, str]]:
    """Return unique (slug, job_id) pairs found anywhere in a search results page."""
    page = page.replace("\\/", "/")
    seen: dict[str, str] = {}
    for slug, job_id in LINK_RE.findall(page):
        seen.setdefault(job_id, slug.lower())
    return [(slug, job_id) for job_id, slug in seen.items()]


def slug_to_text(slug: str) -> str:
    return slug.replace("-", " ")


def _years(value: str | None) -> int | None:
    if not value:
        return None
    return 0 if value.lower() == "fresh" else int(value)


def parse_job_page(page: str, url: str) -> Job | None:
    soup = BeautifulSoup(page, "html.parser")
    og_title = soup.find("meta", attrs={"property": "og:title"})
    raw_title = (og_title.get("content") if og_title else None) or (
        soup.title.get_text(strip=True) if soup.title else ""
    )
    raw_title = html.unescape(raw_title or "").strip()
    match = TITLE_RE.match(raw_title)
    if not match:
        return None

    for tag in soup(["script", "style", "noscript"]):
        tag.decompose()
    text = soup.get_text("\n", strip=True)

    def label(name: str) -> str | None:
        found = LABEL_RE[name].search(text)
        return found.group(1).strip() if found else None

    posted = None
    if label("posted"):
        try:
            posted = datetime.strptime(label("posted"), "%b %d, %Y").date()
        except ValueError:
            posted = None

    og_description = soup.find("meta", attrs={"property": "og:description"})
    description_parts = [text]
    if og_description and og_description.get("content"):
        description_parts.insert(0, html.unescape(og_description["content"]))

    min_years = _years(label("min_experience"))
    location = label("location") or f"{match['city'].strip()}, Pakistan"
    job_type = label("job_type") or ""

    return Job(
        source="Rozee.pk",
        region="pakistan",
        title=match["title"].strip(),
        company=match["company"].strip(),
        location=location,
        url=url,
        description="\n".join(description_parts),
        date_posted=posted,
        is_remote=bool(REMOTE_RE.search(f"{location} {job_type}")),
        experience_years=min_years,
    )


def fetch_rozee(
    config: RozeeConfig,
    title_ok: Callable[[str], bool],
    already_seen: Callable[[str], bool],
    fetch: Fetch = _http_get,
    sleep: Callable[[float], None] = time.sleep,
) -> tuple[list[Job], SourceReport]:
    report = SourceReport("Rozee.pk")
    if not config.enabled:
        return [], report

    candidates: dict[str, str] = {}
    for query in config.queries:
        try:
            page = fetch(SEARCH_URL.format(query=quote(query)))
        except Exception as exc:
            report.error(f"search page: {type(exc).__name__}: {str(exc)[:160]}")
            continue
        links = extract_listing_links(page)
        if not links:
            report.error("search page: no listings found (layout may have changed)")
        for slug, job_id in links:
            if title_ok(slug_to_text(slug)):
                candidates.setdefault(job_id, slug)
        sleep(config.delay_seconds)

    jobs: list[Job] = []
    detail_budget = config.max_detail_pages
    for job_id, slug in candidates.items():
        url = JOB_URL.format(slug=slug, job_id=job_id)
        if already_seen(url):
            continue
        if detail_budget <= 0:
            break
        detail_budget -= 1
        try:
            page = fetch(url)
        except Exception as exc:
            report.error(f"job page: {type(exc).__name__}: {str(exc)[:120]}")
            continue
        job = parse_job_page(page, url)
        if job is None:
            report.error("job page layout not recognised")
            continue
        jobs.append(job)
        sleep(config.delay_seconds)

    report.fetched = len(jobs)
    log.info("Rozee.pk: %d candidate links, %d parsed", len(candidates), len(jobs))
    return jobs, report
