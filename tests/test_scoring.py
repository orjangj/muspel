"""muspel scores with WSJF: priority is (business_value + time_criticality + risk_reduction) / job_size, one
decimal, with time_criticality from the due date. The inputs are stored in the note's score block."""

import pytest

from muspel.check import validate_issue
from muspel.errors import MuspelError
from muspel.model import Issue
from muspel.ops import edit_issue, new_issue
from muspel.scoring import WSJF
from muspel.tree import CONFIG_FILE
from tests.helpers import TODAY

INPUTS = {"business_value": 5, "risk_reduction": 8, "job_size": 2}  # priority 7: (5 + 1 + 8) / 2
SCORE_OPTIONS = ("--score", "business_value=5", "--score", "risk_reduction=8", "--score", "job_size=2")
SCORE_BLOCK = "score:\n  business_value: 5\n  risk_reduction: 8\n  job_size: 2\n---"
UNKNOWN_INPUT = "score has an unknown input '{}'; wsjf takes business_value, risk_reduction and job_size"


def wsjf_issue(created="2026-12-01", due="", **inputs):
    meta = {"status": "open", "created": created, "due": due, "score": inputs}
    return Issue(path=None, project="api", title="t", meta=meta, body="", model=WSJF, today=TODAY)


# Priority


@pytest.mark.parametrize(
    ("score", "time_criticality", "priority"),
    [
        ({}, 1, None),
        ({"business_value": 5, "job_size": 2}, 1, None),
        (INPUTS, 1, 7.0),
        ({"business_value": 5, "risk_reduction": 3, "job_size": 3}, 1, 3.0),
        ({"business_value": 5, "risk_reduction": 2, "job_size": 3}, 1, 2.7),
        ({"business_value": 1, "risk_reduction": 1, "job_size": 20}, 1, 0.2),
        ({"business_value": 20, "risk_reduction": 20, "job_size": 1}, 8, 48.0),
    ],
    ids=["no inputs", "some inputs", "cost of delay over job size", "whole", "one decimal", "half up", "highest"],
)
def test_wsjf_priority(score, time_criticality, priority):
    assert WSJF.priority(score, time_criticality=time_criticality) == priority


def test_sort_key_on_equal_priority_puts_higher_time_criticality_first():
    urgent = wsjf_issue(business_value=1, risk_reduction=2, job_size=2, due="2027-01-01")  # time_criticality 5

    assert urgent.sort_key() < wsjf_issue(business_value=5, risk_reduction=2, job_size=2).sort_key()


def test_sort_key_on_equal_priority_and_time_criticality_puts_the_older_note_first():
    older = wsjf_issue(created="2026-11-01", business_value=3, risk_reduction=3, job_size=3)

    assert (
        older.sort_key() < wsjf_issue(created="2026-12-01", business_value=3, risk_reduction=3, job_size=3).sort_key()
    )


# The model of a realm


def test_realm_init_writes_no_scoring_table(realm):
    assert "[scoring]" not in (realm.root / CONFIG_FILE).read_text()


def test_tree_issues_score_with_wsjf(realm):
    realm.write_issue("api", "a")

    assert (realm.tree.config.model, realm.tree.issues()[0].model) == (WSJF, WSJF)


def test_check_leftover_scoring_table_is_an_error_naming_it(realm):
    config = realm.root / CONFIG_FILE
    config.write_text(config.read_text() + '\n[scoring]\nmodel = "manual"\n')

    errors = realm.findings("error")

    assert any("[scoring]" in m and "WSJF" in m for m in errors), errors


# Check


def validate(realm, **meta):
    realm.write_issue("api", "a", **meta)
    tree = realm.tree
    return validate_issue(tree.issues()[0], tree, TODAY)


