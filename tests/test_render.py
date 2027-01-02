"""What generate writes, the project and global roadmaps and HISTORY.md, plus rank references, history and text
tables."""

import datetime
import json

import pytest

from muspel.forge import generate
from muspel.note.refs import resolve_ref
from muspel.render import history, history_markdown, text_table
from muspel.tree import BEGIN, END, MuspelError
from tests.helpers import TODAY

ISSUE_7 = "https://github.com/acme/api/issues/7"
ISSUE_9 = "https://github.com/acme/api/issues/9"
HISTORY_VERSION = 1
HEADERS = ("P", "TITLE")
LINKED_HEADERS = ("P", "TITLE", "LINKS")
LONG = "A title that is too long"


def block(text):
    return text[text.index(BEGIN) : text.index(END)]


def generated(realm, project="api"):
    """The generated block of a project's roadmap, or the realm's with project=None, after generate."""
    generate(realm.tree, today=TODAY)
    return block(realm.roadmap(project))


@pytest.fixture
def two(realm):
    """A realm with projects api and web."""
    realm.ok("project", "add", "web", "Web front end")
    return realm


def done(realm, project, slug, since, **meta):
    """A done issue titled slug whose outcome says `slug shipped.`"""
    body = f"## Outcome\n\n{slug} shipped.\n"
    return realm.write_issue(project, slug, title=slug, status="done", since=since, body=body, **meta)


# Project roadmap


def test_roadmap_ranks_by_priority_within_section(realm):
    realm.write_issue("api", "low", title="Low", job_size=8, risk_reduction=1, business_value=1)
    realm.write_issue("api", "high", title="High", job_size=1, risk_reduction=8, business_value=8)

    text = generated(realm)

    assert "| 1 | api:2 | [High](issues/high.md) |" in text
    assert "| 2 | api:1 | [Low](issues/low.md) |" in text


def test_roadmap_puts_issue_in_its_plan_section(realm):
    realm.write_issue("api", "later", title="Later", plan="backlog")

    text = generated(realm)

    now, backlog = text.index("## Now"), text.index("## Backlog")
    assert text.index("[Later]") > backlog
    assert "_None._" in text[now:backlog]


def test_roadmap_leaves_out_closed_issues(realm):
    realm.write_issue("api", "gone", title="Gone", status="done")

    assert "Gone" not in generated(realm)


def test_roadmap_fractional_priority_shows_one_decimal(realm):
    realm.write_issue("api", "x", business_value=5, risk_reduction=2, job_size=3)

    assert "| 2.7 |" in generated(realm)


def test_roadmap_lists_an_unscored_issue_under_drafts_only(realm):
    realm.write_issue("api", "x", plan="backlog", job_size=None, risk_reduction=None, business_value=None)

    text = generated(realm)

    assert "| 1 | api:1 | [x](issues/x.md) | task | score | 2026-12-01 |" in text
    assert "| ? |" not in text


def test_roadmap_shows_evidence_parent_and_github(realm):
    realm.write_issue("api", "epic", title="Security findings")
    realm.write_issue(
        "api", "x", type="bug", subtype=None, evidence=["static", "observed"], parent="api:1", upstream=[ISSUE_7]
    )

    text = generated(realm)

    assert "| bug | static, observed |" in text
    assert "[Security findings](issues/epic.md)" in text
    assert f"[#7]({ISSUE_7})" in text


def test_roadmap_includes_shared_issues_naming_the_project(two):
    two.write_issue("shared", "both", title="Both", projects=["api", "web"])
    two.write_issue("shared", "none", title="Nobody", projects=[])

    text = generated(two)

    assert "[Both](../shared/issues/both.md)" in text
    assert "Nobody" not in text


def test_roadmap_is_generated_whole_from_project_and_notes(realm):
    generate(realm.tree, today=TODAY)

    text = realm.roadmap()

    assert text.startswith(f"# api roadmap\n\nBackend API. See [PROJECT.md](PROJECT.md).\n\n{BEGIN}\n")


def test_roadmap_hand_text_is_replaced(realm):
    path = realm.root / "projects" / "api" / "ROADMAP.md"
    path.write_text(f"---\ndescription: Old\n---\n\nHand text.\n\n{BEGIN}\n{END}\n")

    generate(realm.tree, today=TODAY)

    assert "Hand text." not in path.read_text()


# Global roadmap


