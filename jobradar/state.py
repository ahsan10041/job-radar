from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path

from jobradar.models import Job

SOURCE_PRIORITY = ["LinkedIn", "Indeed", "Glassdoor", "Rozee.pk", "Mustakbil", "Google Jobs"]


class SeenStore:
    """Remembers which openings were already reported so each one appears only once."""

    def __init__(self, path: Path, ttl_days: int = 60, today: date | None = None):
        self.path = Path(path)
        self.ttl_days = ttl_days
        self.today = today or date.today()
        self._entries: dict[str, str] = {}
        if self.path.exists():
            self._entries = json.loads(self.path.read_text(encoding="utf-8") or "{}")
        self._prune()

    def _prune(self) -> None:
        cutoff = (self.today - timedelta(days=self.ttl_days)).isoformat()
        self._entries = {k: v for k, v in self._entries.items() if v >= cutoff}

    def has_url(self, url: str) -> bool:
        return url.split("?")[0].rstrip("/").lower() in self._entries

    def has(self, job: Job) -> bool:
        return job.identity in self._entries or job.url_key in self._entries

    def add(self, job: Job) -> None:
        stamp = self.today.isoformat()
        self._entries.setdefault(job.identity, stamp)
        self._entries.setdefault(job.url_key, stamp)

    def save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        ordered = dict(sorted(self._entries.items()))
        self.path.write_text(json.dumps(ordered, indent=0, ensure_ascii=False) + "\n", encoding="utf-8")

    def __len__(self) -> int:
        return len(self._entries)


def _priority(job: Job) -> tuple[int, int]:
    rank = SOURCE_PRIORITY.index(job.source) if job.source in SOURCE_PRIORITY else len(SOURCE_PRIORITY)
    return (rank, -len(job.description or ""))


def dedupe(jobs: list[Job]) -> list[Job]:
    """Collapse the same opening found on several boards, keeping the richest listing."""
    best: dict[str, Job] = {}
    urls: set[str] = set()
    for job in sorted(jobs, key=_priority):
        key = job.identity
        if key in best:
            kept = best[key]
            note = f"Also on {job.source}"
            if job.source != kept.source and note not in kept.flags:
                kept.flags.append(note)
            continue
        if job.url_key in urls:
            continue
        best[key] = job
        urls.add(job.url_key)
    return list(best.values())
