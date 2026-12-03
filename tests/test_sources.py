from __future__ import annotations

import re
from datetime import date

import pandas as pd

from jobradar.config import ScrapingConfig, SearchBlock
from jobradar.filters import title_matches
from jobradar.sources import SourceReport, friendly, jobspy_source, mustakbil


def _frame(rows, errors=None):
    frame = pd.DataFrame(rows)
    frame.attrs = {"errors": errors or {}, "warnings": {}}
    return frame


def _row(site, title, url, **extra):
    row = {
        "site": site, "title": title, "company": "Acme", "location": "Rome, Italy", "job_url": url,
        "job_url_direct": None, "description": "Python", "date_posted": date(2026, 12, 2), "is_remote": None,
    }
    row.update(extra)
    return row


def test_jobspy_block_converts_rows_and_reports_errors():
    block = SearchBlock(
        name="Italy", region="italy", sites=["linkedin", "indeed"],
        queries=["machine learning engineer", "python developer"], location="Italy", country_indeed="italy",
    )
    calls, sleeps = [], []

    def fake_scrape(**kwargs):
        calls.append(kwargs)
        if kwargs["search_term"] == "python developer":
            raise RuntimeError("connection reset")
        return _frame(
            [
                _row("linkedin", "ML Engineer", "https://linkedin.com/jobs/view/9", job_url_direct=float("nan")),
                _row("indeed", None, "https://it.indeed.com/viewjob?jk=1"),
            ],
            errors={"indeed": "response status code 403 (blocked: use a proxy)"},
        )

    jobs, reports = jobspy_source.fetch_search_block(block, ScrapingConfig(), scrape=fake_scrape, sleep=sleeps.append)

    assert [c["search_term"] for c in calls] == ["machine learning engineer", "python developer"]
    assert calls[0]["site_name"] == ["linkedin", "indeed"]
    assert calls[0]["country_indeed"] == "italy" and calls[0]["fetch_description"] is True
    assert sleeps == [ScrapingConfig().query_delay_seconds]
    assert len(jobs) == 1
    job = jobs[0]
    assert (job.source, job.title, job.region, job.apply_url) == ("LinkedIn", "ML Engineer", "italy", None)
    assert job.date_posted == date(2026, 12, 2) and job.is_remote is False
    by_name = {r.name: r for r in reports}
    assert by_name["LinkedIn (Italy)"].fetched == 1
    assert by_name["LinkedIn (Italy)"].errors == ["RuntimeError: connection reset"]
    assert by_name["Indeed (Italy)"].errors == ["Blocked by the site", "RuntimeError: connection reset"]


def test_linkedin_rate_limit_waits_and_retries_once():
    block = SearchBlock(name="Pakistan", region="pakistan", sites=["linkedin", "indeed"],
                        queries=["python developer"], location="Pakistan", country_indeed="pakistan")
    calls, sleeps = [], []

    def fake_scrape(**kwargs):
        calls.append(kwargs["site_name"])
        if len(calls) == 1:
            return _frame([_row("indeed", "Python Developer", "https://pk.indeed.com/viewjob?jk=5")],
                          errors={"linkedin": "response status code 429 (blocked: use a proxy)"})
        return _frame([_row("linkedin", "Python Developer", "https://www.linkedin.com/jobs/view/5")])

    config = ScrapingConfig(rate_limit_backoff_seconds=60)
    jobs, reports = jobspy_source.fetch_search_block(block, config, scrape=fake_scrape, sleep=sleeps.append)

    assert calls == [["linkedin", "indeed"], ["linkedin"]]
    assert sleeps == [60]
    assert sorted(j.source for j in jobs) == ["Indeed", "LinkedIn"]
    assert all(r.ok for r in reports)


def test_linkedin_rate_limit_reported_when_retry_fails():
    block = SearchBlock(name="EU remote", region="italy", sites=["linkedin"], queries=["computer vision"])

    def fake_scrape(**kwargs):
        return _frame([], errors={"linkedin": "response status code 429 (blocked: use a proxy)"})

    jobs, reports = jobspy_source.fetch_search_block(block, ScrapingConfig(), scrape=fake_scrape, sleep=lambda s: None)
    assert jobs == [] and reports[0].errors == ["Rate limited by the site"]


def test_source_report_groups_errors_in_plain_words():
    report = SourceReport("LinkedIn (Italy)")
    for keyword in ("machine+learning", "python+developer", "computer+vision"):
        report.error(
            "HTTPSConnectionPool(host='www.linkedin.com', port=443): Max retries exceeded with url: "
            f"/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={keyword}&location=Italy (Caused by 429)"
        )
    report.error("feed is not valid XML")
    assert report.errors == ["Rate limited by the site (3 searches)", "feed is not valid XML"]
    assert not report.ok and SourceReport("x").ok
    assert friendly("HTTP 503 Service Unavailable") == "Site error"


def test_mustakbil_feed_parsing(settings, fixture_text):
    payload = fixture_text("mustakbil_feed.xml").encode()
    jobs = mustakbil.parse_feed(
        payload,
        re.compile(settings.mustakbil.category_pattern, re.IGNORECASE),
        lambda t: title_matches(t, settings.filters),
    )
    assert [j.title for j in jobs] == ["AI Engineer", "Python Developer"]
    ai, py = jobs
    assert ai.company == "Artificizen" and ai.location == "Lahore, Pakistan"
    assert ai.date_posted == date(2026, 12, 1)
    assert ai.url == "https://www.mustakbil.com/jobs/job/1438900"
    assert py.is_remote is True and not ai.is_remote


def test_mustakbil_handles_bad_feed(settings):
    jobs, report = mustakbil.fetch_mustakbil(settings.mustakbil, lambda t: True, fetch=lambda u: b"<rss><broken")
    assert jobs == [] and "not valid XML" in report.errors[0]
