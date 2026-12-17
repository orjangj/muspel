import datetime
import json
import subprocess
import unittest

from kestrel.model import parse_note
from kestrel.ops import link_repo, list_json, new_issue, parse_github_remote, prune, which_project
from kestrel.render import generate
from kestrel.tree import KestrelError
from tests.helpers import TreeTestCase

TODAY = datetime.date(2026, 12, 17)


class ParseGithubRemoteTest(unittest.TestCase):
    def test_parse_github_remote_known_forms_return_owner_name(self):
        for url in [
            "git@github.com:acme/api.git",
            "https://github.com/acme/api",
            "https://github.com/acme/api.git",
            "ssh://git@github.com/acme/api.git",
        ]:
            with self.subTest(url=url):
                self.assertEqual(parse_github_remote(url), "acme/api")

    def test_parse_github_remote_other_host_raises(self):
        with self.assertRaises(KestrelError):
            parse_github_remote("git@gitlab.com:acme/api.git")


class RepoTestCase(TreeTestCase):
    def make_checkout(self, name, remote):
        path = self.tmp / name
        path.mkdir()
        subprocess.run(["git", "init", "-q", str(path)], check=True)
        subprocess.run(["git", "-C", str(path), "remote", "add", "origin", remote], check=True)
        return path


class LinkAndWhichTest(RepoTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.checkout = self.make_checkout("api-checkout", "git@github.com:acme/api.git")

    def test_link_repo_stores_owner_name_in_roadmap(self):
        link_repo(self.tree, "api", self.checkout)

        self.assertEqual(self.tree.project_meta("api")["repos"], ["acme/api"])

    def test_link_repo_keeps_roadmap_body(self):
        roadmap = self.root / "projects" / "api" / "ROADMAP.md"
        roadmap.write_text(roadmap.read_text() + "\nHand text.\n")

        link_repo(self.tree, "api", self.checkout)

        self.assertIn("Hand text.", roadmap.read_text())

    def test_link_repo_twice_is_idempotent(self):
        link_repo(self.tree, "api", self.checkout)
        link_repo(self.tree, "api", self.checkout)

        self.assertEqual(self.tree.project_meta("api")["repos"], ["acme/api"])

    def test_link_repo_owned_by_other_project_raises(self):
        self.add("web")
        link_repo(self.tree, "web", self.checkout)

        with self.assertRaises(KestrelError):
            link_repo(self.tree, "api", self.checkout)

    def test_which_project_inside_linked_checkout_returns_project(self):
        link_repo(self.tree, "api", self.checkout)
        sub = self.checkout / "src"
        sub.mkdir()

        self.assertEqual(which_project(self.tree, sub), "api")

    def test_which_project_unlinked_checkout_returns_none(self):
        self.assertIsNone(which_project(self.tree, self.checkout))

    def test_which_project_outside_git_returns_none(self):
        self.assertIsNone(which_project(self.tree, self.tmp))


class NewIssueTest(RepoTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def new(self, *args, **kwargs):
        path = new_issue(self.tree, *args, today=TODAY, **kwargs)
        meta, title, body = parse_note(path.read_text())
        return path, meta, title, body

    def test_new_issue_writes_open_unscored_backlog_note(self):
        path, meta, title, _ = self.new("api", "task", "Upgrade the driver")

        self.assertEqual(path.name, "upgrade-the-driver.md")
        self.assertEqual(title, "Upgrade the driver")
        self.assertEqual(
            (meta["status"], meta["plan"], meta["since"], meta["created"]),
            ("open", "backlog", "2026-12-17", "2026-12-17"),
        )
        self.assertEqual(meta["complexity"], "")

    def test_new_issue_subtype_word_sets_type_and_subtype(self):
        _, meta, _, _ = self.new("api", "investigation", "Why")

        self.assertEqual((meta["type"], meta["subtype"]), ("task", "investigation"))

    def test_new_issue_bug_starts_assumed_with_bug_sections(self):
        _, meta, _, body = self.new("api", "bug", "It hangs")

        self.assertEqual(meta["evidence"], ["assumed"])
        self.assertIn("## Mechanism", body)

    def test_new_issue_shared_lists_no_projects(self):
        _, meta, _, _ = self.new("shared", "task", "Both")

        self.assertEqual(meta["projects"], [])

    def test_new_issue_same_title_gets_suffix(self):
        self.new("api", "task", "Same")

        path, _, _, _ = self.new("api", "task", "Same")

        self.assertEqual(path.name, "same-2.md")

    def test_new_issue_unknown_type_raises(self):
        with self.assertRaises(KestrelError):
            self.new("api", "story", "x")

    def test_new_issue_unknown_project_raises(self):
        with self.assertRaises(KestrelError):
            self.new("ghost", "task", "x")

    def test_new_issue_explicit_template_wins(self):
        template = self.tmp / "t.md"
        template.write_text("## Mine\n")

        _, _, _, body = self.new("api", "task", "x", template=template)

        self.assertIn("## Mine", body)

    def test_new_issue_repo_template_beats_toml_template(self):
        checkout = self.make_checkout("api-checkout", "git@github.com:acme/api.git")
        link_repo(self.tree, "api", checkout)
        (checkout / ".github" / "ISSUE_TEMPLATE").mkdir(parents=True)
        (checkout / ".github" / "ISSUE_TEMPLATE" / "bug_report.md").write_text(
            "---\nname: Bug report\n---\n## From repo\n"
        )
        (self.root / "kestrel.toml").write_text('[templates]\nbug = "bug.md"\n')
        (self.root / "bug.md").write_text("## From toml\n")
        self.tree._config = None

        _, _, _, body = self.new("api", "bug", "x", cwd=checkout)

        self.assertIn("## From repo", body)
        self.assertNotIn("name: Bug report", body)

    def test_new_issue_toml_template_beats_builtin(self):
        (self.root / "kestrel.toml").write_text('[templates]\ntask = "task.md"\n')
        (self.root / "task.md").write_text("## From toml\n")
        self.tree._config = None

        _, _, _, body = self.new("api", "task", "x")

        self.assertIn("## From toml", body)

    def test_new_issue_passes_check(self):
        from kestrel.check import check_tree

        self.new("api", "maintenance", "x")

        errors = [f for f in check_tree(self.tree, today=TODAY) if f.level == "error"]

        self.assertEqual(errors, [])


class PruneTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.old = self.write_issue("api", "old", status="done", since="2025-01-01")
        self.linker = self.write_issue("api", "linker", body="See [old](old.md).\n")

    def test_prune_dry_run_lists_without_deleting(self):
        result = prune(self.tree, today=TODAY, dry_run=True)

        self.assertEqual([r.path for r in result], [self.old])
        self.assertTrue(self.old.exists())

    def test_prune_deletes_expired_and_reports_linkers(self):
        result = prune(self.tree, today=TODAY)

        self.assertFalse(self.old.exists())
        self.assertEqual(result[0].linked_from, [self.linker])

    def test_prune_keeps_open_and_recent_notes(self):
        recent = self.write_issue("api", "recent", status="done", since="2026-12-01")

        prune(self.tree, today=TODAY)

        self.assertTrue(recent.exists())
        self.assertTrue(self.linker.exists())


class ListJsonTest(TreeTestCase):
    def test_list_json_filters_and_versions(self):
        self.add("api")
        self.write_issue("api", "a", plan="now")
        self.write_issue("api", "b", plan="next")
        generate(self.tree, today=TODAY)

        data = json.loads(list_json(self.tree, plan="now"))

        self.assertEqual(data["version"], 1)
        self.assertEqual([i["path"] for i in data["issues"]], ["projects/api/issues/a.md"])
        self.assertEqual(data["issues"][0]["priority"], 2)


if __name__ == "__main__":
    unittest.main()


class SetFieldsTest(TreeTestCase):
    def test_set_fields_changes_values_and_keeps_order_and_body(self):
        from kestrel.ops import set_fields

        self.add("api")
        path = self.write_issue("api", "x", body="Body stays.\n")

        set_fields(path, {"status": "done", "plan": "next"})

        meta, _, body = parse_note(path.read_text())
        self.assertEqual((meta["status"], meta["plan"]), ("done", "next"))
        self.assertEqual(list(meta)[:3], ["type", "subtype", "status"])
        self.assertIn("Body stays.", body)

    def test_set_fields_missing_key_is_added(self):
        from kestrel.ops import set_fields

        self.add("api")
        path = self.write_issue("api", "x", plan=None)

        set_fields(path, {"plan": "now"})

        self.assertEqual(parse_note(path.read_text())[0]["plan"], "now")
