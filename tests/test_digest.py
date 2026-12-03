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


def test_build_digest_renders_matches_and_health(settings):
    jobs = [
        _scored(score=88, title="Computer Vision Engineer"),
        _scored(score=70, region="pakistan", title="Python <Developer>", url="p1", track="swe",
                apply_url="https://careers.example.com/apply"),
        _scored(score=30, url="x", title="Data Analyst"),
    ]
    jobs[1].flags.append("Remote")
    stats = FilterStats(Counter({"title not relevant": 12}))
    rozee = SourceReport("Rozee.pk")
    rozee.error("search: HTTP 503")
    sources = [SourceReport("LinkedIn (Italy)", fetched=40), rozee]
    digest = build_digest(jobs, settings.digest, 55, sources, stats, ScoringReport(model="gemini-flash-latest"), 20, TODAY)

    assert digest.shown == 2
    assert digest.subject == "Job Radar: 2 new matches (1 strong), 03 Dec"
    html = digest.html
    assert "Computer Vision Engineer" in html and "Python &lt;Developer&gt;" in html
    assert "Data Analyst" not in html
    assert "Send: AI/ML CV (English)" in html and "Send: Software CV (Pakistan)" in html
    assert "Apply on company site" in html and "HTTP 503" in html and "title not relevant 12" in html
    assert "Italy and EU remote" in html and "Pakistan" in html
    assert "[88] Computer Vision Engineer" in digest.text and "Rozee.pk: search: HTTP 503" in digest.text


def test_empty_digest(settings):
    digest = build_digest([], settings.digest, 55, [], FilterStats(), ScoringReport(), 0, TODAY)
    assert digest.shown == 0
    assert digest.subject == "Job Radar: no new matches, 03 Dec"
    assert "No new postings cleared the bar today" in digest.html
