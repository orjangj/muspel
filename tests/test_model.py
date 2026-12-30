"""Notes as text: frontmatter parsed and written back, and the fields an Issue reads from it."""

import datetime

import pytest

from muspel.model import Issue, dump_frontmatter, parse_note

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
TRACKER = "https://acme.atlassian.net/browse/API"
REPOS = [{"url": "github.com/acme/api", "tracker": "self"}, {"url": "gitlab.com/acme/web"}]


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


@pytest.mark.parametrize(
    ("frontmatter", "key", "expected"),
    [
        ("plan: now\nscore:\n  business_value: 3\n  job_size: 2\n", "score", {"business_value": 3, "job_size": 2}),
        ("projects: []\n", "projects", []),
        ("projects:\n  - api\n  - web\n", "projects", ["api", "web"]),
        ("repos:\n  - url: github.com/acme/api\n    tracker: self\n  - url: gitlab.com/acme/web\n", "repos", REPOS),
        (
            f"repos:\n  - url: github.com/acme/api\n    tracker: {TRACKER}\n",
            "repos",
            [{"url": "github.com/acme/api", "tracker": TRACKER}],
        ),
    ],
    ids=[
        "mapping",
        "empty list",
        "block list of scalars",
        "block list of mappings",
        "value with a url keeps its colon",
    ],
)
def test_parse_note_block_value_reads_as_its_type(frontmatter, key, expected):
    meta, _, _ = parse_note(f"---\n{frontmatter}---\n# T\n")

    assert meta[key] == expected


def test_parse_note_without_frontmatter_returns_none_and_the_title():
    meta, title, _ = parse_note("# Just a note\n")

    assert (meta, title) == (None, "Just a note")


@pytest.mark.parametrize(
    "text",
    [
        "---\ntype: bug\n# Title\n",
        "---\ntype: bug\n  - stray\n---\n# T\n",
        "---\nrepos:\n    tracker: self\n---\n# T\n",
    ],
    ids=["unclosed", "indented line under a key with a value", "mapping line before the first item"],
)
def test_parse_note_malformed_frontmatter_reports_error(text):
    meta, _, _ = parse_note(text)

    assert "__error__" in meta


# dump_frontmatter


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        (
            {"plan": "now", "score": {"business_value": 3, "job_size": 2}},
            "---\nplan: now\nscore:\n  business_value: 3\n  job_size: 2\n---\n",
        ),
        (
            {"repos": [{"url": "github.com/acme/api", "tracker": "self"}]},
            "---\nrepos:\n  - url: github.com/acme/api\n    tracker: self\n---\n",
        ),
    ],
    ids=["mapping", "list of mappings"],
)
def test_dump_frontmatter_writes_a_block(meta, expected):
    assert dump_frontmatter(meta) == expected


@pytest.mark.parametrize(
    "meta",
    [
        {"type": "task", "projects": ["a", "b"], "job_size": 3, "upstream": ""},
        {"plan": "now", "score": {"business_value": 3, "job_size": 2}},
        {"repos": REPOS},
    ],
    ids=["scalars and a list", "mapping", "list of mappings"],
)
def test_dump_frontmatter_round_trips_through_parse(meta):
    parsed, _, _ = parse_note(dump_frontmatter(meta) + "\n# T\n")

    assert parsed == meta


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
