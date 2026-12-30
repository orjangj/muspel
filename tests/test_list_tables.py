"""The text tables of `list`, `issue list`, `issue search` and `project list`, and the roadmap's upstream cell.

The commands choose rows, not columns: a row shows the same cells in every list. DONE, LINKS and UPSTREAM are
added only when a row has something to show in them.
"""

import re
from datetime import timedelta

import pytest

from muspel.render import upstream_label
from tests.helpers import TODAY

FIXED = ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE"]
DUE = (TODAY + timedelta(days=45)).isoformat()
PR = "https://github.com/acme/api/pull/12"
ISSUE = "https://github.com/acme/api/issues/41"
JIRA = "https://acme.atlassian.net/browse/SHOP-3"


def cells(text):
    """The header names and each line's cells of a table, cut at the header's column starts."""
    header, *lines = text.splitlines()
    starts = [m.start() for m in re.finditer(r"\S+", header)]
    ends = [*starts[1:], None]
    return header.split(), [[line[a:b].strip() for a, b in zip(starts, ends, strict=True)] for line in lines]


def table(realm, *args):
    """The header names and {ID: cells} of a table."""
    header, rows = cells(realm.ok(*args))
    return header, {row[0]: row for row in rows}


@pytest.fixture
def rework(realm):
    """api:1 epic Rework, due in 45 days; api:2 task Child under it, in now; api:3 task Later."""
    realm.epic("Rework", "--due", DUE)
    realm.issue("Child", "--parent", "api:1")
    realm.ok("issue", "edit", "api:2", "--plan", "now")
    realm.issue("Later")
    return realm


# Columns


@pytest.mark.parametrize(
    "args",
    [("list", "--type", "task"), ("issue", "list"), ("issue", "search", "Later")],
    ids=["list", "issue list", "issue search"],
)
def test_table_of_issues_without_links_has_the_fixed_columns(rework, args):
    assert table(rework, *args)[0] == FIXED


@pytest.mark.parametrize("args", [("list",), ("issue", "list", "--type", "epic")], ids=["list", "epic list"])
def test_table_with_an_epic_adds_the_done_column(rework, args):
    assert table(rework, *args)[0] == [*FIXED, "DONE"]


@pytest.mark.parametrize(
    ("ref", "list_args", "other_args"),
    [
        ("api:3", ("list", "--type", "task"), ("issue", "list")),
        ("api:1", ("list",), ("issue", "list", "--type", "epic")),
    ],
    ids=["issue", "epic"],
)
def test_row_in_list_is_the_same_as_in_the_issue_or_epic_list(rework, ref, list_args, other_args):
    assert table(rework, *list_args)[1][ref] == table(rework, *other_args)[1][ref]


# Rows


def test_list_project_shows_epics_then_issues_by_section_with_their_links(realm):
    realm.epic("Login rework", "--due", DUE)
    gate = realm.issue("Gate")
    realm.ok("issue", "edit", str(realm.issue("Urgent")), "--plan", "now")
    realm.issue("Waiting", "--blocked-by", str(gate))
    realm.ok("issue", "close", str(realm.issue("Finished")))

    header, rows = cells(realm.ok("list", "-p", "api"))

    assert header == [*FIXED, "DONE", "LINKS"]
    assert rows == [
        ["api:1", "epic", "open", "-", "+45d", "8", "Login rework", "0/0", ""],
        ["api:3", "task", "open", "now", "-", "3", "Urgent", "", ""],
        ["api:2", "task", "open", "backlog", "-", "3", "Gate", "", ""],
        ["api:4", "task", "blocked", "backlog", "-", "3", "Waiting", "", "blocked by api:2"],
    ]


def test_issue_list_row_shows_its_plan_the_due_date_and_priority_it_takes_from_its_epic(rework):
    assert table(rework, "issue", "list")[1]["api:2"][:6] == ["api:2", "task", "open", "now", "+45d", "4"]


def test_epic_list_row_shows_the_epics_progress(rework):
    row = table(rework, "issue", "list", "--type", "epic")[1]["api:1"]

    assert row == ["api:1", "epic", "open", "-", "+45d", "8", "Rework", "0/1"]