@pytest.mark.parametrize(
    ("meta", "error"),
    [
        ({"job_size": 4}, "job_size '4' must be one of 1, 2, 3, 5, 8, 13, 20"),
        ({"score": {"priority": 7}}, UNKNOWN_INPUT.format("priority")),
        ({"score": {"reach": 7}}, UNKNOWN_INPUT.format("reach")),
        ({"score": "confident"}, "`score: confident` is from the old scoring; this realm scores with wsjf"),
        ({"complexity": 2}, "`complexity` is from the old scoring; this realm scores with wsjf"),
    ],
    ids=["off the scale", "manual priority", "unknown input", "old confident score", "old score field"],
)
def test_validate_issue_score_error(realm, meta, error):
    errors, _ = validate(realm, **meta)

    assert error in errors


def test_validate_issue_some_inputs_in_the_backlog_is_a_draft_without_errors(realm):
    errors, _ = validate(realm, score={"business_value": 5}, plan="backlog")

    assert errors == []


def test_validate_issue_without_inputs_gives_no_not_scored_warning(realm):
    _, warnings = validate(realm, score="", plan="backlog")

    assert "not scored" not in warnings


# Writing a score


@pytest.fixture
def unscored(realm):
    """The path of api issue a, written by hand without a score."""
    return realm.write_issue("api", "a", score="")


def edit(realm, scores, **kwargs):
    tree = realm.tree
    edit_issue(tree, tree.issues()[0], TODAY, scores=scores, **kwargs)
    return realm.tree.issues()[0]


def test_edit_issue_scores_writes_the_inputs_as_a_score_block(realm, unscored):
    edit(realm, INPUTS)

    assert SCORE_BLOCK in unscored.read_text()


def test_edit_issue_one_input_keeps_the_others(realm, unscored):
    edit(realm, INPUTS)

    issue = edit(realm, {"job_size": 1})

    assert issue.priority == 14.0


def test_edit_issue_empty_inputs_clear_the_score(realm, unscored):
    edit(realm, INPUTS)

    issue = edit(realm, {"business_value": "", "risk_reduction": "", "job_size": ""}, updates={"plan": "backlog"})

    assert (issue.priority, issue.meta["score"]) == (None, "")


REFUSED_SCORES = pytest.mark.parametrize(
    ("scores", "error"),
    [
        ({"priority": 7}, "wsjf has no input 'priority'; its inputs are business_value"),
        ({**INPUTS, "job_size": 4}, "job_size '4' must be one of"),
    ],
    ids=["input of another model", "off the scale"],
)


@REFUSED_SCORES
def test_edit_issue_refuses_a_bad_score_and_writes_nothing(realm, unscored, scores, error):
    before = unscored.read_text()

    with pytest.raises(MuspelError, match=error):
        edit(realm, scores)

    assert unscored.read_text() == before


def new(realm, scores):
    return new_issue(realm.tree, "api", "task", "Clean up", TODAY, scores=scores)


@pytest.mark.parametrize(("scores", "stored"), [(INPUTS, INPUTS), (None, "")], ids=["scores", "none"])
def test_new_issue_writes_the_score_block(realm, scores, stored):
    new(realm, scores)

    assert realm.tree.issues()[0].meta["score"] == stored


@REFUSED_SCORES
def test_new_issue_refuses_a_bad_score_and_writes_no_note(realm, scores, error):
    with pytest.raises(MuspelError, match=error):
        new(realm, scores)

    assert realm.tree.issues() == []


def test_new_issue_with_some_inputs_writes_a_draft(realm):
    new(realm, {"job_size": 2})

    assert realm.tree.issues()[0].missing == ["business_value", "risk_reduction"]


# The --score option


def test_issue_edit_score_options_set_the_score_and_priority(realm):
    path = realm.issue("Clean up", scored=False)

    realm.ok("issue", "edit", str(path), *SCORE_OPTIONS)

    row = realm.json("issue", "list")["issues"][0]
    assert (row["priority"], row["score"]) == (7.0, INPUTS)


@pytest.mark.parametrize(
    ("option", "error"),
    [("job_size", "NAME=VALUE"), ("job_size=big", "a whole number"), ("time_criticality=5", "--due")],
    ids=["without an equals sign", "not a number", "time_criticality"],
)
def test_issue_edit_score_option_refuses(realm, option, error):
    path = realm.issue("Clean up", scored=False)

    assert error in realm.refused("issue", "edit", str(path), "--score", option)
