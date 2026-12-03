from __future__ import annotations

from collections import Counter

from jobradar.digest import build_digest, cv_label, select_matches
from jobradar.filters import FilterStats
from jobradar.scoring import ScoringReport
from jobradar.sources import SourceReport
from tests.conftest import TODAY, make_job


def _scored(**kw):
    job = make_job(**kw)
    job.score = kw.get("score", 80)
    job.track = kw.get("track", "ml")
    job.reason = "Python and computer vision match; junior level."
    return job


def test_cv_label_mapping(settings):
    labels = settings.digest
    assert cv_label(_scored(track="ml"), labels) == "AI/ML CV (English)"
    it = _scored(track="swe")
    it.language = "it"
    assert cv_label(it, labels) == "Software CV (Italian)"
    assert cv_label(_scored(region="pakistan", track="ml"), labels) == "AI/ML CV (Pakistan)"


def test_select_matches_threshold_cap_and_italian():
    jobs = [_scored(url=f"u{i}", score=60 + i) for i in range(5)]
    blocked = _scored(url="it", score=99)
    blocked.italian_required = True
    low = _scored(url="low", score=40, region="pakistan")
    chosen = select_matches(jobs + [blocked, low], min_score=55, per_region=3)
    assert list(chosen) == ["italy"]
    assert [j.score for j in chosen["italy"]] == [64, 63, 62]


def test_build_digest_renders_matches_links_and_health(settings):
    jobs = [
        _scored(score=88, title="Computer Vision Engineer", url="https://www.linkedin.com/jobs/view/1?trk=feed"),
        _scored(score=70, region="pakistan", title="Python <Developer>", url="https://pk.indeed.com/viewjob?jk=p1",
                source="Indeed", track="swe", apply_url="https://careers.example.com/apply?id=7&utm_source=indeed"),
        _scored(score=30, url="x", title="Data Analyst"),
    ]
    jobs[1].flags.append("Remote")
    stats = FilterStats(Counter({"title not relevant": 12}))
    feed = SourceReport("Mustakbil")
    feed.error("feed: HTTP 503")
    sources = [SourceReport("LinkedIn (Italy)", fetched=40), feed]
    digest = build_digest(jobs, settings.digest, 55, sources, stats, ScoringReport(model="gemini-3.5-flash"), 20, TODAY)

    assert digest.shown == 2
    assert digest.subject == "Job Radar: 2 new matches (1 strong), 03 Dec"
    html = digest.html
    assert "Computer Vision Engineer" in html and "Python &lt;Developer&gt;" in html
    assert "Data Analyst" not in html
    assert ">https://www.linkedin.com/jobs/view/1</a>" in html and "trk=feed" not in html
    assert ">https://pk.indeed.com/viewjob?jk=p1</a>" in html
    assert ">https://careers.example.com/apply?id=7</a>" in html and "utm_source" not in html
    assert "AI/ML CV (English)" in html and "Software CV (Pakistan)" in html
    assert "Site error" in html and "title not relevant 12" in html and "gemini-3.5-flash" in html
    assert "Italy and EU remote" in html and "Pakistan" in html

    text = digest.text
    assert "1. Computer Vision Engineer [88, strong]" in text
    assert "2. Python <Developer> [70, good]" in text
    assert "Link:  https://pk.indeed.com/viewjob?jk=p1" in text
    assert "Apply: https://careers.example.com/apply?id=7" in text
    assert "Mustakbil: Site error" in text


def test_apply_link_hidden_when_same_as_job_link(settings):
    job = _scored(url="https://www.linkedin.com/jobs/view/9", apply_url="https://www.linkedin.com/jobs/view/9?trk=x")
    digest = build_digest([job], settings.digest, 55, [], FilterStats(), ScoringReport(), 1, TODAY)
    assert "Apply:" not in digest.text and ">Apply<" not in digest.html


def test_empty_digest(settings):
    digest = build_digest([], settings.digest, 55, [], FilterStats(), ScoringReport(), 0, TODAY)
    assert digest.shown == 0
    assert digest.subject == "Job Radar: no new matches, 03 Dec"
    assert "No new postings cleared the bar today" in digest.html
