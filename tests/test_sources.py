from __future__ import annotations

import re
from datetime import date

import pandas as pd

from jobradar.config import RozeeConfig, ScrapingConfig, SearchBlock
from jobradar.filters import title_matches
from jobradar.sources import jobspy_source, mustakbil, rozee


def _frame(rows, errors=None):
    frame = pd.DataFrame(rows)
    frame.attrs = {"errors": errors or {}, "warnings": {}}
    return frame


def test_jobspy_block_converts_rows_and_reports_errors():
    block = SearchBlock(
        name="Italy", region="italy", sites=["linkedin", "indeed", "google"],
        queries=["machine learning engineer"], location="Italy", country_indeed="italy",
    )
    calls = []

    def fake_scrape(**kwargs):
        calls.append(kwargs)
        if kwargs["site_name"] == ["google"]:
            raise RuntimeError("blocked by google")
        return _frame(
            [
                {
                    "site": "linkedin", "title": "ML Engineer", "company": "Acme", "location": "Rome, Italy",
                    "job_url": "https://linkedin.com/jobs/view/9", "job_url_direct": float("nan"),
                    "description": "Python and PyTorch", "date_posted": date(2026, 12, 2), "is_remote": None,
                },
                {
                    "site": "indeed", "title": None, "company": "X", "location": "",
                    "job_url": "https://it.indeed.com/viewjob?jk=1", "job_url_direct": None,
                    "description": None, "date_posted": None, "is_remote": False,
                },
            ],
            errors={"indeed": "HTTP 403"},
        )

    jobs, reports = jobspy_source.fetch_search_block(block, ScrapingConfig(), scrape=fake_scrape, sleep=lambda s: None)

    assert len(calls) == 2
    assert calls[0]["site_name"] == ["linkedin", "indeed"]
    assert calls[0]["country_indeed"] == "italy" and calls[0]["fetch_description"] is True
    assert calls[1]["google_search_term"] == "machine learning engineer jobs in Italy since yesterday"
    assert len(jobs) == 1
    job = jobs[0]
    assert (job.source, job.title, job.region, job.apply_url) == ("LinkedIn", "ML Engineer", "italy", None)
    assert job.date_posted == date(2026, 12, 2) and job.is_remote is False
    by_name = {r.name: r for r in reports}
    assert by_name["LinkedIn (Italy)"].fetched == 1
    assert by_name["Indeed (Italy)"].errors == ["HTTP 403"]
    assert "blocked by google" in by_name["Google Jobs (Italy)"].errors[0]


def test_rozee_link_extraction(fixture_text):
    links = rozee.extract_listing_links(fixture_text("rozee_search.html"))
    assert ("backend-python-django-developer-lahore", "2003158") in links
    assert ("machine-learning-engineer-islamabad", "2004001") in links
    assert len([l for l in links if l[1] == "2003158"]) == 1
    assert len(links) == 4


def test_rozee_job_page_parsing(fixture_text):
    url = "https://www.rozee.pk/backend-python-django-developer-lahore-jobs-2003158"
    job = rozee.parse_job_page(fixture_text("rozee_job.html"), url)
    assert job is not None
    assert job.title == "Backend Python Django Developer"
    assert job.company == "SiliconNexus"
    assert job.location == "Lahore, Pakistan"
    assert job.date_posted == date(2026, 12, 1)
    assert job.region == "pakistan" and job.source == "Rozee.pk"
    assert "Django REST Framework" in job.description
    assert "fast-growing technology company" in job.description


def test_rozee_parse_rejects_unknown_layout():
    assert rozee.parse_job_page("<html><title>Something else</title></html>", "u") is None


def test_fetch_rozee_filters_titles_and_skips_seen(settings, fixture_text):
    pages = {
        "search": fixture_text("rozee_search.html"),
        "job": fixture_text("rozee_job.html"),
    }
    fetched = []

    def fake_get(url):
        fetched.append(url)
        return pages["search"] if "/jsearch/" in url else pages["job"]

    config = RozeeConfig(enabled=True, queries=["python developer"], max_detail_pages=10, delay_seconds=0)
    seen = {"https://www.rozee.pk/machine-learning-engineer-islamabad-jobs-2004001"}
    jobs, report = rozee.fetch_rozee(
        config,
        lambda t: title_matches(t, settings.filters),
        lambda u: u in seen,
        fetch=fake_get,
        sleep=lambda s: None,
    )
    detail_urls = [u for u in fetched if "/jsearch/" not in u]
    assert detail_urls == ["https://www.rozee.pk/backend-python-django-developer-lahore-jobs-2003158"]
    assert len(jobs) == 1 and report.fetched == 1 and not report.errors


def test_fetch_rozee_reports_empty_search(settings):
    config = RozeeConfig(enabled=True, queries=["python"], delay_seconds=0)
    jobs, report = rozee.fetch_rozee(
        config, lambda t: True, lambda u: False, fetch=lambda u: "<html></html>", sleep=lambda s: None
    )
    assert jobs == [] and "no listings found" in report.errors[0]


def test_source_report_collapses_repeated_errors():
    from jobradar.sources import SourceReport

    report = SourceReport("LinkedIn (Italy)")
    for keyword in ("machine+learning", "python+developer", "computer+vision"):
        report.error(
            "HTTPSConnectionPool(host='www.linkedin.com', port=443): Max retries exceeded with url: "
            f"/jobs-guest/jobs/api/seeMoreJobPostings/search?keywords={keyword}&location=Italy (Caused by 429)"
        )
    report.error("Glassdoor blocked")
    assert len(report.errors) == 2
    assert report.errors[0].endswith("(x3)") and "seeMoreJobPostings" not in report.errors[0]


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
