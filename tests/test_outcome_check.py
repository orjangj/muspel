"""`check` warns about an open note that does not say what is true when it is done."""

import datetime
import unittest

from muspel.check import check_tree
from tests.helpers import TreeTestCase

TODAY = datetime.date(2026, 12, 17)
NO_DONE_WHEN = "no `## Done when`: say what is true when it is done"
CHILDREN_ONLY = "`## Done when` only says every child is closed: say what is true at the end"
NO_SYMPTOM = "`## Symptom` does not give the actual and the expected behaviour"
NO_TRIGGER = "`## Trigger` is empty: give at least one step that reproduces the bug"
BUG = {"type": "bug", "subtype": "", "evidence": ["static"]}
SYMPTOM = "## Symptom\n\n- Observed: the export hangs.\n- Expected: the export finishes.\n\n"
TRIGGER = "## Trigger\n\n1. Run `api export` on an empty table.\n"
DATED = "---\nid: 1\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\ndue:\n---\n\n# Note\n\n"


class OutcomeCheckTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def warnings(self):
        return [f.message for f in check_tree(self.tree, today=TODAY) if f.level == "warning"]

    def write_dated(self, folder, body):
        """A todo in todos/, or with folder "epics" an epic, which lives in issues/ as type epic."""
        epic = folder == "epics"
        path = self.root / "projects" / "api" / ("issues" if epic else folder) / "1-note.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text((DATED.replace("id: 1\n", "id: 1\ntype: epic\n") if epic else DATED) + body)

    def test_task_without_done_when_warns(self):
        self.write_issue("api", "x", body="## Goal\n\nFaster exports.\n", outcome=False)

        self.assertIn(NO_DONE_WHEN, self.warnings())

    def test_task_with_empty_done_when_warns(self):
        self.write_issue("api", "x", body="## Done when\n\n## Steps\n\n1. Do it.\n")

        self.assertIn(NO_DONE_WHEN, self.warnings())

    def test_task_with_done_when_reports_nothing(self):
        self.write_issue("api", "x", body="## Done when\n\nAn export of 1 GB takes under a minute.\n")

        self.assertEqual(self.warnings(), [])

    def test_closed_task_without_done_when_reports_nothing(self):
        self.write_issue("api", "x", status="done", plan="", body="## Outcome\n\nShipped.\n")

        self.assertNotIn(NO_DONE_WHEN, self.warnings())

    def test_bug_with_actual_expected_and_trigger_reports_nothing(self):
        self.write_issue("api", "x", body=SYMPTOM + TRIGGER, **BUG)

        self.assertEqual(self.warnings(), [])

    def test_bug_with_actual_instead_of_observed_reports_nothing(self):
        symptom = "## Symptom\n\n**Actual:** the export hangs.\n**Expected:** it finishes.\n\n"
        self.write_issue("api", "x", body=symptom + TRIGGER, **BUG)

        self.assertEqual(self.warnings(), [])

    def test_bug_without_expected_behaviour_warns(self):
        self.write_issue("api", "x", body="## Symptom\n\n- Observed: the export hangs.\n\n" + TRIGGER, **BUG)

        self.assertIn(NO_SYMPTOM, self.warnings())

    def test_bug_without_trigger_warns(self):
        self.write_issue("api", "x", body=SYMPTOM, **BUG)

        self.assertIn(NO_TRIGGER, self.warnings())

    def test_bug_needs_no_done_when(self):
        self.write_issue("api", "x", body=SYMPTOM + TRIGGER, **BUG)

        self.assertNotIn(NO_DONE_WHEN, self.warnings())

    def test_todo_with_empty_done_when_warns(self):
        self.write_dated("todos", "## Done when\n")

        self.assertIn(NO_DONE_WHEN, self.warnings())

    def test_epic_without_done_when_warns(self):
        self.write_dated("epics", "## Goal\n\nRelease 1.0.\n")

        self.assertIn(NO_DONE_WHEN, self.warnings())

    def test_epic_done_when_every_child_closed_warns(self):
        self.write_dated("epics", "## Done when\n\nEvery child is closed.\n")

        self.assertIn(CHILDREN_ONLY, self.warnings())

    def test_epic_done_when_all_issues_done_warns(self):
        self.write_dated("epics", "## Done when\n\nAll child issues are done\n")

        self.assertIn(CHILDREN_ONLY, self.warnings())

    def test_epic_done_when_every_child_filed_or_closed_warns(self):
        self.write_dated("epics", "## Done when\n\nEvery child is filed or closed.\n")

        self.assertIn(CHILDREN_ONLY, self.warnings())

    def test_epic_with_an_outcome_reports_nothing(self):
        self.write_dated("epics", "## Done when\n\n1.0 is tagged and every child is closed.\n")

        self.assertEqual(self.warnings(), [])


if __name__ == "__main__":
    unittest.main()
