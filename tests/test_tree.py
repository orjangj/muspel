import tempfile
import unittest
from pathlib import Path

from kestrel.tree import KestrelError, Tree, add_project, find_root, init_tree, read_user_root
from tests.helpers import TreeTestCase


class InitTreeTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.config_home = self.tmp / "config"

    def test_init_tree_empty_folder_creates_layout(self):
        root = self.tmp / "plans"

        init_tree(root, config_home=self.config_home)

        self.assertTrue((root / "kestrel.toml").is_file())
        self.assertTrue((root / "ROADMAP.md").is_file())
        self.assertTrue((root / "projects" / "shared" / "issues").is_dir())
        self.assertTrue((root / "projects" / "shared" / "ROADMAP.md").is_file())

    def test_init_tree_no_user_root_writes_user_config(self):
        root = self.tmp / "plans"

        init_tree(root, config_home=self.config_home)

        self.assertEqual(read_user_root(self.config_home), root.resolve())

    def test_init_tree_user_root_set_keeps_it(self):
        first, second = self.tmp / "a", self.tmp / "b"
        init_tree(first, config_home=self.config_home)

        init_tree(second, config_home=self.config_home)

        self.assertEqual(read_user_root(self.config_home), first.resolve())

    def test_init_tree_existing_tree_raises(self):
        root = self.tmp / "plans"
        init_tree(root, config_home=self.config_home)

        with self.assertRaises(KestrelError):
            init_tree(root, config_home=self.config_home)


class FindRootTest(TreeTestCase):
    def test_find_root_explicit_root_wins(self):
        other = self.tmp / "other"
        init_tree(other, config_home=self.config_home)

        found = find_root(
            cli_root=other, env={"KESTREL_ROOT": str(self.root)}, cwd=self.root, config_home=self.config_home
        )

        self.assertEqual(found, other.resolve())

    def test_find_root_env_beats_working_directory(self):
        other = self.tmp / "other"
        init_tree(other, config_home=self.config_home)

        found = find_root(env={"KESTREL_ROOT": str(other)}, cwd=self.root, config_home=self.config_home)

        self.assertEqual(found, other.resolve())

    def test_find_root_inside_tree_walks_up(self):
        found = find_root(env={}, cwd=self.root / "projects" / "shared" / "issues", config_home=self.config_home)

        self.assertEqual(found, self.root.resolve())

    def test_find_root_outside_tree_uses_user_config(self):
        found = find_root(env={}, cwd=self.tmp, config_home=self.config_home)

        self.assertEqual(found, self.root.resolve())

    def test_find_root_nothing_matches_raises(self):
        with self.assertRaises(KestrelError):
            find_root(env={}, cwd=self.tmp, config_home=self.tmp / "empty")

    def test_find_root_path_without_toml_raises(self):
        with self.assertRaises(KestrelError):
            find_root(cli_root=self.tmp, env={}, cwd=self.tmp, config_home=self.config_home)


class ConfigTest(TreeTestCase):
    def test_config_defaults_when_toml_is_empty(self):
        (self.root / "kestrel.toml").write_text("")

        config = Tree(self.root).config

        self.assertEqual(config.retention_days, 365)
        self.assertEqual(config.on_expiry, "drop")

    def test_config_reads_history_section(self):
        (self.root / "kestrel.toml").write_text('[history]\nretention_days = 30\non_expiry = "delete"\n')

        config = Tree(self.root).config

        self.assertEqual((config.retention_days, config.on_expiry), (30, "delete"))

    def test_config_capture_defaults_to_always(self):
        self.assertEqual(Tree(self.root).config.capture, "always")

    def test_config_reads_findings_capture(self):
        (self.root / "kestrel.toml").write_text('[findings]\ncapture = "ask"\n')

        self.assertEqual(Tree(self.root).config.capture, "ask")

    def test_config_bad_capture_raises(self):
        (self.root / "kestrel.toml").write_text('[findings]\ncapture = "sometimes"\n')

        with self.assertRaises(KestrelError):
            _ = Tree(self.root).config

    def test_config_bad_on_expiry_raises(self):
        (self.root / "kestrel.toml").write_text('[history]\non_expiry = "burn"\n')

        with self.assertRaises(KestrelError):
            _ = Tree(self.root).config


class AddProjectTest(TreeTestCase):
    def test_add_project_creates_folder_and_roadmap_frontmatter(self):
        add_project(self.tree, "api", "Backend API")

        self.assertIn("api", self.tree.projects())
        self.assertEqual(self.tree.project_meta("api")["description"], "Backend API")
        self.assertEqual(self.tree.project_meta("api")["repos"], [])

    def test_add_project_reserved_name_raises(self):
        with self.assertRaises(KestrelError):
            add_project(self.tree, "shared", "x")

    def test_add_project_existing_name_raises(self):
        add_project(self.tree, "api", "x")

        with self.assertRaises(KestrelError):
            add_project(self.tree, "api", "x")

    def test_add_project_invalid_names_raise(self):
        for name in ["Api", "my project", "-api", "_alba", "a/b", ""]:
            with self.subTest(name=name), self.assertRaises(KestrelError):
                add_project(self.tree, name, "x")

    def test_add_project_valid_names_pass(self):
        for name in ["a", "0x", "shop-1", "shop_2"]:
            with self.subTest(name=name):
                add_project(self.tree, name, "x")


class LoadIssuesTest(TreeTestCase):
    def test_issues_loads_notes_from_every_project(self):
        self.add("api")
        self.write_issue("api", "one")
        self.write_issue("shared", "two", projects=[])

        issues = self.tree.issues()

        self.assertEqual(sorted((i.project, i.path.stem) for i in issues), [("api", "one"), ("shared", "two")])

    def test_issues_skips_readme(self):
        self.add("api")
        (self.root / "projects" / "api" / "issues" / "README.md").write_text("# About\n")

        self.assertEqual(self.tree.issues(), [])

    def test_unmigrated_lists_notes_without_frontmatter(self):
        self.add("api")
        (self.root / "projects" / "api" / "issues" / "old.md").write_text("# Old\n")

        self.assertEqual([p.name for p in self.tree.unmigrated()], ["old.md"])


if __name__ == "__main__":
    unittest.main()
