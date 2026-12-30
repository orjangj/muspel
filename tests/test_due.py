"""Due dates: an issue is worked to its effective due date, its own or its epic's, whichever is earlier, and its
time_criticality follows from the days left to it."""

import datetime

import pytest

from muspel.model import Issue
from muspel.scoring import time_criticality
from tests.helpers import TODAY

SCORE = {"business_value": 2, "risk_reduction": 2, "job_size": 1}  # priority 5 with time_criticality 1


def days(n):
    return TODAY + datetime.timedelta(days=n)


def issue(due=None, inherited_due=None, **score):
    meta = {"status": "open", "created": "2026-12-01", "due": due.isoformat() if due else "", "score": SCORE | score}
    return Issue(path=None, project="api", title="t", meta=meta, body="", today=TODAY, inherited_due=inherited_due)


# time_criticality and priority


@pytest.mark.parametrize(
    ("left", "expected"),
    [(None, 1), (91, 1), (90, 3), (30, 3), (29, 5), (7, 5), (6, 8), (-3, 8)],
    ids=["no due date", "91 days", "90 days", "30 days", "29 days", "7 days", "6 days", "overdue"],
)
def test_time_criticality_from_days_left(left, expected):
    due = None if left is None else days(left)

    assert time_criticality(due, TODAY) == expected


@pytest.mark.parametrize(
    ("due", "priority"), [(None, 5), (days(5), 12)], ids=["no due date", "due in 5 days, time_criticality 8"]
)
def test_issue_priority_takes_time_criticality_from_the_due_date(due, priority):
    assert issue(due=due).priority == priority


def test_issue_priority_ignores_a_stored_time_criticality():
    assert issue(time_criticality=8).priority == 5


@pytest.mark.parametrize(
    ("due", "inherited", "effective"),
    [(None, days(5), days(5)), (days(5), days(60), days(5)), (days(60), days(5), days(5)), (None, None, None)],
    ids=["epic's alone", "own before the epic's", "own after the epic's", "none"],
)
def test_issue_effective_due_is_the_earlier_of_its_own_and_its_epics(due, inherited, effective):
    assert issue(due=due, inherited_due=inherited).effective_due == effective


# Check


@pytest.fixture
def epic_due_soon(realm):
    """The file name of an api epic due in 5 days, written by hand."""
    return realm.write_issue("api", "e", type="epic", due=days(5).isoformat()).name


def test_check_issue_due_after_its_epics_warns(realm, epic_due_soon):
    realm.write_issue("api", "a", parent=epic_due_soon, due=days(60).isoformat())

    warnings = realm.findings("warning")

    assert any("after its epic's" in m for m in warnings), warnings


def test_check_bad_due_is_an_error(realm):
    realm.write_issue("api", "a", due="soon")

    assert "due 'soon' must be a date, YYYY-MM-DD" in realm.findings("error")


def test_check_stored_time_criticality_that_differs_warns(realm):
    realm.write_issue("api", "a", time_criticality=8)

    warnings = realm.findings("warning")

    assert any("time_criticality" in m and "due" in m for m in warnings), warnings


@pytest.mark.parametrize(
    "meta",
    [{"time_criticality": 1}, {"time_criticality": 8, "status": "done", "since": days(-1).isoformat()}],
    ids=["matches", "closed issue"],
)
def test_check_stored_time_criticality_reports_nothing(realm, meta):
    realm.write_issue("api", "a", body="## Outcome\n\nOk.\n", **meta)

    assert [m for m in realm.findings("warning") if "time_criticality" in m] == []


# Commands


def test_issue_new_due_sets_the_date(realm):
    path = realm.issue("Ship", "--due", days(5).isoformat())

    assert realm.meta(path)["due"] == days(5).isoformat()


def test_issue_edit_due_empty_clears_it(realm):
    path = realm.issue("Ship", "--due", days(5).isoformat())

    realm.ok("issue", "edit", str(path), "--due", "")

    assert realm.meta(path)["due"] == ""


def test_issue_list_shows_the_days_an_overdue_issue_is_late(realm):
    realm.issue("Late", "--due", days(-3).isoformat())

    assert "-3d" in realm.ok("issue", "list").splitlines()[1].split()


def test_issue_list_json_keeps_the_date_and_gives_the_effective_due_from_the_epic(realm):
    realm.epic("Release", "--due", days(5).isoformat())
    realm.issue("Child", "--parent", "api:1")

    row = realm.json("issue", "list")["issues"][0]

    assert (row["due"], row["effective_due"], row["time_criticality"]) == (None, days(5).isoformat(), 8)


def test_roadmap_ranks_by_the_time_criticality_of_the_due_date(realm):
    realm.issue("Later")
    realm.issue("Soon", "--due", days(5).isoformat())

    realm.ok("forge")

    assert realm.roadmap().index("Soon") < realm.roadmap().index("Later")
