"""An epic is scored by its cost of delay: business value, time criticality from its due date, and risk reduction.
It takes no job size, and its score ranks it among epics only."""

import json

import pytest

from muspel.scoring import COST_OF_DELAY
from tests.conftest import section

SCORE = {"business_value": 5, "risk_reduction": 3}  # cost of delay 9 with time_criticality 1
SCORE_OPTIONS = ("--score", "business_value=5", "--score", "risk_reduction=3")
DUE_IN_THREE_DAYS = "2026-12-20"  # fewer than 7 days from TODAY: time criticality 8


def epic_order(realm):
    rows = [line for line in section(realm.roadmap(), "Epics").splitlines() if line.startswith("| ") and "[" in line]
    return [row.split("[")[1].split("]")[0] for row in rows]


def test_cost_of_delay_priority_is_the_sum_as_a_float():
    assert repr(COST_OF_DELAY.priority(SCORE)) == "9.0"


# Writing a score


def test_epic_new_with_score_stores_both_inputs(realm):
    path = realm.epic("Login rework", *SCORE_OPTIONS)

    assert realm.meta(path)["score"] == SCORE


def test_epic_new_with_job_size_fails_and_writes_nothing(realm):
    err = realm.refused(
        "issue", "new", "Login rework", "--type", "epic", "-p", "api", *SCORE_OPTIONS, "--score", "job_size=3"
    )

    assert "job_size" in err
    assert list((realm.root / "projects" / "api" / "issues").glob("*.md")) == []


def test_epic_new_with_one_input_is_a_draft_missing_the_other(realm):
    realm.epic("Login rework", "--score", "business_value=5")

    row = realm.json("issue", "list", "--type", "epic")["issues"][0]

    assert (row["draft"], row["missing"]) == (True, ["risk_reduction"])


def test_epic_edit_score_with_empty_values_clears_it(realm):
    path = realm.epic("Login rework", *SCORE_OPTIONS)

    realm.ok("issue", "edit", str(path), "--score", "business_value=", "--score", "risk_reduction=")

    assert realm.meta(path)["score"] == ""


def test_issue_edit_type_epic_on_a_draft_keeps_its_score(realm):
    draft = realm.ok("issue", "new", "Login rework", "-p", "api")

    path = realm.ok("issue", "edit", draft, "--type", "epic", *SCORE_OPTIONS)

    assert realm.meta(path)["score"] == SCORE


def test_check_epic_with_job_size_warns_that_the_next_write_drops_it(realm):
    path = realm.epic("Login rework", *SCORE_OPTIONS)
    realm.edit_text(path, "  risk_reduction: 3\n", "  risk_reduction: 3\n  job_size: 3\n")

    warnings = realm.findings("warning")

    assert any("job_size" in w and "the next muspel write drops it" in w for w in warnings), warnings


# Priority in lists and roadmaps


@pytest.mark.parametrize(
    ("args", "scored", "priority"),
    [(SCORE_OPTIONS, True, "9.0"), ((*SCORE_OPTIONS, "--due", DUE_IN_THREE_DAYS), True, "16.0"), ((), False, "null")],
    ids=["undated", "due in three days", "unscored"],
)
def test_epic_list_json_priority_is_cost_of_delay(realm, args, scored, priority):
    realm.epic("Login rework", *args, scored=scored)

    row = realm.json("issue", "list", "--type", "epic")["issues"][0]

    assert json.dumps(row["priority"]) == priority


def test_roadmap_epics_table_has_a_priority_column(realm):
    epic = realm.epic("Login rework", *SCORE_OPTIONS, "--due", "2027-06-30")

    realm.ok("forge")

    epics = section(realm.roadmap(), "Epics")
    assert "| # | ID | Epic | P | Due | Done |" in epics
    assert f"| 1 | api:1 | [Login rework](issues/{epic.name}) | 9 | 2027-06-30 | 0/0 |" in epics


def test_roadmap_unscored_epic_is_a_draft_and_not_in_the_epics_table(realm):
    realm.epic("Login rework", scored=False)

    realm.ok("forge")

    assert "Login rework" in section(realm.roadmap(), "Drafts (1)")
    assert "## Epics" not in realm.roadmap()


def test_roadmap_epics_rank_by_priority_then_due_then_title(realm):
    realm.epic("Low", "--score", "business_value=1", "--score", "risk_reduction=1")
    realm.epic("High late", *SCORE_OPTIONS, "--due", "2027-06-30")
    realm.epic("High soon", *SCORE_OPTIONS, "--due", "2027-05-31")
    realm.epic("High undated", *SCORE_OPTIONS)

    realm.ok("forge")

    assert epic_order(realm) == ["High soon", "High late", "High undated", "Low"]


def test_issue_list_child_priority_ignores_the_epics_score(realm):
    epic = realm.epic("Login rework", "--score", "business_value=20", "--score", "risk_reduction=20")
    score = ("--score", "business_value=3", "--score", "risk_reduction=1", "--score", "job_size=5")
    realm.issue("Hash passwords", "--parent", str(epic), *score)

    rows = realm.json("issue", "list")["issues"]

    assert rows[0]["priority"] == 1  # (3 + 1 + 1) / 5