def test_global_ranks_now_across_projects_with_projects_column(two):
    two.write_issue("api", "a", title="A", job_size=3)
    two.write_issue("shared", "s", title="S", projects=["api", "web"], job_size=1)
    two.write_issue("shared", "n", title="N", projects=[], job_size=2)

    text = generated(two, project=None)

    assert "| 1 | shared:1 | [S](projects/shared/issues/s.md) | api, web |" in text
    assert "| 2 | shared:2 | [N](projects/shared/issues/n.md) | - |" in text
    assert "| 3 | api:1 | [A](projects/api/issues/a.md) | api |" in text


def test_global_leaves_backlog_out_and_counts_it(realm):
    realm.write_issue("api", "a", title="Waiting", plan="backlog")
    realm.write_issue("api", "b", plan="now")

    text = generated(realm, project=None)

    assert "Waiting" not in text
    assert "| [api](projects/api/ROADMAP.md) | 0 | 1 | 0 | 1 | Backend API |" in text


# generate --check and HISTORY.md


@pytest.fixture
def one(realm):
    """A realm with one open issue in api, not generated yet."""
    realm.write_issue("api", "a")
    return realm


def test_generate_check_stale_tree_lists_files_without_writing(one):
    before = one.roadmap(None)

    changed = generate(one.tree, today=TODAY, check=True).changed

    assert one.root / "ROADMAP.md" in changed
    assert one.roadmap(None) == before


@pytest.mark.parametrize("days", [0, 1], ids=["same day", "next day"])
def test_generate_check_after_generate_lists_nothing(one, days):
    generate(one.tree, today=TODAY)

    changed = generate(one.tree, today=TODAY + datetime.timedelta(days=days), check=True).changed

    assert changed == []


def test_generate_check_does_not_delete_expired_notes(one):
    (one.root / "muspel.toml").write_text('[history]\non_expiry = "delete"\n')
    path = one.write_issue("api", "old", status="done", since="2024-01-01")

    result = generate(one.tree, today=TODAY, check=True)

    assert path.exists()
    assert result.deleted == [path]


def test_generate_writes_history_for_retention_window(realm):
    done(realm, "api", "recent", "2026-06-01")
    ancient = done(realm, "api", "ancient", "2025-06-01")

    generate(realm.tree, today=TODAY)

    text = (realm.root / "projects" / "api" / "HISTORY.md").read_text()
    assert "Closed in the last 365 days." in text
    assert "recent" in text
    assert "ancient" not in text
    assert ancient.exists()


def test_generate_on_expiry_delete_removes_expired_notes(realm):
    (realm.root / "muspel.toml").write_text('[history]\non_expiry = "delete"\n')
    path = done(realm, "api", "ancient", "2025-06-01")

    generate(realm.tree, today=TODAY)

    assert not path.exists()


# resolve_ref


def test_resolve_ref_before_first_generate_fails_with_message(realm):
    with pytest.raises(MuspelError, match="not generated yet"):
        resolve_ref(realm.tree, "api:now:1")


@pytest.fixture
def ranked(realm):
    """api: high ranks first in Now, low second; generated."""
    realm.high = realm.write_issue("api", "high", job_size=1)
    realm.low = realm.write_issue("api", "low", job_size=5)
    generate(realm.tree, today=TODAY)
    return realm


@pytest.mark.parametrize(("ref", "slug"), [("api:now:2", "low"), ("now:1", "high")], ids=["project", "global"])
def test_resolve_ref_rank_returns_the_note(ranked, ref, slug):
    path = resolve_ref(ranked.tree, ref)

    assert path == getattr(ranked, slug)


def test_resolve_ref_reads_table_as_last_generated(ranked):
    ranked.write_issue("api", "low", id=2, job_size=1, risk_reduction=8, business_value=8)

    path = resolve_ref(ranked.tree, "api:now:1")

    assert path == ranked.high


@pytest.mark.parametrize("ref", ["api:now:3", "api", "api:later:1", "api:now:x", "ghost:now:1", "backlog:1"])
def test_resolve_ref_bad_ref_raises(ranked, ref):
    with pytest.raises(MuspelError):
        resolve_ref(ranked.tree, ref)


# history


def titles(realm, **kwargs):
    return [e.issue.title for g in history(realm.tree, **kwargs).groups for sub in g.epics for e in sub.entries]


def test_history_lists_done_newest_first(realm):
    done(realm, "api", "old", "2026-10-01")
    done(realm, "api", "new", "2026-12-01")

    assert titles(realm) == ["new", "old"]


@pytest.mark.parametrize(
    ("include_wontfix", "expected"), [(False, []), (True, ["nope"])], ids=["by default", "with wontfix"]
)
def test_history_leaves_out_open_and_wontfix_unless_asked(realm, include_wontfix, expected):
    realm.write_issue("api", "open")
    realm.write_issue("api", "nope", status="wontfix")

    assert titles(realm, include_wontfix=include_wontfix) == expected


