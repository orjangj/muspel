"""`parent` and `blocked_by` hold refs like `api:3`; a relative path, as written before, still reads, and `forge`
rewrites it as a ref."""

import json
import unittest

from muspel.check import check_tree
from muspel.model import parse_note
from muspel.render import JSON_VERSION
from tests.helpers import TreeTestCase
from tests.test_cli import SCORED, TODAY, CliTestCase


def meta(path):
    return parse_note(path.read_text())[0]


class ReadRefsTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")

    def messages(self, level):
        return [f.message for f in check_tree(self.tree, today=TODAY) if f.level == level]

    def test_check_ref_fields_report_nothing(self):
        self.write_issue("api", "1-gate", id=1)
        self.write_issue("api", "2-epic", id=2, type="epic")
        self.write_issue("web", "1-x", id=1, parent="api:2", blocked_by=["api:1"])

        self.assertEqual(self.messages("error") + self.messages("warning"), [])

    def test_check_blocker_ref_to_no_note_is_error(self):
        self.write_issue("api", "1-x", id=1, blocked_by=["api:9"])

        self.assertTrue(any("api:9" in m for m in self.messages("error")))

    def test_check_parent_ref_to_no_note_is_error(self):
        self.write_issue("api", "1-x", id=1, parent="web:4")

        self.assertTrue(any("web:4" in m for m in self.messages("error")))

    def test_check_blocked_by_its_own_ref_is_error(self):
        self.write_issue("api", "1-x", id=1, blocked_by=["api:1"])

        self.assertTrue(any("itself" in m for m in self.messages("error")))

    def test_check_path_in_blocked_by_warns_with_the_ref_to_use(self):
        self.write_issue("api", "4-gate", id=4)
        self.write_issue("api", "5-x", id=5, blocked_by=["4-gate.md"])

        self.assertTrue(any("4-gate.md" in m and "api:4" in m for m in self.messages("warning")))

    def test_check_path_in_parent_warns_with_the_ref_to_use(self):
        self.write_issue("api", "4-epic", id=4, type="epic")
        self.write_issue("api", "5-x", id=5, parent="4-epic.md")

        self.assertTrue(any("4-epic.md" in m and "api:4" in m for m in self.messages("warning")))


