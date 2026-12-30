"""One `issue` command group for every note: epics and drafts are issues, and `issue edit --plan` moves a note
between sections."""

import json
import unittest
from pathlib import Path

from muspel.model import parse_note
from tests.helpers import TASK_SCORE, CliTestCase

EPIC_SCORE = ("--score", "business_value=2", "--score", "risk_reduction=3")


class IssueCommandsTestCase(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def fails(self, *args):
        code, _, err = self.run_cli(*args)
        self.assertEqual(code, 2, err)
        return err

    def meta(self, path):
        return parse_note(Path(path).read_text())[0]

    def new(self, *args):
        return Path(self.ok("issue", "new", "-p", "api", *args).strip())


class GroupsTest(IssueCommandsTestCase):
    def test_epic_and_draft_groups_are_gone(self):
        for group in ("epic", "draft"):
            with self.subTest(group=group):
                self.assertIn(f"invalid choice: '{group}'", self.fails(group, "list"))

    def test_issue_move_is_gone(self):
        self.new("Gate", "--type", "task", *TASK_SCORE)

        self.assertIn("invalid choice: 'move'", self.fails("issue", "move", "api:1", "now"))


class NewEpicTest(IssueCommandsTestCase):
    def test_issue_new_epic_writes_an_epic_with_goal_and_done_when(self):
        path = self.new("Login rework", "--type", "epic", "--due", "2027-01-31", *EPIC_SCORE)

        meta = self.meta(path)
        self.assertEqual((meta["type"], meta["plan"], str(meta["due"])), ("epic", "", "2027-01-31"))
        self.assertIn("## Goal\n\n## Done when\n", path.read_text())

    def test_issue_new_epic_with_a_blocker_is_refused(self):
        self.new("Gate", "--type", "task", *TASK_SCORE)

        err = self.fails("issue", "new", "-p", "api", "Rework", "--type", "epic", "--blocked-by", "api:1")

        self.assertIn("an epic", err)


class EditPlanTest(IssueCommandsTestCase):
    def test_issue_edit_plan_moves_the_issue(self):
        path = self.new("Gate", "--type", "task", *TASK_SCORE)

        self.ok("issue", "edit", "api:1", "--plan", "now")

        self.assertEqual(self.meta(path)["plan"], "now")

    def test_issue_edit_plan_now_on_a_draft_is_refused(self):
        self.new("Idea")

        self.assertIn("a draft stays in the backlog", self.fails("issue", "edit", "api:1", "--plan", "now"))

    def test_issue_edit_plan_on_a_closed_issue_is_refused(self):
        self.new("Gate", "--type", "task", *TASK_SCORE)
        self.ok("issue", "close", "api:1")

        self.assertIn("reopen it first", self.fails("issue", "edit", "api:1", "--plan", "now"))

    def test_clearing_a_score_points_at_edit_plan(self):
        self.new("Gate", "--type", "task", *TASK_SCORE)
        self.ok("issue", "edit", "api:1", "--plan", "now")

        err = self.fails("issue", "edit", "api:1", "--score", "job_size=")

        self.assertIn("`muspel issue edit api:1 --plan backlog`", err)


class EditTypeTest(IssueCommandsTestCase):
    def test_issue_edit_type_on_a_draft_ranks_it_with_plan_and_score(self):
        path = self.new("Idea")

        self.ok("issue", "edit", "api:1", "--type", "task", "--plan", "next", *TASK_SCORE)

        meta = self.meta(path)
        self.assertEqual((meta["type"], meta["plan"]), ("task", "next"))

    def test_issue_edit_type_subtype_sets_both(self):
        path = self.new("Idea")

        self.ok("issue", "edit", "api:1", "--type", "investigation")

        self.assertEqual((self.meta(path)["type"], self.meta(path)["subtype"]), ("task", "investigation"))

    def test_issue_edit_type_bug_on_a_draft_without_evidence_is_refused(self):
        path = self.new("Idea")

        err = self.fails("issue", "edit", "api:1", "--type", "bug")

        self.assertIn("--evidence", err)
        self.assertFalse(self.meta(path)["type"])

    def test_issue_edit_type_bug_with_evidence_sets_it(self):
        path = self.new("Idea")

        self.ok("issue", "edit", "api:1", "--type", "bug", "--evidence", "static")

        self.assertEqual(self.meta(path)["evidence"], ["static"])

    def test_issue_new_bug_takes_evidence(self):
        path = self.new("It hangs", "--type", "bug", "--evidence", "observed,static")

        self.assertEqual(self.meta(path)["evidence"], ["observed", "static"])

    def test_issue_new_bug_without_evidence_is_refused_and_names_a_draft(self):
        err = self.fails("issue", "new", "It hangs", "--type", "bug", "-p", "api")

        self.assertIn("--evidence", err)
        self.assertIn("draft", err)
        self.assertFalse((self.root / "projects/api/issues/1-it-hangs.md").exists())

    def test_issue_new_evidence_on_a_task_is_refused(self):
        err = self.fails("issue", "new", "Tidy", "--type", "task", "--evidence", "static", "-p", "api")

        self.assertIn("evidence is for bugs only", err)

    def test_assumed_is_no_evidence_level(self):
        err = self.fails("issue", "new", "It hangs", "--type", "bug", "--evidence", "assumed", "-p", "api")

        self.assertIn("assumed", err)

    def test_issue_edit_type_epic_makes_the_issue_an_epic_in_place(self):
        path = self.new("Sensor bugs", "--type", "task", *TASK_SCORE)

        self.ok("issue", "edit", "api:1", "--type", "epic", *EPIC_SCORE)

        meta = self.meta(path)
        self.assertEqual(
            (meta["type"], meta["plan"], meta["score"]), ("epic", "", {"business_value": 2, "risk_reduction": 3})
        )

    def test_issue_edit_type_epic_json_lists_the_path(self):
        self.new("Idea")

        data = json.loads(self.ok("issue", "edit", "api:1", "--type", "epic", "--json"))

        self.assertTrue(data["path"].endswith("1-idea.md"))

    def test_issue_edit_type_on_an_epic_is_refused(self):
        self.new("Rework", "--type", "epic", *EPIC_SCORE)

        self.assertIn("an epic stays an epic", self.fails("issue", "edit", "api:1", "--type", "task"))


class EditEpicTest(IssueCommandsTestCase):
    def setUp(self):
        super().setUp()
        self.path = self.new("Rework", "--type", "epic", *EPIC_SCORE)

    def test_issue_edit_due_and_score_change_an_epic(self):
        self.ok("issue", "edit", "api:1", "--due", "2027-02-01", "--score", "business_value=5")

        meta = self.meta(self.path)
        self.assertEqual((str(meta["due"]), meta["score"]["business_value"]), ("2027-02-01", 5))

    def test_issue_edit_title_renames_an_epic(self):
        self.ok("forge")

        self.ok("issue", "edit", "api:epics:1", "--title", "Login rework")

        self.assertTrue(self.path.with_name("1-login-rework.md").exists())

    def test_issue_edit_plan_on_an_epic_is_refused(self):
        self.ok("forge")

        self.assertIn("an epic takes only", self.fails("issue", "edit", "api:1", "--plan", "now"))


class AnyNoteTest(IssueCommandsTestCase):
    def test_issue_show_takes_an_epic_and_a_draft_rank(self):
        epic = self.new("Rework", "--type", "epic", *EPIC_SCORE)
        draft = self.new("Idea")
        self.ok("forge")

        out = self.ok("issue", "show", "--path", "api:epics:1", "api:drafts:1")

        self.assertEqual(out.split(), [str(epic), str(draft)])

    def test_issue_close_on_an_epic_lists_its_open_children(self):
        self.new("Rework", "--type", "epic", *EPIC_SCORE)
        self.new("Child", "--type", "task", "--parent", "api:1", *TASK_SCORE)

        out = self.ok("issue", "close", "api:1")

        self.assertIn('api: "Child" is still open', out)

    def test_issue_close_on_a_draft_without_a_type_is_refused(self):
        path = self.new("Idea")

        err = self.fails("issue", "close", "api:1")

        self.assertIn("muspel issue edit api:1 --type", err)
        self.assertIn("--wontfix", err)
        self.assertEqual(self.meta(path)["status"], "open")

    def test_issue_close_on_a_draft_without_an_id_names_its_path(self):
        path = self.new("Idea")
        path.write_text(path.read_text().replace("id: 1\n", "id:\n"))

        err = self.fails("issue", "close", str(path))

        self.assertIn(f"muspel issue edit {path} --type", err)

    def test_issue_close_wontfix_closes_a_draft_without_a_type(self):
        path = self.new("Idea")

        self.ok("issue", "close", "api:1", "--wontfix")

        self.assertEqual(self.meta(path)["status"], "wontfix")

    def test_issue_close_closes_a_typed_draft_as_done(self):
        path = self.new("Idea", "--type", "task")

        self.ok("issue", "close", "api:1")

        self.assertEqual(self.meta(path)["status"], "done")

    def test_issue_reopen_takes_an_epic(self):
        path = self.new("Rework", "--type", "epic", *EPIC_SCORE)
        self.ok("issue", "close", "api:1")

        self.ok("issue", "reopen", "api:1")

        self.assertEqual(self.meta(path)["status"], "open")

    def test_issue_delete_takes_an_epic(self):
        path = self.new("Rework", "--type", "epic", *EPIC_SCORE)

        self.ok("issue", "delete", "api:1")

        self.assertFalse(path.exists())

    def test_issue_merge_takes_a_draft_into_an_epic(self):
        epic = self.new("Rework", "--type", "epic", *EPIC_SCORE)
        self.new("Idea")

        self.ok("issue", "merge", "api:2", "--into", "api:1")

        self.assertIn("## Merged from Idea", epic.read_text())


class ListTest(IssueCommandsTestCase):
    def setUp(self):
        super().setUp()
        self.new("Rework", "--type", "epic", *EPIC_SCORE)
        self.new("Child", "--type", "task", "--parent", "api:1", *TASK_SCORE)
        self.new("Idea")

    def test_issue_list_type_epic_lists_epics_with_progress(self):
        lines = self.ok("issue", "list", "--type", "epic").splitlines()

        self.assertEqual(lines[0].split(), ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE", "DONE"])
        self.assertIn("0/1", lines[1])

    def test_issue_list_type_epic_children_json_nests_the_children(self):
        data = json.loads(self.ok("issue", "list", "--type", "epic", "--children", "--json"))

        self.assertEqual([c["title"] for c in data["issues"][0]["children"]], ["Child"])

    def test_issue_list_type_epic_with_another_type_is_refused(self):
        self.assertIn("--type epic", self.fails("issue", "list", "--type", "epic", "--type", "bug"))

    def test_issue_list_children_without_type_epic_is_refused(self):
        self.assertIn("--children", self.fails("issue", "list", "--children"))

    def test_issue_list_status_draft_shows_dashes_for_what_a_draft_lacks(self):
        lines = self.ok("issue", "list", "--status", "draft").splitlines()

        self.assertNotIn("MISSING", lines[0].split())
        self.assertEqual(lines[1].split()[1], "-")

    def test_issue_list_type_epic_status_draft_lists_the_draft_epics(self):
        self.new("Unscored", "--type", "epic")

        data = json.loads(self.ok("issue", "list", "--type", "epic", "--status", "draft", "--json"))

        self.assertEqual([e["title"] for e in data["issues"]], ["Unscored"])

    def test_issue_list_leaves_out_epics(self):
        titles = [r["title"] for r in json.loads(self.ok("issue", "list", "--json"))["issues"]]

        self.assertEqual(sorted(titles), ["Child", "Idea"])


if __name__ == "__main__":
    unittest.main()
