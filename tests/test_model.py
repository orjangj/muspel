"""Notes as text: the title and body of a note, and the fields an Issue reads from its frontmatter."""

import datetime

import pytest

from muspel.model import Issue, parse_note

NOTE = """---
type: bug
projects: [api, web]   # comment is ignored
status: open
since: 2026-12-12
created: 2026-12-10
evidence: [static, observed]
plan: now
score:
  business_value: 5
  risk_reduction: 8
  job_size: 2
---

# Password reset link never expires

Body text.

## Outcome

Reset links expire after one hour since 2.4.0.

## Verification

Run it.
"""


def issue_with(**meta):
    return Issue(path=None, project="api", title="t", meta=meta, body="")


# parse_note


def test_parse_note_full_frontmatter_returns_typed_values():
    meta, title, body = parse_note(NOTE)

    assert meta["projects"] == ["api", "web"]
    assert meta["score"]["job_size"] == 2
    assert meta["since"] == "2026-12-12"
    assert title == "Password reset link never expires"
    assert "Body text." in body


def test_parse_note_without_frontmatter_returns_none_and_the_title():
    meta, title, _ = parse_note("# Just a note\n")

    assert (meta, title) == (None, "Just a note")


# Issue fields


def test_priority_missing_input_returns_none():
    assert issue_with(score={"business_value": 2, "job_size": 3}).priority is None


def test_sort_key_unscored_sorts_after_lowest_priority():
    lowest = issue_with(score={"business_value": 1, "risk_reduction": 1, "job_size": 20})
    unscored = issue_with()

    assert lowest.sort_key() < unscored.sort_key()


@pytest.mark.parametrize(
    ("since", "expected"),
    [("2026-12-12", datetime.date(2026, 12, 12)), ("soon", None)],
    ids=["valid", "invalid"],
)
def test_since_reads_a_date_or_none(since, expected):
    assert issue_with(since=since).since == expected


def test_outcome_returns_section_text():
    meta, title, body = parse_note(NOTE)

    issue = Issue(path=None, project="api", title=title, meta=meta, body=body)

    assert issue.outcome == "Reset links expire after one hour since 2.4.0."


def test_outcome_missing_section_returns_empty():
    assert issue_with().outcome == ""


@pytest.mark.parametrize(
    ("upstream", "expected"),
    [("https://x.org/1", ["https://x.org/1"]), ("", [])],
    ids=["single url", "unset"],
)
def test_upstream_reads_as_a_list(upstream, expected):
    assert issue_with(upstream=upstream).upstream == expected
