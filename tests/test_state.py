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
    assert reloaded.has(make_job(title="Renamed listing", url="https://www.linkedin.com/jobs/view/1?trk=abc"))
    same_role_other_board = make_job(source="Indeed", url="https://it.indeed.com/viewjob?jk=7")
    assert reloaded.has(same_role_other_board)


def test_dedupe_prefers_richer_board_and_notes_duplicates():
    linkedin = make_job(source="LinkedIn", company="Acme AI S.r.l.", description="long " * 50)
    indeed = make_job(source="Indeed", company="Acme AI", url="https://it.indeed.com/viewjob?jk=1")
    other = make_job(title="Backend Developer", url="https://www.linkedin.com/jobs/view/2")
    url_twin = make_job(title="ML Engineer (m/f)", url="https://www.linkedin.com/jobs/view/1?ref=x")

    result = dedupe([indeed, other, linkedin, url_twin])
    titles = sorted(j.title for j in result)
    assert titles == ["Backend Developer", "Machine Learning Engineer"]
    kept = next(j for j in result if j.title == "Machine Learning Engineer")
    assert kept.source == "LinkedIn"
    assert "Also on Indeed" in kept.flags


def test_indeed_jobs_keep_their_id_in_the_url_key(tmp_path):
    first = make_job(source="Indeed", title="Python Developer", url="https://it.indeed.com/viewjob?jk=aaa")
    second = make_job(source="Indeed", title="Backend Developer", url="https://it.indeed.com/viewjob?jk=bbb")
    assert first.url_key != second.url_key
    assert len(dedupe([first, second])) == 2

    store = SeenStore(tmp_path / "seen.json", today=TODAY)
    store.add(first)
    assert not store.has(second)


def test_legacy_url_keys_are_dropped(tmp_path):
    path = tmp_path / "seen.json"
    path.write_text(json.dumps({"https://it.indeed.com/viewjob": TODAY.isoformat(), "acme|dev|italy": TODAY.isoformat()}))
    store = SeenStore(path, today=TODAY)
    assert len(store) == 1
