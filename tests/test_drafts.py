"""Drafts: an open issue is a draft until it has a type and every score input its type takes. muspel derives the
status and never stores it; a draft stays in the backlog, listed under Drafts, until it is complete."""

from pathlib import Path

import pytest

from muspel.model import Issue
from tests.conftest import section
from tests.helpers import TODAY

FULL = ("--score", "business_value=5", "--score", "risk_reduction=3", "--score", "job_size=2")
NO_JOB_SIZE = ("--score", "business_value=5", "--score", "risk_reduction=3")
FULL_SCORE = {"business_value": 5, "risk_reduction": 3, "job_size": 2}
TITLE = "Session timeout is never logged"


@pytest.fixture
def draft(realm):
    """api:1, an untyped draft: an issue written with a title alone."""
    return Path(realm.ok("issue", "new", "-p", "api", TITLE))


def task(realm, title="Upgrade driver", *extra):
    """A task written with the score options in extra, a draft without a full score."""
    return realm.issue(title, *extra, scored=False)


# What makes a draft


@pytest.mark.parametrize(
    ("meta", "missing", "is_draft"),
    [
        ({}, ["type", "score"], True),
        ({"type": "task"}, ["score"], True),
        ({"type": "task", "score": {"business_value": 5, "risk_reduction": 3}}, ["job_size"], True),
        ({"type": "task", "score": FULL_SCORE}, [], False),
        ({"status": "wontfix"}, ["type", "score"], False),
    ],
    ids=["untyped", "typed without score", "partial score", "full score", "closed"],
)
def test_issue_is_draft_until_it_has_a_type_and_a_full_score(meta, missing, is_draft):
    issue = Issue(path=None, project="api", title="t", meta={"status": "open", **meta}, body="", today=TODAY)

    assert (issue.missing, issue.is_draft) == (missing, is_draft)


def test_issue_new_draft_writes_an_open_untyped_issue_in_the_backlog(realm, draft):
    meta = realm.meta(draft)

    assert draft == realm.root / "projects" / "api" / "issues" / "1-session-timeout-is-never-logged.md"
    assert (meta["type"], meta["status"], meta["plan"]) == ("", "open", "backlog")


@pytest.mark.parametrize(
    ("args", "is_draft"),
    [((), True), (("--type", "task"), True), (("--type", "task", *FULL), False)],
    ids=["title alone", "type without score", "type and full score"],
)
def test_issue_list_json_marks_a_draft(realm, args, is_draft):
    realm.ok("issue", "new", "-p", "api", TITLE, *args)

    assert realm.json("issue", "list")["issues"][0]["draft"] is is_draft


def test_check_new_draft_has_no_findings(realm, draft):
    assert realm.check()[1]["findings"] == []


# Listing drafts


def test_issue_list_status_open_includes_drafts(realm):
    task(realm, "Draft one")
    task(realm, "Ranked one", *FULL)

    assert len(realm.json("issue", "list", "--status", "open")["issues"]) == 2


def test_issue_list_json_keeps_the_stored_open_status(realm):
    task(realm)

    assert realm.json("issue", "list")["issues"][0]["status"] == "open"


def test_list_json_has_drafts_among_the_issues(realm, draft):
    data = realm.json("list")

    assert "drafts" not in data
    assert [(r["ref"], r["draft"]) for r in data["issues"]] == [("api:1", True)]


def test_issue_show_path_by_drafts_rank_after_forge(realm, draft):
    realm.ok("forge")

    assert realm.ok("issue", "show", "--path", "api:drafts:1") == str(draft)


# Roadmaps


def test_roadmap_shows_drafts_first_with_their_count(realm, draft):
    realm.ok("forge")

    text = realm.roadmap()
    assert text.index("## Drafts (1)") < text.index("## Now")
    assert TITLE in section(text, "Drafts (1)")


def test_roadmap_drafts_table_shows_type_and_what_is_missing(realm, draft):
    partial = task(realm, "Upgrade driver", *NO_JOB_SIZE)

    realm.ok("forge")

    drafts = section(realm.roadmap(), "Drafts (2)")
    assert "| # | ID | Draft | Type | Missing | Created |" in drafts
    assert f"(issues/{draft.name}) |  | type, score | 2026-12-17 |" in drafts
    assert f"(issues/{partial.name}) | task | job_size | 2026-12-17 |" in drafts


def test_roadmap_lists_drafts_in_the_order_written(realm):
    realm.ok("issue", "new", "-p", "api", "Zeta, written first")
    realm.ok("issue", "new", "-p", "api", "Alpha, written second")

    realm.ok("forge")

    drafts = section(realm.roadmap(), "Drafts (2)")
    assert drafts.index("Zeta") < drafts.index("Alpha")


def test_global_roadmap_counts_drafts_apart_from_the_backlog(realm):
    task(realm)

    realm.ok("forge")

    text = realm.roadmap(None)
    assert "| Project | Drafts | Now | Next | Backlog | Description |" in text
    assert "| 1 | 0 | 0 | 0 | Backend API |" in text