def test_epic_list_children_puts_each_child_under_its_epic_with_the_same_columns(rework):
    lines = rework.ok("issue", "list", "--type", "epic", "--children").splitlines()

    assert lines[2].split() == ["api:2", "task", "open", "now", "+45d", "4", "Child"]


@pytest.mark.parametrize(
    ("args", "extra"), [(("list",), ["DONE"]), (("issue", "list"), [])], ids=["list", "issue list"]
)
def test_draft_row_shows_dashes_for_what_it_lacks_and_drops_no_column(rework, args, extra):
    rework.ok("issue", "new", "Idea", "-p", "api")

    header, rows = table(rework, *args)

    assert header == [*FIXED, *extra]
    assert rows["api:4"][:7] == ["api:4", "-", "draft", "backlog", "-", "-", "Idea"]


# LINKS


@pytest.fixture
def blocked(realm):
    """api:1 Blocker, api:2 Waiter, blocked by it."""
    realm.issue("Blocker")
    realm.issue("Waiter", "--blocked-by", "api:1")
    return realm


def test_issue_list_open_blocker_adds_the_links_column_last(blocked):
    header, rows = table(blocked, "issue", "list")

    assert header == [*FIXED, "LINKS"]
    assert rows["api:2"][-2:] == ["Waiter", "blocked by api:1"]


def test_issue_list_links_cell_names_a_note_blocker_and_a_url(realm):
    realm.issue("Review")
    realm.issue("Waiter", "--blocked-by", "api:1", "--blocked-by", PR)

    assert table(realm, "issue", "list")[1]["api:2"][-1] == "blocked by api:1, #12"


def test_issue_list_closed_blocker_drops_the_links_column(blocked):
    blocked.ok("issue", "close", "api:1")

    assert table(blocked, "issue", "list")[0] == FIXED


def test_issue_list_json_gives_the_open_blocker_refs(blocked):
    rows = blocked.json("issue", "list")["issues"]

    assert {r["ref"]: r["open_blocker_refs"] for r in rows} == {"api:1": [], "api:2": ["api:1"]}


# UPSTREAM


def test_issue_list_upstream_link_adds_the_upstream_column_with_its_short_ref(rework):
    rework.ok("issue", "edit", "api:3", "--upstream", "https://github.com/acme/shop/issues/12", "--upstream", JIRA)

    header, rows = table(rework, "issue", "list")

    assert header == [*FIXED, "UPSTREAM"]
    assert rows["api:3"][-1] == "acme/shop#12 +1"


@pytest.mark.parametrize(
    ("urls", "expected"),
    [
        ([], ""),
        ([ISSUE], f"[#41]({ISSUE})"),
        ([JIRA], f"[SHOP-3]({JIRA})"),
        ([ISSUE, PR, JIRA], f"[#41]({ISSUE}) +2"),
    ],
    ids=["none", "numbered", "key", "first link and a count"],
)
def test_upstream_label_links_the_first_upstream_and_counts_the_rest(urls, expected):
    assert upstream_label(urls) == expected


# project list

PROJECT_HEADER = ["PROJECT", "NOW", "NEXT", "BACKLOG", "DRAFTS", "REPOS", "DESCRIPTION"]


def test_project_list_counts_each_section_drafts_and_repos_under_its_header(realm):
    realm.issue("Retry webhooks")
    realm.ok("issue", "new", "Idea", "-p", "api")
    realm.edit_text(
        realm.root / "projects" / "api" / "PROJECT.md",
        "repos: []",
        "repos: [github.com/acme/api, github.com/acme/api-docs]",
    )

    header, rows = table(realm, "project", "list")

    assert header == PROJECT_HEADER
    assert rows["api"][:6] == ["api", "0", "0", "1", "1", "2"]


def test_project_list_columns_line_up_with_a_long_project_name(realm):
    realm.ok("project", "add", "storefront-admin", "Admin pages of the shop")

    header, *lines = realm.ok("project", "list").splitlines()

    assert next(line for line in lines if line.startswith("api ")).index("0") == header.index("NOW")
