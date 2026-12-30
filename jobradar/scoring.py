from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any, Callable

from jobradar.config import ScoringConfig
from jobradar.models import Job

log = logging.getLogger(__name__)

RESPONSE_SCHEMA = {
    "type": "array",
    "items": {
        "type": "object",
        "properties": {
            "id": {"type": "integer"},
            "score": {"type": "integer"},
            "track": {"type": "string", "enum": ["ml", "swe"]},
            "seniority": {"type": "string", "enum": ["intern", "entry", "junior", "mid", "senior", "unknown"]},
            "italian_required": {"type": "boolean"},
            "reason": {"type": "string"},
        },
        "required": ["id", "score", "track", "seniority", "italian_required", "reason"],
    },
}

RUBRIC = """You screen job postings for one candidate and score how well each fits them.

Candidate profile:
{profile}

Scoring rubric (0 to 100):
- 85-100: strong fit. Entry, junior or graduate level (or up to about 2 years required), core stack matches
  (Python with ML/computer vision/deep learning, or Python/Node.js/Java backend), no Italian requirement.
- 70-84: good fit with small gaps (adjacent stack, slightly more experience asked, unclear seniority).
- 50-69: partial fit (adjacent role such as data analyst or QA automation, notable skill gaps, mid level).
- 0-49: poor fit (senior roles, 4+ years required, unrelated stack, non-engineering work).
- If the job requires fluent or professional Italian, cap the score at 30 and set italian_required true.
  A posting merely written in Italian is not proof that Italian is required; judge from the content.
- Do not penalise start dates, availability or the need to relocate.

For each posting return: id, score, track ("ml" for AI/ML/computer vision/data science roles, "swe" for
software/backend/web roles), seniority, italian_required, and reason: one plain sentence of at most
20 words explaining the score, naming the main match or the main blocker. Write normally, no dashes as
separators, no hype."""

GenerateFn = Callable[[str, str, str], str]


class ScoringUnavailable(RuntimeError):
    pass


@dataclass
class ScoringReport:
    model: str | None = None
    scored: int = 0
    fallback: int = 0
    errors: list[str] = field(default_factory=list)


def make_gemini_generate(api_key: str) -> GenerateFn:
    from google import genai
    from google.genai import errors, types

    client = genai.Client(
        api_key=api_key,
        http_options=types.HttpOptions(timeout=90_000, retry_options=types.HttpRetryOptions(attempts=1)),
    )

    def generate(model: str, system: str, prompt: str) -> str:
        try:
            response = client.models.generate_content(
                model=model,
                contents=prompt,
                config=types.GenerateContentConfig(
                    system_instruction=system,
                    temperature=0.2,
                    response_mime_type="application/json",
                    response_json_schema=RESPONSE_SCHEMA,
                ),
            )
        except errors.APIError as exc:
            raise ScoringUnavailable(f"{model}: {exc.code} {exc.status or ''}".strip()) from exc
        return response.text or ""

    return generate


def _job_payload(index: int, job: Job, max_chars: int) -> dict[str, Any]:
    description = re.sub(r"\s+", " ", job.description or "").strip()
    return {
        "id": index,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "region": job.region,
        "remote": job.is_remote,
        "source": job.source,
        "posted": job.date_posted.isoformat() if job.date_posted else None,
        "description": description[:max_chars],
    }


_ML_WORDS = re.compile(
    r"machine learning|\bml\b|\bai\b|artificial intelligence|deep learning|computer vision|"
    r"data scien|\bnlp\b|\bllm|pytorch|tensorflow",
    re.IGNORECASE,
)
_JUNIOR_WORDS = re.compile(r"\b(junior|graduate|entry|intern|trainee|fresh|neolaureat)", re.IGNORECASE)
_CORE_SKILLS = re.compile(r"python|pytorch|opencv|tensorflow|flask|fastapi|django|node\.?js|java\b|sql", re.IGNORECASE)


def heuristic_score(job: Job) -> None:
    text = f"{job.title} {job.description}"
    score = 50
    if _ML_WORDS.search(job.title):
        score += 15
    if _JUNIOR_WORDS.search(job.title):
        score += 10
    score += min(15, 5 * len(set(m.lower() for m in _CORE_SKILLS.findall(text))))
    if job.experience_years is not None and job.experience_years >= 3:
        score -= 15
    job.score = max(0, min(100, score))
    job.track = "ml" if _ML_WORDS.search(text) else "swe"
    job.seniority = "unknown"
    job.reason = "Ranked by keywords because AI scoring was unavailable."


class Scorer:
    def __init__(
        self,
        config: ScoringConfig,
        profile: str,
        generate: GenerateFn | None,
        sleep: Callable[[float], None] = time.sleep,
        pause_seconds: float = 6.5,
    ):
        self.config = config
        self.system = RUBRIC.format(profile=profile)
        self.generate = generate
        self.sleep = sleep
        self.pause_seconds = pause_seconds
        self.unavailable: set[str] = set()

    def _call(self, prompt: str, report: ScoringReport) -> list[dict]:
        last_error: Exception | None = None
        preferred = [report.model] if report.model else []
        models = [m for m in preferred + list(self.config.models) if m not in self.unavailable]
        for model in dict.fromkeys(models):
            for attempt in range(3):
                try:
                    raw = self.generate(model, self.system, prompt)
                    data = json.loads(raw)
                    if not isinstance(data, list):
                        raise ValueError("expected a JSON array")
                    report.model = model
                    return data
                except ScoringUnavailable as exc:
                    last_error = exc
                    if (" 429" in f" {exc}" or "RESOURCE_EXHAUSTED" in str(exc)) and attempt < 2:
                        self.sleep(20 * (attempt + 1))
                        continue
                    log.warning("Model %s unavailable for this run: %s", model, exc)
                    self.unavailable.add(model)
                    break
                except (ValueError, json.JSONDecodeError) as exc:
                    last_error = exc
                    continue
        raise ScoringUnavailable(str(last_error) if last_error else "no model available")

    def score(self, jobs: list[Job]) -> ScoringReport:
        report = ScoringReport()
        if not jobs:
            return report
        if self.generate is None:
            report.errors.append("GEMINI_API_KEY not set; using keyword ranking")
            for job in jobs:
                heuristic_score(job)
            report.fallback = len(jobs)
            return report

        size = max(1, self.config.batch_size)
        for start in range(0, len(jobs), size):
            batch = jobs[start: start + size]
            payload = [_job_payload(i, job, self.config.max_description_chars) for i, job in enumerate(batch)]
            prompt = "Score these job postings. Return one result per id.\n" + json.dumps(payload, ensure_ascii=False)
            if start:
                self.sleep(self.pause_seconds)
            try:
                results = self._call(prompt, report)
            except ScoringUnavailable as exc:
                message = f"AI scoring failed for {len(batch)} jobs: {exc}"
                log.warning(message)
                if message not in report.errors:
                    report.errors.append(message)
                for job in batch:
                    heuristic_score(job)
                report.fallback += len(batch)
                continue

            by_id = {r.get("id"): r for r in results if isinstance(r, dict)}
            for index, job in enumerate(batch):
                result = by_id.get(index)
                if not result:
                    heuristic_score(job)
                    report.fallback += 1
                    continue
                job.score = max(0, min(100, int(result.get("score", 0))))
                job.track = result.get("track") if result.get("track") in ("ml", "swe") else "swe"
                job.seniority = result.get("seniority") or "unknown"
                job.italian_required = bool(result.get("italian_required"))
                job.reason = str(result.get("reason") or "").strip()
                report.scored += 1
        return report
