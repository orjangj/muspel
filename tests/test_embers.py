"""Embers: ideas, findings and unknowns written down to triage later, then ignited into an issue or epic."""

import contextlib
import io
import json
import unittest

from muspel.cli import main
from muspel.model import parse_note
from tests.test_cli import TODAY, CliTestCase


class EmberTestCase(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.project = self.root / "projects" / "api"

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def ember(self, title="Session timeout is never logged", body=""):
        path = self.project / "embers" / self.ok("ember", "new", "-p", "api", title).strip().rsplit("/", 1)[-1]
        if body:
            path.write_text(path.read_text() + body)
        return path

    def meta(self, path):
        return parse_note(path.read_text())[0]

    def roadmap(self):
        return (self.project / "ROADMAP.md").read_text()


class EmberNewTest(EmberTestCase):
    def test_new_writes_an_ember_with_id_and_created_only(self):
        path = self.ember()

        self.assertEqual(path, self.project / "embers" / "1-session-timeout-is-never-logged.md")
        self.assertEqual(self.meta(path), {"id": 1, "created": TODAY.isoformat()})
        self.assertIn("# Session timeout is never logged", path.read_text())

    def test_new_takes_the_next_id_of_the_project(self):
        self.ok("issue", "new", "-p", "api", "task", "Upgrade driver")

        self.assertEqual(self.meta(self.ember())["id"], 2)

    def test_new_ember_is_not_a_warning(self):
        self.ember()
        self.ok("forge")

        data = json.loads(self.run_cli("forge", "--check", "--json")[1])

        self.assertEqual(data["findings"], [])


class EmberListTest(EmberTestCase):
    def test_list_json_gives_ref_title_and_created(self):
        self.ember()

        rows = json.loads(self.ok("ember", "list", "--json"))["embers"]

        self.assertEqual(
            (rows[0]["ref"], rows[0]["title"], rows[0]["created"]),
            ("api:1", "Session timeout is never logged", "2026-12-17"),
        )

    def test_show_by_rank_ref_after_forge(self):
        path = self.ember()
        self.ok("forge")

        self.assertEqual(self.ok("ember", "show", "--path", "api:embers:1").strip(), str(path))

    def test_muspel_list_shows_embers(self):
        self.ember()

        data = json.loads(self.ok("list", "--json"))

        self.assertEqual([r["ref"] for r in data["embers"]], ["api:1"])


class EmberRoadmapTest(EmberTestCase):
    def test_roadmap_shows_embers_first_with_their_count(self):
        self.ember()

        self.ok("forge")

        text = self.roadmap()
        self.assertLess(text.index("## Embers (1)"), text.index("## Now"))
        self.assertIn("Session timeout is never logged", text.split("## Now")[0])

    def test_roadmap_lists_embers_in_the_order_written(self):
        self.ember("Zeta, written first")
        self.ember("Alpha, written second")

        self.ok("forge")

        embers = self.roadmap().split("## Now")[0]
        self.assertLess(embers.index("Zeta"), embers.index("Alpha"))

    def test_global_roadmap_counts_embers(self):
        self.ember()

        self.ok("forge")

        text = (self.root / "ROADMAP.md").read_text()
        self.assertIn("| Project | Embers | Now | Next | Backlog | Description |", text)
        self.assertIn("| 1 | 0 | 0 | 0 | Backend API |", text)

    def test_project_list_counts_embers(self):
        self.ember()

        rows = json.loads(self.ok("project", "list", "--json"))["projects"]

        self.assertEqual(rows[0]["embers"], 1)


class EmberIgniteTest(EmberTestCase):
    def test_ignite_into_a_bug_keeps_id_body_and_created(self):
        ember = self.ember(body="\nSeen while fixing login.\n")

        out = self.ok("ember", "ignite", "api:1", "bug")

        issue = self.project / "issues" / "1-session-timeout-is-never-logged.md"
        self.assertEqual(out.strip(), str(issue))
        self.assertFalse(ember.exists())
        meta = self.meta(issue)
        self.assertEqual(
            (meta["id"], meta["type"], meta["status"], meta["plan"], meta["evidence"]),
            (1, "bug", "open", "backlog", ["assumed"]),
        )
        self.assertIn("Seen while fixing login.", issue.read_text())

    def test_ignite_with_plan_and_score(self):
        self.ember()

        self.ok(
            "ember", "ignite", "api:1", "enhancement", "--plan", "next",
            "--score", "business_value=5", "--score", "risk_reduction=3", "--score", "job_size=2",
        )  # fmt: skip

        meta = self.meta(self.project / "issues" / "1-session-timeout-is-never-logged.md")
        self.assertEqual((meta["type"], meta["subtype"], meta["plan"]), ("feature", "enhancement", "next"))
        self.assertEqual(meta["score"]["business_value"], 5)

    def test_ignite_into_an_epic(self):
        self.ember(body="\nA larger rework.\n")

        self.ok("ember", "ignite", "api:1", "epic", "--due", "2027-02-01")

        epic = self.project / "epics" / "1-session-timeout-is-never-logged.md"
        meta = self.meta(epic)
        self.assertEqual((meta["id"], meta["status"], str(meta["due"])), (1, "open", "2027-02-01"))
        self.assertIn("A larger rework.", epic.read_text())

    def test_ignite_into_an_epic_refuses_a_score(self):
        ember = self.ember()

        code, _, err = self.run_cli("ember", "ignite", "api:1", "epic", "--score", "job_size=2")

        self.assertEqual(code, 2)
        self.assertIn("epic", err)
        self.assertTrue(ember.exists())

    def test_ignite_refuses_an_unknown_type(self):
        ember = self.ember()

        code, _, _ = self.run_cli("ember", "ignite", "api:1", "story")

        self.assertEqual(code, 2)
        self.assertTrue(ember.exists())

    def test_ignite_repoints_links_to_the_ember(self):
        self.ember()
        other = self.project / "issues" / self.ok("issue", "new", "-p", "api", "task", "Other").strip().rsplit("/")[-1]
        other.write_text(other.read_text() + "\nSee [the ember](../embers/1-session-timeout-is-never-logged.md).\n")

        self.ok("ember", "ignite", "api:1", "task")

        self.assertIn("](1-session-timeout-is-never-logged.md)", other.read_text())

    def test_ignite_leaves_next_id_alone(self):
        self.ember()
        self.ok("issue", "new", "-p", "api", "task", "Other")

        self.ok("ember", "ignite", "api:1", "task")

        self.assertEqual(self.meta(self.ember("Third"))["id"], 3)

    def test_ignite_json_lists_written_and_removed(self):
        ember = self.ember()

        data = json.loads(self.ok("ember", "ignite", "api:1", "task", "--json"))

        self.assertIn(str(ember.resolve()), data["removed"])
        self.assertTrue(data["path"].endswith("issues/1-session-timeout-is-never-logged.md"))


class EmberDeleteMergeTest(EmberTestCase):
    def test_delete_removes_the_ember(self):
        ember = self.ember()

        self.ok("ember", "delete", "api:1")

        self.assertFalse(ember.exists())

    def test_merge_into_an_issue_appends_the_text(self):
        self.ember(body="\nAlso seen on logout.\n")
        issue = (
            self.project
            / "issues"
            / self.ok("issue", "new", "-p", "api", "task", "Log sessions").strip().rsplit("/")[-1]
        )

        self.ok("ember", "merge", "api:1", "--into", "api:2")

        self.assertIn("## Merged from Session timeout is never logged", issue.read_text())
        self.assertIn("Also seen on logout.", issue.read_text())


class EmberCheckTest(EmberTestCase):
    def findings(self):
        self.run_cli("forge")
        return json.loads(self.run_cli("forge", "--check", "--json")[1])["findings"]

    def test_unknown_key_is_an_error(self):
        ember = self.ember()
        ember.write_text(ember.read_text().replace("created:", "plan: now\ncreated:"))

        self.assertIn("unknown key 'plan'", next(f["message"] for f in self.findings()))

    def test_issue_blocked_by_an_ember_warns(self):
        self.ember()
        self.ok("issue", "new", "-p", "api", "task", "Waits", "--blocked-by", "api:1")

        messages = [f["message"] for f in self.findings()]

        self.assertTrue(any("is an ember; ignite it" in m for m in messages), messages)

    def test_issue_with_an_ember_as_parent_is_an_error(self):
        self.ember()
        issue = self.project / "issues" / self.ok("issue", "new", "-p", "api", "task", "Child").strip().rsplit("/")[-1]
        issue.write_text(
            issue.read_text().replace("parent:\n", "parent: ../embers/1-session-timeout-is-never-logged.md\n")
        )

        messages = [f["message"] for f in self.findings()]

        self.assertTrue(any("is not an epic note" in m for m in messages), messages)

    def test_forge_numbers_an_ember_written_by_hand(self):
        folder = self.project / "embers"
        folder.mkdir()
        (folder / "by-hand.md").write_text("---\ncreated: 2026-12-17\n---\n\n# By hand\n")

        self.ok("forge")

        self.assertTrue((folder / "1-by-hand.md").is_file())


class EmberSessionStartTest(EmberTestCase):
    def test_session_start_counts_embers(self):
        checkout = self.tmp / "api"
        checkout.mkdir()
        self.ok("project", "link", "api", str(checkout))
        self.ember()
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

        self.assertIn("Embers: 1 to triage.", out.getvalue())


if __name__ == "__main__":
    unittest.main()