class RefsCliTestCase(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.assertEqual(self.run_cli("project", "add", "web", "Frontend")[0], 0)
        self.gate = self.new("api", "Upgrade the driver")
        self.epic = self.root / self.ok("issue", "new", "-p", "api", "Faster checkout", "--type", "epic").strip()

    def new(self, project, title, *args):
        return self.root / self.ok("issue", "new", "-p", project, title, "--type", "task", *SCORED, *args).strip()

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out


class RefFieldsCliTest(RefsCliTestCase):
    def test_issue_new_stores_refs_in_the_same_project(self):
        path = self.new("api", "Retry webhooks", "--blocked-by", "api:1", "--parent", "api:2")

        self.assertEqual((meta(path)["blocked_by"], meta(path)["parent"]), (["api:1"], "api:2"))

    def test_issue_new_stores_the_ref_of_a_note_given_by_path(self):
        path = self.new("web", "Show the cart", "--blocked-by", str(self.gate))

        self.assertEqual(meta(path)["blocked_by"], ["api:1"])

    def test_issue_edit_stores_refs(self):
        path = self.new("web", "Show the cart")

        self.ok("issue", "edit", "web:1", "--blocked-by", "api:1", "--parent", str(self.epic))

        self.assertEqual((meta(path)["blocked_by"], meta(path)["parent"]), (["api:1"], "api:2"))

    def test_issue_edit_append_and_remove_take_refs(self):
        path = self.new("web", "Show the cart", "--blocked-by", "api:1")
        self.new("api", "Pin the client")

        self.ok("issue", "edit", "web:1", "--append", "--blocked-by", "api:3")
        self.ok("issue", "edit", "web:1", "--remove", "--blocked-by", "api:1")

        self.assertEqual(meta(path)["blocked_by"], ["api:3"])

    def test_retitle_leaves_refs_alone(self):
        path = self.new("web", "Show the cart", "--blocked-by", "api:1")

        self.ok("issue", "edit", "api:1", "--title", "Replace the driver")

        self.assertEqual(meta(path)["blocked_by"], ["api:1"])

    def test_transfer_rewrites_refs_to_the_moved_note(self):
        path = self.new("web", "Show the cart", "--blocked-by", "api:1")

        self.ok("issue", "transfer", "api:1", "web")

        self.assertEqual(meta(path)["blocked_by"], ["web:2"])

    def test_transfer_keeps_the_moved_notes_own_refs(self):
        self.new("web", "Show the cart")
        self.new("api", "Retry webhooks", "--blocked-by", "api:1", "--parent", "api:2")

        moved = self.root / self.ok("issue", "transfer", "api:3", "web").strip().split()[-1]

        self.assertEqual((meta(moved)["blocked_by"], meta(moved)["parent"]), (["api:1"], "api:2"))

    def test_transfer_of_an_epic_rewrites_its_childrens_parent(self):
        child = self.new("api", "Retry webhooks", "--parent", "api:2")

        self.ok("issue", "transfer", "api:2", "web")

        self.assertEqual(meta(child)["parent"], "web:1")

    def test_merge_repoints_refs_to_the_kept_note(self):
        self.new("api", "Swap the driver")
        path = self.new("web", "Show the cart", "--blocked-by", "api:3")

        self.ok("issue", "merge", "api:3", "--into", "api:1")

        self.assertEqual(meta(path)["blocked_by"], ["api:1"])

    def test_delete_refuses_while_a_ref_names_the_note(self):
        self.new("web", "Show the cart", "--blocked-by", "api:1")

        code, _, err = self.run_cli("issue", "delete", "api:1")

        self.assertEqual((code, "web" in err), (2, True))

    def test_json_rows_hold_refs(self):
        self.new("web", "Show the cart", "--blocked-by", "api:1", "--parent", "api:2")

        rows = json.loads(self.ok("issue", "list", "--json"))["issues"]
        row = next(r for r in rows if r["ref"] == "web:1")

        self.assertEqual((row["blocked_by"], row["parent"], row["open_blocker_refs"]), (["api:1"], "api:2", ["api:1"]))

    def test_json_version_is_9(self):
        self.assertEqual((JSON_VERSION, json.loads(self.ok("list", "--json"))["version"]), (9, 9))

    def test_roadmap_shows_the_blocker_and_parent_named_by_ref(self):
        self.new("web", "Show the cart", "--blocked-by", "api:1", "--parent", "api:2")
        self.ok("forge")

        roadmap = (self.root / "projects" / "web" / "ROADMAP.md").read_text()

        self.assertIn("[Upgrade the driver](../api/issues/1-upgrade-the-driver.md)", roadmap)
        self.assertIn("[Faster checkout](../api/issues/2-faster-checkout.md)", roadmap)


class ForgeMigrationTest(RefsCliTestCase):
    def legacy(self):
        """A web note whose fields name api's notes by path, as written before refs."""
        path = self.new("web", "Show the cart")
        text = path.read_text().replace("parent:\n", "parent: ../../api/issues/2-faster-checkout.md\n")
        path.write_text(text.replace("blocked_by: []", "blocked_by: [../../api/issues/1-upgrade-the-driver.md]"))
        return path

    def test_forge_rewrites_paths_as_refs(self):
        path = self.legacy()

        self.ok("forge")

        self.assertEqual((meta(path)["blocked_by"], meta(path)["parent"]), (["api:1"], "api:2"))

    def test_forge_check_writes_nothing_and_warns(self):
        path = self.legacy()
        before = path.read_text()

        out = self.run_cli("forge", "--check")[1]

        self.assertEqual(path.read_text(), before)
        self.assertIn("api:1", out)

    def test_forge_numbers_a_note_then_writes_its_ref(self):
        gate = self.root / "projects" / "api" / "issues" / "1-upgrade-the-driver.md"
        unnumbered = gate.with_name("hand-written.md")
        unnumbered.write_text(gate.read_text().replace("id: 1\n", ""))
        path = self.new("web", "Show the cart")
        path.write_text(path.read_text().replace("blocked_by: []", "blocked_by: [../../api/issues/hand-written.md]"))

        self.ok("forge")

        self.assertEqual(meta(path)["blocked_by"], ["api:3"])

    def test_paths_still_read(self):
        self.legacy()

        rows = json.loads(self.ok("issue", "list", "--json"))["issues"]
        row = next(r for r in rows if r["ref"] == "web:1")

        self.assertEqual(row["open_blocker_refs"], ["api:1"])


class RepairLinksTest(RefsCliTestCase):
    def link_to(self, target):
        path = self.new("web", "Show the cart")
        path.write_text(path.read_text() + f"\nSee [the driver]({target}#steps).\n")
        return path

    def test_forge_repairs_a_link_to_a_renamed_note(self):
        path = self.link_to("../../api/issues/1-old-name.md")

        out = self.ok("forge")

        self.assertIn("[the driver](../../api/issues/1-upgrade-the-driver.md#steps)", path.read_text())
        self.assertIn("1-old-name.md", out)

    def test_forge_json_lists_the_repaired_link(self):
        self.link_to("../../api/issues/1-old-name.md")

        data = json.loads(self.ok("forge", "--json"))

        self.assertEqual(
            data["repaired"],
            [
                {
                    "path": "projects/web/issues/1-show-the-cart.md",
                    "from": "../../api/issues/1-old-name.md",
                    "to": "../../api/issues/1-upgrade-the-driver.md",
                }
            ],
        )

    def test_forge_check_reports_the_repair_and_writes_nothing(self):
        path = self.link_to("../../api/issues/1-old-name.md")
        before = path.read_text()

        out = self.run_cli("forge", "--check")[1]

        self.assertEqual((path.read_text(), "would repair" in out), (before, True))

    def test_forge_leaves_a_link_with_several_matches(self):
        self.root.joinpath("projects", "api", "issues", "1-copy.md").write_text("# Copy\n")
        path = self.link_to("../../api/issues/1-old-name.md")
        before = path.read_text()

        self.ok("forge")

        self.assertEqual(path.read_text(), before)

    def test_forge_does_not_repair_a_link_to_the_note_that_holds_it(self):
        path = self.new("web", "Show the cart")
        path.write_text(path.read_text() + "\nSee [old](1-old-name.md).\n")
        before = path.read_text()

        self.ok("forge")

        self.assertEqual(path.read_text(), before)


if __name__ == "__main__":
    unittest.main()
