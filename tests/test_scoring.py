from __future__ import annotations

import json

from jobradar.config import ScoringConfig
from jobradar.scoring import Scorer, ScoringUnavailable, heuristic_score
from tests.conftest import make_job


def _scorer(generate, **config):
    return Scorer(ScoringConfig(**config), "profile text", generate, sleep=lambda s: None)


def test_scores_are_applied_per_batch():
    prompts = []

    def generate(model, system, prompt):
        prompts.append((model, prompt))
        payload = json.loads(prompt.split("\n", 1)[1])
        return json.dumps(
            [
                {"id": item["id"], "score": 90 - item["id"], "track": "ml", "seniority": "junior",
                 "italian_required": item["id"] == 1, "reason": f"reason {item['id']}"}
                for item in payload
            ]
        )

    jobs = [make_job(url=f"u{i}") for i in range(5)]
    report = _scorer(generate, batch_size=2, models=["m1"]).score(jobs)

    assert len(prompts) == 3
    assert report.scored == 5 and report.fallback == 0 and report.model == "m1"
    assert [j.score for j in jobs] == [90, 89, 90, 89, 90]
    assert jobs[1].italian_required is True and jobs[0].italian_required is False
    assert jobs[0].track == "ml" and jobs[0].reason == "reason 0"
    assert "You screen job postings" in Scorer(ScoringConfig(), "P", None).system


def test_falls_back_to_next_model_then_heuristic():
    calls = []

    def generate(model, system, prompt):
        calls.append(model)
        if model == "missing-model":
            raise ScoringUnavailable("missing-model: 404 NOT_FOUND")
        return "not json"

    jobs = [make_job()]
    report = _scorer(generate, models=["missing-model", "broken-model"]).score(jobs)

    assert calls == ["missing-model", "broken-model", "broken-model", "broken-model"]
    assert report.fallback == 1 and report.scored == 0
    assert jobs[0].score is not None and "keywords" in jobs[0].reason
    assert report.errors and "AI scoring failed" in report.errors[0]


def test_rate_limit_is_retried():
    attempts = {"n": 0}

    def generate(model, system, prompt):
        attempts["n"] += 1
        if attempts["n"] == 1:
            raise ScoringUnavailable("m: 429 RESOURCE_EXHAUSTED")
        return json.dumps([{"id": 0, "score": 77, "track": "swe", "seniority": "entry",
                            "italian_required": False, "reason": "ok"}])

    jobs = [make_job()]
    report = _scorer(generate, models=["m"]).score(jobs)
    assert attempts["n"] == 2 and jobs[0].score == 77 and report.scored == 1


def test_no_api_key_uses_keyword_ranking():
    jobs = [make_job(title="Junior Machine Learning Engineer"), make_job(title="Backend Developer", url="b",
                                                                         description="Java and SQL")]
    report = _scorer(None).score(jobs)
    assert report.fallback == 2 and report.errors
    assert jobs[0].score > jobs[1].score
    assert jobs[0].track == "ml" and jobs[1].track == "swe"


def test_heuristic_penalises_experience():
    junior = make_job(title="Junior Python Developer")
    heavy = make_job(title="Python Developer", experience_years=3)
    heuristic_score(junior)
    heuristic_score(heavy)
    assert junior.score > heavy.score