@pytest.fixture
def partial(realm):
    """A task without a job size, forged, then given one: a draft completed since the last forge."""
    path = task(realm, "Upgrade driver", *NO_JOB_SIZE)
    realm.ok("forge")
    realm.ok("issue", "edit", str(path), "--score", "job_size=2")
    return path


def test_forge_ranks_a_completed_draft_in_the_backlog(realm, partial):
    realm.ok("forge")

    assert "Upgrade driver" in section(realm.roadmap(), "Backlog")
    assert "## Drafts (0)" in realm.roadmap()


def test_forge_reports_a_completed_draft_moving_to_the_backlog(realm, partial):
    out = realm.ok("forge")

    assert '"Upgrade driver" drafts:1 -> backlog:1' in out


# Planning a draft


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("--plan", "now"), "a draft stays in the backlog"),
        (("--type", "task", "--plan", "next"), "a draft stays in the backlog"),
        (("--type", "epic", "--score", "job_size=2"), "job_size"),
        (("--type", "story"), "invalid choice: 'story'"),
    ],
    ids=["plan now", "type with plan next and no score", "epic with a job size", "unknown type"],
)
def test_issue_edit_on_a_draft_refuses_and_keeps_it_an_untyped_backlog_draft(realm, draft, args, error):
    err = realm.refused("issue", "edit", "api:1", *args)

    assert error in err
    assert (realm.meta(draft)["type"], realm.meta(draft)["plan"]) == ("", "backlog")


def test_issue_edit_clearing_a_score_input_in_now_is_refused_with_a_hint(realm):
    path = task(realm, "Upgrade driver", *FULL)
    realm.ok("issue", "edit", str(path), "--plan", "now")

    err = realm.refused("issue", "edit", str(path), "--score", "job_size=")

    assert "clearing job_size makes this issue a draft, and a draft stays in the backlog" in err
    assert "muspel issue edit api:1 --plan backlog" in err
    assert realm.meta(path)["score"]["job_size"] == 2


def test_check_draft_planned_next_is_an_error(realm):
    realm.edit_text(task(realm), "plan: backlog", "plan: next")

    errors = realm.findings("error")

    assert any("a draft stays in the backlog" in m for m in errors), errors


# Checks on drafts


def test_check_closed_untyped_issue_is_an_error(realm, draft):
    realm.edit_text(draft, "status: open", "status: done")

    errors = realm.findings("error")

    assert any("a closed issue needs a type" in m for m in errors), errors


def test_check_untyped_issue_closed_as_wontfix_has_no_errors(realm, draft):
    realm.ok("issue", "close", str(draft), "--wontfix")

    assert realm.findings("error") == []


def test_check_issue_blocked_by_a_draft_warns(realm, draft):
    task(realm, "Waits", "--blocked-by", "api:1")

    warnings = realm.findings("warning")

    assert any("is a draft; give it a type and score" in m for m in warnings), warnings


# Turning a draft into an issue


def test_issue_edit_type_bug_turns_the_draft_into_a_bug_in_place(realm, draft):
    realm.append("api:1", "\nSeen while fixing login.\n")

    out = realm.ok("issue", "edit", "api:1", "--type", "bug", "--evidence", "static")

    meta = realm.meta(draft)
    assert out == str(draft)
    assert (meta["id"], meta["type"], meta["status"], meta["plan"], meta["evidence"]) == (
        1, "bug", "open", "backlog", ["static"]
    )  # fmt: skip
    assert "Seen while fixing login." in draft.read_text()


def test_issue_edit_type_with_plan_and_score_sets_them(realm, draft):
    realm.ok("issue", "edit", "api:1", "--type", "enhancement", "--plan", "next", *FULL)

    meta = realm.meta(draft)
    assert (meta["type"], meta["subtype"], meta["plan"], meta["score"]) == (
        "feature",
        "enhancement",
        "next",
        FULL_SCORE,
    )


def test_issue_edit_type_epic_turns_the_draft_into_an_epic_without_a_plan(realm, draft):
    realm.ok("issue", "edit", "api:1", "--type", "epic", "--due", "2027-02-01")

    meta = realm.meta(draft)
    assert (meta["type"], meta["plan"], str(meta["due"])) == ("epic", "", "2027-02-01")


def test_issue_edit_type_json_lists_the_note_written(realm, draft):
    data = realm.json("issue", "edit", "api:1", "--type", "task")

    assert (data["path"], data["removed"]) == (str(draft), [])
    assert str(draft) in data["written"]


def test_issue_merge_of_a_draft_into_a_task_appends_its_text(realm, draft):
    realm.append("api:1", "\nAlso seen on logout.\n")
    target = task(realm, "Ask about sessions")

    realm.ok("issue", "merge", "api:1", "--into", "api:2")

    assert "Also seen on logout." in target.read_text()


# Session start


def test_session_start_counts_drafts_with_unscored_issues(realm, draft):
    checkout = realm.linked_checkout()
    task(realm)
    realm.ok("forge")

    out = realm.session_start(checkout)[1]

    assert "Drafts: 2 to triage." in out
