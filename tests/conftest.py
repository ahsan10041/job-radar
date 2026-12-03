from __future__ import annotations

import shutil
from datetime import date
from pathlib import Path

import pytest

from jobradar.config import load_settings
from jobradar.models import Job

ROOT = Path(__file__).resolve().parent.parent
FIXTURES = Path(__file__).resolve().parent / "fixtures"
TODAY = date(2026, 12, 3)


@pytest.fixture
def settings(tmp_path):
    config_dir = tmp_path / "config"
    config_dir.mkdir()
    shutil.copy(ROOT / "config" / "settings.yaml", config_dir / "settings.yaml")
    return load_settings(config_dir / "settings.yaml")


@pytest.fixture
def fixture_text():
    def read(name: str) -> str:
        return (FIXTURES / name).read_text(encoding="utf-8")

    return read


def make_job(**overrides) -> Job:
    base = dict(
        source="LinkedIn",
        region="italy",
        title="Machine Learning Engineer",
        company="Acme AI",
        location="Rome, Lazio, Italy",
        url="https://www.linkedin.com/jobs/view/1",
        description="We build computer vision models in Python and PyTorch. 1+ years of experience.",
        date_posted=TODAY,
    )
    base.update(overrides)
    return Job(**base)