def test_history_dates_are_inclusive(realm):
    done(realm, "api", "before", "2026-09-30")
    done(realm, "api", "first", "2026-10-01")
    done(realm, "api", "last", "2026-12-31")

    found = titles(realm, since=datetime.date(2026, 10, 1), until=datetime.date(2026, 12, 31))

    assert found == ["last", "first"]


def test_history_one_project_includes_shared_issues_naming_it(two):
    done(two, "api", "mine", "2026-12-01")
    done(two, "web", "theirs", "2026-12-01")
    done(two, "shared", "both", "2026-12-01", projects=["api", "web"])

    assert sorted(titles(two, project="api")) == ["both", "mine"]


def test_history_all_projects_lists_shared_issue_once(two):
    done(two, "shared", "both", "2026-12-01", projects=["api", "web"])

    assert titles(two) == ["both"]


def test_history_groups_by_epic_with_done_count(realm):
    realm.write_issue("api", "epic", title="Security")
    done(realm, "api", "a", "2026-12-01", parent="api:1")
    realm.write_issue("api", "b", parent="api:1")
    done(realm, "api", "loose", "2026-12-02")

    text = history_markdown(history(realm.tree), realm.root, realm.root)

    assert "### Security (1 of 2 done)" in text
    assert text.index("### Security") < text.index("### No epic")


def test_history_project_without_epics_has_no_epic_heading(realm):
    done(realm, "api", "a", "2026-12-01")

    text = history_markdown(history(realm.tree), realm.root, realm.root)

    assert "###" not in text


def test_history_markdown_shows_summary_outcome_and_link(realm):
    done(realm, "api", "a", "2026-12-01", type="bug", subtype=None, evidence=["reproduced"], upstream=[ISSUE_9])
    done(realm, "api", "b", "2026-12-02")

    text = history_markdown(history(realm.tree), realm.root, realm.root)

    assert "2 done: 1 bug, 1 task." in text
    assert f"- 2026-12-01 [a](projects/api/issues/a.md) ([#9]({ISSUE_9}))" in text
    assert "  a shipped." in text


@pytest.mark.parametrize(
    ("outcome", "base", "expected"),
    [
        ("See [b](b.md).", "projects/api", "See [b](issues/b.md)."),
        (
            "[pr](https://github.com/acme/api/pull/1), [top](#top), [b](b.md#fix).",
            "",
            "[pr](https://github.com/acme/api/pull/1), [top](#top), [b](projects/api/issues/b.md#fix).",
        ),
    ],
    ids=["sibling note rebased", "url and anchor kept"],
)
def test_history_markdown_rebases_outcome_links_to_the_file_it_writes(realm, outcome, base, expected):
    body = f"## Outcome\n\n{outcome}\n"
    realm.write_issue("api", "a", title="a", status="done", since="2026-12-01", body=body)

    text = history_markdown(history(realm.tree), realm.root / base, realm.root)

    assert f"  {expected}" in text


def test_history_json_is_versioned(realm):
    done(realm, "api", "a", "2026-12-01")

    data = json.loads(history(realm.tree).to_json(realm.root))

    assert (data["version"], data["issues"][0]["title"]) == (HISTORY_VERSION, "a")


# text_table


@pytest.mark.parametrize(
    ("headers", "rows", "options", "expected"),
    [
        (HEADERS, [], {}, ["P  TITLE"]),
        (HEADERS, [["10", "Long"], ["2", "Short"]], {}, ["P   TITLE", "10  Long", "2   Short"]),
        (HEADERS, [["1", LONG]], {"width": 12}, ["P  TITLE", "1  A title \u2026"]),
        (HEADERS, [["1", LONG]], {}, ["P  TITLE", f"1  {LONG}"]),
        (
            LINKED_HEADERS,
            [["1", LONG, "blocks api:2"]],
            {"width": 26, "cut": 1},
            ["P  TITLE      LINKS", "1  A title \u2026  blocks api:2"],
        ),
        (
            LINKED_HEADERS,
            [["1", LONG, ""], ["2", "Short", "blocks api:1"]],
            {"width": 26, "cut": 1},
            ["P  TITLE      LINKS", "1  A title \u2026", "2  Short      blocks api:1"],
        ),
    ],
    ids=[
        "no rows: header only",
        "columns padded to the widest cell",
        "last column cut to width",
        "no width: long cells kept",
        "chosen column cut, the ones after it kept",
        "cut column keeps short cells",
    ],
)
def test_text_table_lays_out_rows(headers, rows, options, expected):
    text = text_table(headers, rows, **options)

    assert text.splitlines() == expected
