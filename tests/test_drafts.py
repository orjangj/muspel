"""Drafts: an open issue is a draft until it has a type and every score input its type takes. muspel derives the
status and never stores it; a draft stays in the backlog, listed under Drafts, until it is complete."""

import contextlib
import io
import json
import unittest

from muspel.cli import main
from muspel.model import FIELDS, parse_note
from tests.test_cli import TODAY, CliTestCase

FULL = ("--score", "business_value=5", "--score", "risk_reduction=3", "--score", "job_size=2")
NO_JOB_SIZE = ("--score", "business_value=5", "--score", "risk_reduction=3")


class DraftTestCase(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.project = self.root / "projects" / "api"

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def draft(self, title="Session timeout is never logged", body=""):
        path = self.project / "issues" / self.ok("issue", "new", "-p", "api", title).strip().rsplit("/", 1)[-1]
        if body:
            path.write_text(path.read_text() + body)
        return path

    def task(self, title="Upgrade driver", *extra):
        name = self.ok("issue", "new", "-p", "api", title, "--type", "task", *extra).strip().rsplit("/", 1)[-1]
        return self.project / "issues" / name

    def meta(self, path):
        return parse_note(path.read_text())[0]

    def roadmap(self):
        return (self.project / "ROADMAP.md").read_text()

    def section(self, title):
        text = self.roadmap()
        start = text.index(f"## {title}")
        end = text.find("\n## ", start + 1)
        return text[start : end if end != -1 else len(text)]

    def rows(self, *extra):
        return json.loads(self.ok("issue", "list", "--json", *extra))["issues"]

    def findings(self):
        self.run_cli("forge")
        return json.loads(self.run_cli("forge", "--check", "--json")[1])["findings"]


class DraftNewTest(DraftTestCase):
    def test_draft_new_writes_an_open_untyped_issue_in_the_backlog(self):
        path = self.draft()

        self.assertEqual(path, self.project / "issues" / "1-session-timeout-is-never-logged.md")
        meta = self.meta(path)
        self.assertEqual(list(meta), list(FIELDS))
        self.assertEqual((meta["type"], meta["status"], meta["plan"]), ("", "open", "backlog"))

    def test_issue_new_with_a_title_only_writes_a_draft(self):
        out = self.ok("issue", "new", "-p", "api", "Session timeout is never logged")

        self.assertEqual(self.meta(self.project / "issues" / out.strip().rsplit("/", 1)[-1])["type"], "")
        self.assertTrue(self.rows()[0]["draft"])

    def test_issue_new_with_a_type_and_no_score_is_a_draft(self):
        self.task()

        self.assertTrue(self.rows()[0]["draft"])

    def test_issue_new_with_a_partial_score_is_a_draft(self):
        self.task("Upgrade driver", *NO_JOB_SIZE)

        self.assertTrue(self.rows()[0]["draft"])

    def test_issue_new_with_a_type_and_full_score_is_not_a_draft(self):
        self.task("Upgrade driver", *FULL)

        self.assertFalse(self.rows()[0]["draft"])

    def test_new_takes_the_next_id_of_the_project(self):
        self.task()

        self.assertEqual(self.meta(self.draft())["id"], 2)

    def test_new_draft_has_no_findings(self):
        self.draft()

        self.assertEqual(self.findings(), [])


class DraftStatusTest(DraftTestCase):
    def test_issue_list_shows_draft_status(self):
        self.task()

        line = self.ok("issue", "list").splitlines()[1]

        self.assertIn("draft", line.split())

    def test_issue_list_status_draft_lists_only_drafts(self):
        self.task("Draft one")
        self.task("Ranked one", *FULL)

        self.assertEqual([r["title"] for r in self.rows("--status", "draft")], ["Draft one"])

    def test_issue_list_status_open_includes_drafts(self):
        self.task("Draft one")
        self.task("Ranked one", *FULL)

        self.assertEqual(len(self.rows("--status", "open")), 2)

    def test_issue_list_json_keeps_the_stored_open_status(self):
        self.task()

        self.assertEqual(self.rows()[0]["status"], "open")

    def test_issue_edit_that_completes_the_score_ranks_the_issue(self):
        path = self.task("Upgrade driver", *NO_JOB_SIZE)

        self.ok("issue", "edit", str(path), "--score", "job_size=2")
        self.ok("forge")

        self.assertEqual(self.meta(path)["status"], "open")
        self.assertIn("Upgrade driver", self.section("Backlog"))
        self.assertIn("## Drafts (0)", self.roadmap())

    def test_issue_edit_type_on_an_untyped_draft_sets_it(self):
        path = self.draft()

        self.ok("issue", "edit", str(path), "--type", "task", *FULL)

        self.assertEqual(self.meta(path)["type"], "task")
        self.assertFalse(self.rows()[0]["draft"])

    def test_unscored_epic_is_a_draft(self):
        self.ok("issue", "new", "Login rework", "--type", "epic", "-p", "api")
        self.ok("forge")

        self.assertTrue(json.loads(self.ok("issue", "list", "--type", "epic", "--json"))["issues"][0]["draft"])
        self.assertIn("Login rework", self.section("Drafts"))
        self.assertNotIn("## Epics", self.roadmap())


class DraftRoadmapTest(DraftTestCase):
    def test_roadmap_shows_drafts_first_with_their_count(self):
        self.draft()

        self.ok("forge")

        text = self.roadmap()
        self.assertLess(text.index("## Drafts (1)"), text.index("## Now"))
        self.assertIn("Session timeout is never logged", self.section("Drafts"))

    def test_roadmap_drafts_table_shows_type_and_what_is_missing(self):
        untyped = self.draft()
        partial = self.task("Upgrade driver", *NO_JOB_SIZE)

        self.ok("forge")

        section = self.section("Drafts")
        self.assertIn("| # | ID | Draft | Type | Missing | Created |", section)
        self.assertIn(f"(issues/{untyped.name}) |  | type, score | 2026-12-17 |", section)
        self.assertIn(f"(issues/{partial.name}) | task | job_size | 2026-12-17 |", section)

    def test_roadmap_backlog_leaves_drafts_out(self):
        self.task("Unscored task")

        self.ok("forge")

        self.assertNotIn("Unscored task", self.section("Backlog"))
        self.assertNotIn("| ? |", self.roadmap())

    def test_roadmap_lists_drafts_in_the_order_written(self):
        self.draft("Zeta, written first")
        self.draft("Alpha, written second")

        self.ok("forge")

        section = self.section("Drafts")
        self.assertLess(section.index("Zeta"), section.index("Alpha"))

    def test_global_roadmap_counts_drafts_apart_from_the_backlog(self):
        self.task()

        self.ok("forge")

        text = (self.root / "ROADMAP.md").read_text()
        self.assertIn("| Project | Drafts | Now | Next | Backlog | Description |", text)
        self.assertIn("| 1 | 0 | 0 | 0 | Backend API |", text)

    def test_project_list_counts_drafts_apart_from_the_backlog(self):
        self.task()

        row = json.loads(self.ok("project", "list", "--json"))["projects"][0]

        self.assertEqual((row["drafts"], row["backlog"]), (1, 0))

    def test_forge_reports_a_completed_draft_moving_to_the_backlog(self):
        path = self.task("Upgrade driver", *NO_JOB_SIZE)
        self.ok("forge")
        self.ok("issue", "edit", str(path), "--score", "job_size=2")

        out = self.ok("forge")

        self.assertIn('"Upgrade driver" drafts:1 -> backlog:1', out)

    def test_show_by_rank_ref_after_forge(self):
        path = self.draft()
        self.ok("forge")

        self.assertEqual(self.ok("issue", "show", "--path", "api:drafts:1").strip(), str(path))


class DraftPlanTest(DraftTestCase):
    def test_issue_move_to_now_on_a_draft_is_refused(self):
        path = self.task()

        code, _, err = self.run_cli("issue", "edit", str(path), "--plan", "now")

        self.assertEqual(code, 2)
        self.assertIn("a draft stays in the backlog", err)
        self.assertEqual(self.meta(path)["plan"], "backlog")

    def test_issue_edit_clearing_a_score_input_in_now_is_refused_with_a_hint(self):
        path = self.task("Upgrade driver", *FULL)
        self.ok("issue", "edit", str(path), "--plan", "now")

        code, _, err = self.run_cli("issue", "edit", str(path), "--score", "job_size=")

        self.assertEqual(code, 2)
        self.assertIn("clearing job_size makes this issue a draft, and a draft stays in the backlog", err)
        self.assertIn("muspel issue edit api:1 --plan backlog", err)
        self.assertEqual(self.meta(path)["score"]["job_size"], 2)

    def test_check_draft_planned_next_is_an_error(self):
        path = self.task()
        path.write_text(path.read_text().replace("plan: backlog", "plan: next"))

        messages = [f["message"] for f in self.findings()]

        self.assertTrue(any("a draft stays in the backlog" in m for m in messages), messages)


class DraftCheckTest(DraftTestCase):
    def test_typed_issue_without_score_gives_no_not_scored_warning(self):
        self.task()

        self.assertNotIn("not scored", [f["message"] for f in self.findings()])

    def test_closed_untyped_issue_is_an_error(self):
        path = self.draft()
        path.write_text(path.read_text().replace("status: open", "status: done"))

        messages = [f["message"] for f in self.findings()]

        self.assertTrue(any("a closed issue needs a type" in m for m in messages), messages)

    def test_untyped_issue_closed_as_wontfix_is_fine(self):
        path = self.draft()
        self.ok("issue", "close", str(path), "--wontfix")

        self.assertEqual([f for f in self.findings() if f["level"] == "error"], [])

    def test_issue_blocked_by_a_draft_warns(self):
        self.draft()
        self.task("Waits", "--blocked-by", "api:1")

        messages = [f["message"] for f in self.findings()]

        self.assertTrue(any("is a draft; give it a type and score" in m for m in messages), messages)

    def test_note_left_in_a_drafts_folder_is_an_error_naming_the_migration(self):
        folder = self.project / "drafts"
        folder.mkdir()
        (folder / "1-old.md").write_text("---\nid: 1\ncreated: 2026-12-17\n---\n\n# Old\n")

        messages = [f["message"] for f in self.findings()]

        self.assertTrue(any("scripts/migrate_realm.py" in m for m in messages), messages)


class DraftConvertTest(DraftTestCase):
    def test_convert_into_a_bug_edits_the_note_in_place(self):
        draft = self.draft(body="\nSeen while fixing login.\n")

        out = self.ok("issue", "edit", "api:1", "--type", "bug", "--evidence", "static")

        self.assertEqual(out.strip(), str(draft))
        meta = self.meta(draft)
        self.assertEqual(
            (meta["id"], meta["type"], meta["status"], meta["plan"], meta["evidence"]),
            (1, "bug", "open", "backlog", ["static"]),
        )
        self.assertIn("Seen while fixing login.", draft.read_text())

    def test_convert_with_plan_and_score(self):
        draft = self.draft()

        self.ok("issue", "edit", "api:1", "--type", "enhancement", "--plan", "next", *FULL)

        meta = self.meta(draft)
        self.assertEqual((meta["type"], meta["subtype"], meta["plan"]), ("feature", "enhancement", "next"))
        self.assertEqual(meta["score"]["business_value"], 5)

    def test_convert_with_plan_next_and_no_score_is_refused(self):
        draft = self.draft()

        code, _, err = self.run_cli("issue", "edit", "api:1", "--type", "task", "--plan", "next")

        self.assertEqual(code, 2)
        self.assertIn("a draft stays in the backlog", err)
        self.assertEqual(self.meta(draft)["type"], "")

    def test_convert_into_an_epic(self):
        draft = self.draft(body="\nA larger rework.\n")

        self.ok("issue", "edit", "api:1", "--type", "epic", "--due", "2027-02-01")

        meta = self.meta(draft)
        self.assertEqual((meta["type"], meta["plan"], str(meta["due"])), ("epic", "", "2027-02-01"))
        self.assertIn("A larger rework.", draft.read_text())

    def test_convert_into_an_epic_refuses_a_job_size(self):
        draft = self.draft()

        code, _, err = self.run_cli("issue", "edit", "api:1", "--type", "epic", "--score", "job_size=2")

        self.assertEqual(code, 2)
        self.assertIn("job_size", err)
        self.assertEqual(self.meta(draft)["type"], "")

    def test_convert_refuses_an_unknown_type(self):
        draft = self.draft()

        code, _, _ = self.run_cli("issue", "edit", "api:1", "--type", "story")

        self.assertEqual(code, 2)
        self.assertEqual(self.meta(draft)["type"], "")

    def test_convert_json_lists_the_note_written(self):
        draft = self.draft()

        data = json.loads(self.ok("issue", "edit", "api:1", "--type", "task", "--json"))

        self.assertEqual(data["removed"], [])
        self.assertTrue(data["path"].endswith("issues/1-session-timeout-is-never-logged.md"))
        self.assertIn(str(draft.resolve()), data["written"])


class DraftListTest(DraftTestCase):
    def test_draft_list_json_gives_the_draft_issues(self):
        self.draft()
        self.task("Ranked", *FULL)

        rows = json.loads(self.ok("issue", "list", "--status", "draft", "--json"))["issues"]

        self.assertEqual([(r["ref"], r["draft"]) for r in rows], [("api:1", True)])

    def test_muspel_list_json_has_drafts_among_the_issues(self):
        self.draft()

        data = json.loads(self.ok("list", "--json"))

        self.assertNotIn("drafts", data)
        self.assertEqual([(r["ref"], r["draft"]) for r in data["issues"]], [("api:1", True)])


class DraftDeleteMergeTest(DraftTestCase):
    def test_delete_removes_the_draft(self):
        draft = self.draft()

        self.ok("issue", "delete", "api:1")

        self.assertFalse(draft.exists())

    def test_merge_into_a_task_appends_the_text(self):
        self.draft(body="\nAlso seen on logout.\n")
        task = self.root / self.ok("issue", "new", "-p", "api", "Ask about sessions", "--type", "task").strip()

        self.ok("issue", "merge", "api:1", "--into", "api:2")

        self.assertIn("Also seen on logout.", task.read_text())


class DraftSessionStartTest(DraftTestCase):
    def test_session_start_counts_drafts_with_unscored_issues(self):
        checkout = self.tmp / "api"
        checkout.mkdir()
        self.ok("project", "link", "api", str(checkout))
        self.draft()
        self.task()
        self.ok("forge")

        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            main(
                ["hook", "session-start"],
                env=self.env,
                cwd=checkout,
                today=TODAY,
                stdin=io.StringIO(json.dumps({"cwd": str(checkout)})),
            )

        self.assertIn("Drafts: 2 to triage.", out.getvalue())


if __name__ == "__main__":
    unittest.main()
