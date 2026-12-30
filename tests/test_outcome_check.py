"""`check` warns about an open note that does not say what is true when it is done."""

import pytest

NO_DONE_WHEN = "no `## Done when`: say what is true when it is done"
CHILDREN_ONLY = "`## Done when` only says every child is closed: say what is true at the end"
NO_SYMPTOM = "`## Symptom` does not give the actual and the expected behaviour"
NO_TRIGGER = "`## Trigger` is empty: give at least one step that reproduces the bug"
TASK = {}
BUG = {"type": "bug", "subtype": "", "evidence": ["static"]}
EPIC = {"type": "epic"}
SYMPTOM = "## Symptom\n\n- Observed: the export hangs.\n- Expected: the export finishes.\n\n"
TRIGGER = "## Trigger\n\n1. Run `api export` on an empty table.\n"


@pytest.mark.parametrize(
    ("meta", "body"),
    [
        (TASK, "## Done when\n\nAn export of 1 GB takes under a minute.\n"),
        ({"status": "done", "plan": "", **TASK}, "## Outcome\n\nShipped.\n"),
        (BUG, SYMPTOM + TRIGGER),
        (BUG, "## Symptom\n\n**Actual:** the export hangs.\n**Expected:** it finishes.\n\n" + TRIGGER),
        (EPIC, "## Done when\n\n1.0 is tagged and every child is closed.\n"),
    ],
    ids=[
        "task with done when",
        "closed task without done when",
        "bug with symptom and trigger, without done when",
        "bug with actual instead of observed",
        "epic with an outcome besides its children",
    ],
)
def test_check_note_with_an_outcome_reports_nothing(realm, meta, body):
    realm.write_issue("api", "x", body=body, outcome=False, **meta)

    assert realm.findings("warning") == []


@pytest.mark.parametrize(
    ("meta", "body", "warning"),
    [
        (TASK, "## Goal\n\nFaster exports.\n", NO_DONE_WHEN),
        (TASK, "## Done when\n\n## Steps\n\n1. Do it.\n", NO_DONE_WHEN),
        (BUG, "## Symptom\n\n- Observed: the export hangs.\n\n" + TRIGGER, NO_SYMPTOM),
        (BUG, SYMPTOM, NO_TRIGGER),
        (EPIC, "## Goal\n\nRelease 1.0.\n", NO_DONE_WHEN),
        (EPIC, "## Done when\n\nEvery child is closed.\n", CHILDREN_ONLY),
        (EPIC, "## Done when\n\nAll child issues are done\n", CHILDREN_ONLY),
        (EPIC, "## Done when\n\nEvery child is filed or closed.\n", CHILDREN_ONLY),
    ],
    ids=[
        "task without done when",
        "task with empty done when",
        "bug without expected behaviour",
        "bug without trigger",
        "epic without done when",
        "epic done when every child is closed",
        "epic done when all issues are done",
        "epic done when every child is filed or closed",
    ],
)
def test_check_open_note_without_an_outcome_is_a_warning(realm, meta, body, warning):
    realm.write_issue("api", "x", body=body, outcome=False, **meta)

    assert warning in realm.findings("warning")
