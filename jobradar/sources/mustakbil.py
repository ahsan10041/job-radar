from __future__ import annotations

import html
import logging
import re
import xml.etree.ElementTree as ET
from email.utils import parsedate_to_datetime
from typing import Callable

import requests

from jobradar.config import MustakbilConfig
from jobradar.models import Job
from jobradar.sources import SourceReport

log = logging.getLogger(__name__)

TITLE_SUFFIX_RE = re.compile(r"\s+Jobs? in [^,]+,\s*[A-Za-z ]+$")
REMOTE_RE = re.compile(r"\b(remote|work from home|online|wfh)\b", re.IGNORECASE)
USER_AGENT = "Mozilla/5.0 (compatible; job-radar/1.0)"

Fetch = Callable[[str], bytes]


def _http_get(url: str) -> bytes:
    response = requests.get(url, headers={"User-Agent": USER_AGENT}, timeout=60)
    response.raise_for_status()
    return response.content


def _text(item: ET.Element, tag: str) -> str:
    node = item.find(tag)
    if node is None or node.text is None:
        return ""
    return html.unescape(node.text).strip()


def parse_feed(payload: bytes, category_pattern: re.Pattern, title_ok: Callable[[str], bool]) -> list[Job]:
    root = ET.fromstring(payload)
    jobs: list[Job] = []
    for item in root.iter("item"):
        category = _text(item, "category")
        raw_title = _text(item, "title")
        title = TITLE_SUFFIX_RE.sub("", raw_title).strip() or raw_title
        if not category_pattern.search(category) or not title_ok(title):
            continue
        country = _text(item, "country")
        if country and country.lower() != "pakistan":
            continue
        city = _text(item, "city")
        description = _text(item, "description")
        posted = None
        pub = _text(item, "pubdate") or _text(item, "pubDate")
        if pub:
            try:
                posted = parsedate_to_datetime(pub).date()
            except (TypeError, ValueError):
                posted = None
        location = ", ".join(part for part in (city, country or "Pakistan") if part)
        jobs.append(
            Job(
                source="Mustakbil",
                region="pakistan",
                title=title,
                company=_text(item, "company"),
                location=location,
                url=_text(item, "link"),
                description=f"Category: {category}\n{description}",
                date_posted=posted,
                is_remote=bool(REMOTE_RE.search(f"{city} {title}")),
            )
        )
    return jobs


def fetch_mustakbil(
    config: MustakbilConfig,
    title_ok: Callable[[str], bool],
    fetch: Fetch = _http_get,
) -> tuple[list[Job], SourceReport]:
    report = SourceReport("Mustakbil")
    if not config.enabled:
        return [], report
    try:
        payload = fetch(config.feed_url)
        jobs = parse_feed(payload, re.compile(config.category_pattern, re.IGNORECASE), title_ok)
    except ET.ParseError as exc:
        report.error(f"feed is not valid XML: {exc}")
        return [], report
    except Exception as exc:
        report.error(f"{type(exc).__name__}: {str(exc)[:160]}")
        return [], report
    report.fetched = len(jobs)
    log.info("Mustakbil: %d relevant items in feed", len(jobs))
    return jobs, report
