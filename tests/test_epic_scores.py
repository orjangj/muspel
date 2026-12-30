"""An epic is scored by its cost of delay: business value, time criticality from its due date, and risk reduction."""

import json
import unittest

from muspel.check import check_tree
from muspel.tree import Tree
from tests.helpers import TODAY, EpicTestCase

TASK_SCORE = ("--score", "business_value=5", "--score", "risk_reduction=3")
DUE_IN_THREE_DAYS = "2026-12-20"  # fewer than 7 days from TODAY: time criticality 8


class EpicScoreTest(EpicTestCase):
    def errors(self, path):
        return [f.message for f in check_tree(Tree(self.root), TODAY) if f.path == path and f.level == "error"]

    def epic_rows(self, *extra):
        return json.loads(self.cli_ok("issue", "list", "--type", "epic", "--json", *extra))["issues"]

    def epic_order(self):
        section = self.section(self.roadmap(), "Epics")
        rows = [line for line in section.splitlines() if line.startswith("| ") and "[" in line]
        return [row.split("[")[1].split("]")[0] for row in rows]

    def test_epic_new_with_score_stores_both_inputs(self):
        path = self.epic("Login rework", *TASK_SCORE)

        self.assertEqual(self.meta(path)["score"], {"business_value": 5, "risk_reduction": 3})

    def test_epic_new_with_job_size_fails_and_writes_nothing(self):
        args = ("issue", "new", "Login rework", "--type", "epic", "-p", "api", *TASK_SCORE, "--score", "job_size=3")
        code, _, err = self.run_cli(*args)

        self.assertEqual(code, 2)
        self.assertIn("job_size", err)
        self.assertEqual(list((self.root / "projects" / "api" / "issues").glob("*.md")), [])

    def test_epic_new_with_one_input_is_a_draft(self):
        self.epic("Login rework", "--score", "business_value=5")

        row = self.epic_rows()[0]
        self.assertEqual((row["draft"], row["missing"]), (True, ["risk_reduction"]))

    def test_epic_edit_score_sets_inputs(self):
        path = self.epic("Login rework", scored=False)

        self.cli_ok("issue", "edit", str(path), *TASK_SCORE)

        self.assertEqual(self.meta(path)["score"], {"business_value": 5, "risk_reduction": 3})

    def test_epic_edit_score_with_empty_value_clears_it(self):
        path = self.epic("Login rework", *TASK_SCORE)

        self.cli_ok("issue", "edit", str(path), "--score", "business_value=", "--score", "risk_reduction=")

        self.assertEqual(self.meta(path)["score"], "")

    def test_check_scored_epic_has_no_errors(self):
        path = self.epic("Login rework", *TASK_SCORE)

        self.assertEqual(self.errors(path), [])

    def test_check_epic_with_job_size_is_error(self):
        path = self.epic("Login rework", *TASK_SCORE)
        text = path.read_text().replace("  risk_reduction: 3\n", "  risk_reduction: 3\n  job_size: 3\n")
        path.write_text(text)

        self.assertTrue(any("job_size" in e for e in self.errors(path)), self.errors(path))

    def test_epic_list_json_priority_is_cost_of_delay(self):
        self.epic("Login rework", *TASK_SCORE)

        self.assertEqual(self.epic_rows()[0]["priority"], 9)  # 5 + 1 + 3

    def test_epic_list_json_priority_is_a_float_like_an_issue_priority(self):
        self.epic("Login rework", *TASK_SCORE)

        self.assertIsInstance(self.epic_rows()[0]["priority"], float)

    def test_epic_list_json_priority_takes_time_criticality_from_due(self):
        self.epic("Login rework", *TASK_SCORE, "--due", DUE_IN_THREE_DAYS)

        self.assertEqual(self.epic_rows()[0]["priority"], 16)  # 5 + 8 + 3

    def test_epic_list_json_unscored_priority_is_null(self):
        self.epic("Login rework", scored=False)

        self.assertIsNone(self.epic_rows()[0]["priority"])

    def test_epic_list_text_shows_priority(self):
        self.epic("Login rework", *TASK_SCORE)

        out = self.cli_ok("issue", "list", "--type", "epic")

        self.assertIn("P", out.splitlines()[0].split())
        self.assertIn("9", out.splitlines()[1].split())

    def test_roadmap_epics_table_has_priority_column(self):
        epic = self.epic("Login rework", *TASK_SCORE, "--due", "2027-06-30")

        self.cli_ok("forge")

        section = self.section(self.roadmap(), "Epics")
        self.assertIn("| # | ID | Epic | P | Due | Done |", section)
        self.assertIn(f"| 1 | api:1 | [Login rework](issues/{epic.name}) | 9 | 2027-06-30 | 0/0 |", section)

    def test_roadmap_unscored_epic_is_a_draft_and_not_in_the_epics_table(self):
        self.epic("Login rework", scored=False)

        self.cli_ok("forge")

        self.assertIn("## Drafts (1)", self.roadmap())
        self.assertNotIn("## Epics", self.roadmap())

    def test_roadmap_epics_rank_by_priority_then_due_then_title(self):
        self.epic("Low", "--score", "business_value=1", "--score", "risk_reduction=1")
        self.epic("High late", *TASK_SCORE, "--due", "2027-06-30")
        self.epic("High soon", *TASK_SCORE, "--due", "2027-05-31")
        self.epic("High undated", *TASK_SCORE)

        self.cli_ok("forge")

        self.assertEqual(self.epic_order(), ["High soon", "High late", "High undated", "Low"])

    def test_child_priority_ignores_epic_score(self):
        epic = self.epic("Login rework", "--score", "business_value=20", "--score", "risk_reduction=20")
        score = ("--score", "business_value=3", "--score", "risk_reduction=1", "--score", "job_size=5")
        self.issue("Hash passwords", "--parent", str(epic), *score)

        rows = json.loads(self.cli_ok("issue", "list", "--json"))["issues"]

        self.assertEqual(rows[0]["priority"], 1)  # (3 + 1 + 1) / 5

    def test_draft_to_epic_keeps_score(self):
        draft = self.cli_ok("issue", "new", "Login rework", "-p", "api").strip()

        path = self.cli_ok("issue", "edit", draft, "--type", "epic", *TASK_SCORE).strip()

        self.assertEqual(self.meta(path)["score"], {"business_value": 5, "risk_reduction": 3})


if __name__ == "__main__":
    unittest.main()
