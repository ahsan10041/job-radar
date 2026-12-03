from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from jobradar.config import DigestConfig
from jobradar.filters import FilterStats
from jobradar.models import Job, clean_url
from jobradar.scoring import ScoringReport
from jobradar.sources import SourceReport

TEMPLATES = Path(__file__).parent / "templates"
REGION_TITLES = {"italy": "Italy and EU remote", "pakistan": "Pakistan"}
STRONG_SCORE = 80
GOOD_SCORE = 65

_env = Environment(
    loader=FileSystemLoader(TEMPLATES),
    autoescape=select_autoescape(["html", "j2"]),
    trim_blocks=True,
    lstrip_blocks=True,
)


@dataclass
class Digest:
    subject: str
    html: str
    text: str
    shown: int


def cv_label(job: Job, config: DigestConfig) -> str:
    key = "italy_it" if job.region == "italy" and job.language == "it" else job.region
    labels = config.cv_labels.get(key) or config.cv_labels.get(job.region) or {}
    return labels.get(job.track or "swe") or ("AI/ML CV" if job.track == "ml" else "Software CV")


def score_color(score: int) -> str:
    if score >= STRONG_SCORE:
        return "#15803d"
    if score >= GOOD_SCORE:
        return "#1d4ed8"
    return "#b45309"


def score_band(score: int) -> str:
    if score >= STRONG_SCORE:
        return "strong"
    if score >= GOOD_SCORE:
        return "good"
    return "possible"


def _job_view(job: Job, number: int, config: DigestConfig) -> dict:
    url = clean_url(job.url)
    apply_url = clean_url(job.apply_url) if job.apply_url else None
    score = job.score or 0
    return {
        "number": number,
        "title": job.title,
        "company": job.company,
        "location": job.location,
        "url": url,
        "apply_url": apply_url if apply_url and apply_url != url else None,
        "score": score,
        "color": score_color(score),
        "band": score_band(score),
        "reason": job.reason,
        "cv": cv_label(job, config),
        "source": job.source,
        "posted": f"{job.date_posted:%d %b}" if job.date_posted else None,
        "flags": job.flags,
    }


def select_matches(jobs: list[Job], min_score: int, per_region: int) -> dict[str, list[Job]]:
    chosen: dict[str, list[Job]] = {}
    for region in REGION_TITLES:
        eligible = [
            j for j in jobs
            if j.region == region and (j.score or 0) >= min_score and not j.italian_required
        ]
        eligible.sort(key=lambda j: (-(j.score or 0), -(j.date_posted or date.min).toordinal()))
        if eligible:
            chosen[region] = eligible[:per_region]
    return chosen


def build_digest(
    jobs: list[Job],
    config: DigestConfig,
    min_score: int,
    sources: list[SourceReport],
    filter_stats: FilterStats,
    scoring: ScoringReport,
    considered: int,
    run_date: date,
) -> Digest:
    chosen = select_matches(jobs, min_score, config.max_per_region)
    shown = sum(len(v) for v in chosen.values())
    strong = sum(1 for v in chosen.values() for j in v if (j.score or 0) >= STRONG_SCORE)
    below = sum(1 for j in jobs if (j.score or 0) < min_score or j.italian_required)

    if shown:
        subject = f"{config.subject_prefix}: {shown} new match{'' if shown == 1 else 'es'}"
        if strong:
            subject += f" ({strong} strong)"
    else:
        subject = f"{config.subject_prefix}: no new matches"
    subject += f", {run_date:%d %b}"

    sections = []
    number = 0
    for region, region_jobs in chosen.items():
        views = []
        for job in region_jobs:
            number += 1
            views.append(_job_view(job, number, config))
        sections.append({"title": REGION_TITLES[region], "jobs": views})

    tiles = [
        {"value": shown, "label": "new matches", "color": "#111827"},
        {"value": strong, "label": f"strong ({STRONG_SCORE}+)", "color": "#15803d"},
        {"value": considered, "label": "postings screened", "color": "#111827"},
    ]

    dropped_summary = ", ".join(f"{reason} {count}" for reason, count in filter_stats.dropped.most_common())
    context = dict(
        subject=subject,
        heading=config.subject_prefix,
        run_date=f"{run_date:%A %d %B %Y}",
        tiles=tiles,
        considered=considered,
        sections=sections,
        sources=sources,
        dropped_summary=dropped_summary,
        below_threshold=below,
        min_score=min_score,
        scoring_model=scoring.model,
        scoring_errors=scoring.errors,
    )
    html = _env.get_template("digest.html.j2").render(**context)

    lines = [subject, f"{run_date:%A %d %B %Y}", ""]
    for section in sections:
        lines += [section["title"].upper(), "=" * len(section["title"])]
        for item in section["jobs"]:
            company = item["company"] or "Company not listed"
            where = f", {item['location']}" if item["location"] else ""
            lines.append(f"{item['number']}. {item['title']} [{item['score']}, {item['band']}]")
            lines.append(f"   {company}{where}")
            lines.append(f"   {item['reason']}")
            meta = [f"Send: {item['cv']}", item["source"]]
            if item["posted"]:
                meta.append(f"Posted {item['posted']}")
            lines.append("   " + " | ".join(meta + list(item["flags"])))
            lines.append(f"   Link:  {item['url']}")
            if item["apply_url"]:
                lines.append(f"   Apply: {item['apply_url']}")
            lines.append("")
    if not sections:
        lines += ["No new postings cleared the bar today.", ""]
    problems = [f"{r.name}: {e}" for r in sources for e in r.errors] + scoring.errors
    if problems:
        lines += ["Source issues:"] + [f"- {p}" for p in problems]
    return Digest(subject=subject, html=html, text="\n".join(lines) + "\n", shown=shown)
