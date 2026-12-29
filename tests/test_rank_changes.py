import datetime
import json
import unittest

from muspel.render import generate
from tests.helpers import TreeTestCase
from tests.test_cli import SCORED, CliTestCase

TODAY = datetime.date(2026, 12, 17)


class RankChangesTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def moves(self):
        return [m.format() for m in generate(self.tree, today=TODAY).moves]

    def issue(self, slug, priority, **meta):
        """priority 3-10 through business_value, with the other inputs 1: priority = business_value + 2."""
        inputs = {"business_value": priority - 2, "risk_reduction": 1, "job_size": 1}
        return self.write_issue("api", slug, title=slug.title(), **inputs, **meta)

    def test_roadmap_without_generated_block_reports_no_moves(self):
        roadmap = self.root / "projects" / "api" / "ROADMAP.md"
        roadmap.write_text("# api roadmap\n")
        self.issue("a", 5)

        self.assertEqual(self.moves(), [])

    def test_first_issue_in_empty_block_reports_new(self):
        self.issue("a", 5)

        self.assertEqual(self.moves(), ['api: "A" new -> now:1'])

    def test_generate_without_changes_reports_no_moves(self):
        self.issue("a", 5)
        self.moves()

        self.assertEqual(self.moves(), [])

    def test_new_issue_reports_new(self):
        self.issue("a", 5)
        self.moves()
        self.issue("b", 3)

        self.assertEqual(self.moves(), ['api: "B" new -> now:2'])

    def test_closed_issue_reports_its_status(self):
        self.issue("a", 5)
        path = self.issue("b", 3)
        self.moves()
        path.write_text(path.read_text().replace("status: open", "status: done"))

        self.assertEqual(self.moves(), ['api: "B" now:2 -> done'])

    def test_deleted_note_reports_removed(self):
        self.issue("a", 5)
        path = self.issue("b", 3)
        self.moves()
        path.unlink()

        self.assertEqual(self.moves(), ['api: "B" now:2 -> removed'])

    def test_plan_change_reports_section_move(self):
        self.issue("a", 5)
        path = self.issue("b", 3, plan="backlog")
        self.moves()
        path.write_text(path.read_text().replace("plan: backlog", "plan: now"))

        self.assertEqual(self.moves(), ['api: "B" backlog:1 -> now:2'])

    def test_reorder_reports_only_the_issue_that_jumped(self):
        self.issue("a", 9)
        self.issue("b", 7)
        path = self.issue("c", 5)
        self.moves()
        path.write_text(path.read_text().replace("business_value: 3", "business_value: 8"))

        self.assertEqual(self.moves(), ['api: "C" now:3 -> now:1'])

    def test_new_issue_at_top_does_not_report_shifted_rows(self):
        self.issue("a", 5)
        self.issue("b", 3)
        self.moves()
        self.issue("c", 9)

        self.assertEqual(self.moves(), ['api: "C" new -> now:1'])

    def test_check_reports_moves_without_writing(self):
        self.issue("a", 5)
        self.moves()
        self.issue("b", 3)

        result = generate(self.tree, today=TODAY, check=True)

        self.assertEqual([m.format() for m in result.moves], ['api: "B" new -> now:2'])
        self.assertEqual(
            [m.format() for m in generate(self.tree, today=TODAY, check=True).moves], [m.format() for m in result.moves]
        )


class GenerateCliMovesTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.run_cli("issue", "new", "First", "--type", "task", "-p", "api", *SCORED)
        self.run_cli("forge")

    def test_generate_prints_moves_after_updated_files(self):
        self.run_cli("issue", "new", "Second", "--type", "task", "-p", "api", *SCORED)

        _, out, _ = self.run_cli("forge")

        self.assertEqual(
            out.splitlines(),
            [
                "update projects/api/ROADMAP.md",
                "update ROADMAP.md",
                'api: "Second" new -> backlog:2',
                "2 issues, 0 errors, 2 warnings",
            ],
        )

    def test_generate_json_lists_files_and_moves(self):
        self.run_cli("issue", "new", "Second", "--type", "task", "-p", "api", *SCORED)

        _, out, _ = self.run_cli("forge", "--json")

        data = json.loads(out)
        self.assertEqual(data["changed"], ["projects/api/ROADMAP.md", "ROADMAP.md"])
        self.assertEqual(
            data["moves"],
            [
                {
                    "project": "api",
                    "title": "Second",
                    "path": "projects/api/issues/2-second.md",
                    "from": "new",
                    "to": "backlog:2",
                }
            ],
        )

    def test_merge_reports_the_merged_note_removed_and_no_move_for_the_kept_one(self):
        self.run_cli(
            "issue",
            "new",
            "Second",
            "--type",
            "task",
            "-p",
            "api",
            "--score",
            "business_value=1",
            "--score",
            "risk_reduction=1",
            "--score",
            "job_size=2",
        )
        self.run_cli("forge")
        self.run_cli("issue", "merge", "api:2", "--into", "api:1")

        _, out, _ = self.run_cli("forge")

        moves = [line for line in out.splitlines() if line.startswith("api:")]
        self.assertEqual(moves, ['api: "Second" backlog:2 -> removed'])

    def test_merge_leaves_generated_roadmaps_to_forge(self):
        self.run_cli("issue", "new", "Second", "--type", "task", "-p", "api", *SCORED)
        self.run_cli("forge")

        _, out, _ = self.run_cli("issue", "merge", "api:2", "--into", "api:1", "--json")

        self.assertNotIn(str(self.root / "projects" / "api" / "ROADMAP.md"), json.loads(out)["written"])

    def test_retitle_reports_no_move_for_a_note_that_kept_its_rank(self):
        self.run_cli("issue", "edit", "api:1", "--title", "First renamed")

        _, out, _ = self.run_cli("forge")

        self.assertEqual([line for line in out.splitlines() if line.startswith("api:")], [])

    def test_transfer_reports_the_note_leaving_one_project_and_joining_another(self):
        self.run_cli("project", "add", "web", "Web")
        self.run_cli("forge")
        self.run_cli("issue", "transfer", "api:1", "web")

        _, out, _ = self.run_cli("forge")

        moves = [line for line in out.splitlines() if line.startswith(("api:", "web:"))]
        self.assertEqual(moves, ['api: "First" backlog:1 -> removed', 'web: "First" new -> backlog:1'])


if __name__ == "__main__":
    unittest.main()
