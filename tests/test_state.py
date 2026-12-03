from __future__ import annotations

import json
from datetime import timedelta

from jobradar.state import SeenStore, dedupe
from tests.conftest import TODAY, make_job


def test_seen_store_roundtrip_and_prune(tmp_path):
    path = tmp_path / "state" / "seen.json"
    old_day = (TODAY - timedelta(days=90)).isoformat()
    path.parent.mkdir()
    path.write_text(json.dumps({"stale|key|italy": old_day}))

    store = SeenStore(path, ttl_days=60, today=TODAY)
    assert len(store) == 0

    job = make_job()
    assert not store.has(job)
    store.add(job)
    store.save()

    reloaded = SeenStore(path, ttl_days=60, today=TODAY)
    assert reloaded.has(job)
    assert reloaded.has_url("https://www.linkedin.com/jobs/view/1?trk=abc")
    same_role_other_board = make_job(source="Indeed", url="https://it.indeed.com/viewjob?jk=7")
    assert reloaded.has(same_role_other_board)


def test_dedupe_prefers_richer_board_and_notes_duplicates():
    linkedin = make_job(source="LinkedIn", company="Acme AI S.r.l.", description="long " * 50)
    google = make_job(source="Google Jobs", company="Acme AI", url="https://google.com/jobs/1")
    other = make_job(title="Backend Developer", url="https://www.linkedin.com/jobs/view/2")
    url_twin = make_job(title="ML Engineer (m/f)", url="https://www.linkedin.com/jobs/view/1?ref=x")

    result = dedupe([google, other, linkedin, url_twin])
    titles = sorted(j.title for j in result)
    assert titles == ["Backend Developer", "Machine Learning Engineer"]
    kept = next(j for j in result if j.title == "Machine Learning Engineer")
    assert kept.source == "LinkedIn"
    assert "Also on Google Jobs" in kept.flags
