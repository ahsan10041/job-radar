from __future__ import annotations

from dataclasses import dataclass
from datetime import date
from pathlib import Path

from jinja2 import Environment, FileSystemLoader, select_autoescape

from jobradar.config import DigestConfig
from jobradar.filters import FilterStats
from jobradar.models import Job
from jobradar.scoring import ScoringReport
from jobradar.sources import SourceReport

TEMPLATES = Path(__file__).parent / "templates"
REGION_TITLES = {"italy": "Italy and EU remote", "pakistan": "Pakistan"}
STRONG_SCORE = 80

_env = Environment(loader=FileSystemLoader(TEMPLATES), autoescape=select_autoescape(["html", "j2"]))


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
    if score >= 65:
        return "#4f46e5"
    return "#b7791f"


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
    for region, region_jobs in chosen.items():
        sections.append(
            {
                "title": REGION_TITLES[region],
                "jobs": [
                    {
                        "title": j.title,
                        "company": j.company,
                        "location": j.location,
                        "url": j.url,
                        "apply_url": j.apply_url,
                        "score": j.score,
                        "color": score_color(j.score or 0),
                        "reason": j.reason,
                        "cv": cv_label(j, config),
                        "source": j.source,
                        "posted": f"{j.date_posted:%d %b}" if j.date_posted else None,
                        "flags": j.flags,
                    }
                    for j in region_jobs
                ],
            }
        )

    dropped_summary = ", ".join(f"{reason} {count}" for reason, count in filter_stats.dropped.most_common())
    context = dict(
        subject=subject,
        heading=config.subject_prefix,
        run_date=f"{run_date:%A %d %B %Y}",
        total_shown=shown,
        top_count=strong,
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

    lines = [subject, ""]
    for section in sections:
        lines.append(section["title"].upper())
        for item in section["jobs"]:
            lines.append(f"[{item['score']}] {item['title']}, {item['company'] or 'company not listed'} ({item['location']})")
            lines.append(f"    {item['reason']}")
            lines.append(f"    Send: {item['cv']} | {item['source']} | {item['url']}")
        lines.append("")
    if not sections:
        lines.append("No new postings cleared the bar today.")
    problems = [f"{r.name}: {e}" for r in sources for e in r.errors] + scoring.errors
    if problems:
        lines += ["", "Issues:"] + [f"- {p}" for p in problems]
    return Digest(subject=subject, html=html, text="\n".join(lines) + "\n", shown=shown)
