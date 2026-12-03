from __future__ import annotations

from datetime import timedelta

import pytest

from jobradar.filters import apply_rules, required_years, requires_italian, title_matches
from tests.conftest import TODAY, make_job


@pytest.mark.parametrize(
    "title, expected",
    [
        ("Machine Learning Engineer", True),
        ("Junior Software Engineer", True),
        ("Computer Vision Researcher", True),
        ("AI Engineer (Copilot)", True),
        ("Graduate Programme - Software Development", True),
        ("Sviluppatore Python Junior", True),
        ("Senior Python Developer", False),
        ("Lead Machine Learning Engineer", False),
        ("Engineering Manager", False),
        ("Civil Site Engineer", False),
        ("Sales Executive", False),
        ("PHP Developer", False),
        ("Accountant", False),
    ],
)
def test_title_matches(settings, title, expected):
    assert title_matches(title, settings.filters) is expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("You have 5+ years of experience in Python.", 5),
        ("Requires 2 to 3 years of hands-on experience.", 2),
        ("3-5 years of professional experience building APIs", 3),
        ("Almeno 3 anni di esperienza come sviluppatore", 3),
        ("Fresh graduates welcome, no experience needed", None),
        ("Our company was founded 25 years ago and has 3 offices", None),
        ("", None),
    ],
)
def test_required_years(text, expected):
    assert required_years(text) == expected


@pytest.mark.parametrize(
    "text, expected",
    [
        ("Madrelingua italiana o livello C1.", True),
        ("Richiesta ottima conoscenza della lingua italiana.", True),
        ("Fluent Italian and English are required.", True),
        ("Italian is a must for client meetings.", True),
        ("Italian C1 level", True),
        ("Knowledge of Italian is a plus.", False),
        ("The team works in English.", False),
    ],
)
def test_requires_italian(settings, text, expected):
    assert requires_italian(text, settings.filters) is expected


def test_apply_rules_drops_and_flags(settings):
    jobs = [
        make_job(),
        make_job(title="Senior ML Engineer", url="u2"),
        make_job(url="u3", description="Minimum 6 years of experience with TensorFlow."),
        make_job(url="u4", description="Ottima conoscenza della lingua italiana richiesta."),
        make_job(url="u5", date_posted=TODAY - timedelta(days=30)),
        make_job(
            url="u6",
            title="Sviluppatore Python",
            is_remote=True,
            description=(
                "Siamo alla ricerca di uno sviluppatore Python da inserire nel nostro team di "
                "ingegneria. Lavorerai su servizi backend e pipeline di dati in un ambiente agile."
            ),
        ),
    ]
    kept, stats = apply_rules(jobs, settings.filters, TODAY)
    assert [j.url for j in kept] == ["https://www.linkedin.com/jobs/view/1", "u6"]
    assert stats.dropped["title not relevant"] == 1
    assert stats.dropped["too much experience required"] == 1
    assert stats.dropped["fluent Italian required"] == 1
    assert stats.dropped["older than max_age_days"] == 1
    italian = kept[1]
    assert italian.language == "it"
    assert "Posting in Italian" in italian.flags and "Remote" in italian.flags
