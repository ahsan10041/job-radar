from __future__ import annotations

import json
from datetime import date

import pandas as pd

from jobradar import __main__ as cli
from jobradar.pipeline import Hooks, run, write_outputs
from tests.conftest import TODAY


def _fake_scrape(**kwargs):
    sites = kwargs["site_name"]
    rows = []
    if "linkedin" in sites and kwargs.get("location") == "Italy" and kwargs["search_term"] == "machine learning engineer":
        rows = [
            {"site": "linkedin", "title": "Junior Machine Learning Engineer", "company": "Vision Srl",
             "location": "Rome, Lazio, Italy", "job_url": "https://www.linkedin.com/jobs/view/100",
             "job_url_direct": None, "description": "PyTorch and OpenCV, 1 year of experience.",
             "date_posted": date(2026, 12, 2), "is_remote": False},
            {"site": "indeed", "title": "Junior Machine Learning Engineer", "company": "Vision S.r.l.",
             "location": "Roma", "job_url": "https://it.indeed.com/viewjob?jk=100", "job_url_direct": None,
             "description": "short", "date_posted": date(2026, 12, 2), "is_remote": False},
            {"site": "indeed", "title": "Junior Python Developer", "company": "Code Srl",
             "location": "Milano", "job_url": "https://it.indeed.com/viewjob?jk=101", "job_url_direct": None,
             "description": "Python and FastAPI.", "date_posted": date(2026, 12, 2), "is_remote": False},
            {"site": "linkedin", "title": "Senior Data Engineer", "company": "BigCo", "location": "Milan",
             "job_url": "https://www.linkedin.com/jobs/view/101", "job_url_direct": None,
             "description": "", "date_posted": date(2026, 12, 2), "is_remote": False},
        ]
    if "linkedin" in sites and kwargs.get("location") == "Pakistan" and kwargs["search_term"] == "python developer":
        rows = [
            {"site": "linkedin", "title": "Python Developer", "company": "Devsinc", "location": "Lahore, Pakistan",
             "job_url": "https://www.linkedin.com/jobs/view/200", "job_url_direct": None,
             "description": "Django and FastAPI services.", "date_posted": date(2026, 12, 2), "is_remote": True},
        ]
    frame = pd.DataFrame(rows)
    frame.attrs = {"errors": {}, "warnings": {}}
    return frame


def _fake_generate(model, system, prompt):
    payload = json.loads(prompt.split("\n", 1)[1])
    out = []
    for item in payload:
        score = 91 if "Machine Learning" in item["title"] else 72
        out.append({"id": item["id"], "score": score, "track": "ml" if score > 90 else "swe",
                    "seniority": "junior", "italian_required": False, "reason": "Good overlap with the profile."})
    return json.dumps(out)


def _hooks(fixture_text):
    return Hooks(
        scrape=_fake_scrape,
        mustakbil_get=lambda url: fixture_text("mustakbil_feed.xml").encode(),
        generate=_fake_generate,
        sleep=lambda s: None,
    )


def test_end_to_end_run(settings, fixture_text, tmp_path):
    result = run(settings, today=TODAY, hooks=_hooks(fixture_text))

    titles = sorted(j.title for j in result.scored)
    assert titles == [
        "AI Engineer", "Junior Machine Learning Engineer", "Junior Python Developer",
        "Python Developer", "Python Developer",
    ]
    ml = next(j for j in result.scored if j.title == "Junior Machine Learning Engineer")
    assert ml.source == "LinkedIn" and "Also on Indeed" in ml.flags
    assert result.digest.shown == 5
    assert result.filter_stats.dropped["title not relevant"] >= 1

    write_outputs(result, tmp_path / "out")
    assert (tmp_path / "out" / "digest.html").read_text().startswith("<!doctype html>")
    assert len(json.loads((tmp_path / "out" / "jobs.json").read_text())) == 5

    result.commit_state()
    second = run(settings, today=TODAY, hooks=_hooks(fixture_text))
    assert second.scored == []
    assert second.digest.subject.startswith("Job Radar: no new matches")


def test_cli_dry_run_does_not_touch_state(settings, fixture_text, tmp_path, monkeypatch):
    config_path = settings.state.path.parent.parent / "config" / "settings.yaml"
    monkeypatch.setattr(cli, "run", lambda s, hooks=None: run(s, today=TODAY, hooks=_hooks(fixture_text)))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    code = cli.main(["run", "--config", str(config_path), "--out", str(tmp_path / "o"), "--dry-run"])
    assert code == 0
    assert (tmp_path / "o" / "digest.txt").exists()
    assert not settings.state.path.exists()


def test_cli_requires_mail_credentials(settings, fixture_text, tmp_path, monkeypatch):
    config_path = settings.state.path.parent.parent / "config" / "settings.yaml"
    monkeypatch.setattr(cli, "run", lambda s, hooks=None: run(s, today=TODAY, hooks=_hooks(fixture_text)))
    for var in ("GMAIL_ADDRESS", "GMAIL_APP_PASSWORD", "GEMINI_API_KEY"):
        monkeypatch.delenv(var, raising=False)
    code = cli.main(["run", "--config", str(config_path), "--out", str(tmp_path / "o")])
    assert code == 1
    assert not settings.state.path.exists()


def test_cli_sends_and_saves_state(settings, fixture_text, tmp_path, monkeypatch):
    config_path = settings.state.path.parent.parent / "config" / "settings.yaml"
    sent = {}
    monkeypatch.setattr(cli, "run", lambda s, hooks=None: run(s, today=TODAY, hooks=_hooks(fixture_text)))
    monkeypatch.setattr(cli, "send_email", lambda *a, **k: sent.update(args=a))
    monkeypatch.setenv("GMAIL_ADDRESS", "me@example.com")
    monkeypatch.setenv("GMAIL_APP_PASSWORD", "abcd efgh ijkl mnop")
    monkeypatch.delenv("DIGEST_TO", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    code = cli.main(["run", "--config", str(config_path), "--out", str(tmp_path / "o")])
    assert code == 0
    sender, password, recipient, subject = sent["args"][:4]
    assert (sender, password, recipient) == ("me@example.com", "abcdefghijklmnop", "me@example.com")
    assert subject.startswith("Job Radar:")
    assert settings.state.path.exists()
