import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from milepost.tree import (
    MilepostError,
    Tree,
    add_project,
    add_tree,
    init_tree,
    locate,
    parse_repos,
    read_user_config,
    remove_path_link,
    remove_tree,
    set_default,
    set_path_link,
    tilde,
    user_config_path,
)
from tests.helpers import TreeTestCase


class RegistryTestCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.config_home = self.tmp / "config"

    def make(self, name):
        return init_tree(self.tmp / name, config_home=self.config_home)

    def config(self):
        return read_user_config(self.config_home)


class InitTreeTest(RegistryTestCase):
    def test_init_tree_empty_folder_creates_layout(self):
        root = self.make("notes")

        self.assertTrue((root / "milepost.toml").is_file())
        self.assertTrue((root / "ROADMAP.md").is_file())
        self.assertTrue((root / "projects" / "shared" / "issues").is_dir())
        self.assertTrue((root / "projects" / "shared" / "ROADMAP.md").is_file())

    def test_init_tree_first_tree_becomes_default(self):
        root = self.make("notes")

        self.assertEqual((self.config().trees, self.config().default), ([root], root))

    def test_init_tree_second_tree_is_appended_and_default_kept(self):
        first, second = self.make("a"), self.make("b")

        self.assertEqual((self.config().trees, self.config().default), ([first, second], first))

    def test_init_tree_no_default_set_new_tree_becomes_default(self):
        self.make("a")
        set_default(None, config_home=self.config_home)

        second = self.make("b")

        self.assertEqual(self.config().default, second)

    def test_init_tree_existing_tree_raises(self):
        self.make("notes")

        with self.assertRaises(MilepostError):
            self.make("notes")


class RegistryTest(RegistryTestCase):
    def test_add_tree_existing_unlisted_tree_is_listed(self):
        root = self.make("notes")
        remove_tree(root, config_home=self.config_home)

        add_tree(root, config_home=self.config_home)

        self.assertEqual(self.config().trees, [root])

    def test_add_tree_twice_lists_once(self):
        root = self.make("notes")

        add_tree(root, config_home=self.config_home)

        self.assertEqual(self.config().trees, [root])

    def test_add_tree_folder_without_toml_raises(self):
        (self.tmp / "plain").mkdir()

        with self.assertRaises(MilepostError):
            add_tree(self.tmp / "plain", config_home=self.config_home)

    def test_remove_tree_unlists_and_keeps_files(self):
        root = self.make("notes")

        remove_tree(root, config_home=self.config_home)

        self.assertEqual(self.config().trees, [])
        self.assertTrue((root / "milepost.toml").is_file())

    def test_remove_tree_default_does_not_promote_another_tree(self):
        root = self.make("notes")
        self.make("other")

        remove_tree(root, config_home=self.config_home)

        self.assertIsNone(self.config().default)

    def test_remove_tree_default_also_clears_default(self):
        root = self.make("notes")
        set_default(root, config_home=self.config_home)

        remove_tree(root, config_home=self.config_home)

        self.assertIsNone(self.config().default)

    def test_remove_tree_unlisted_raises(self):
        with self.assertRaises(MilepostError):
            remove_tree(self.tmp / "ghost", config_home=self.config_home)

    def test_set_default_unlisted_tree_lists_it(self):
        root = self.make("notes")
        remove_tree(root, config_home=self.config_home)

        set_default(root, config_home=self.config_home)

        self.assertEqual((self.config().trees, self.config().default), ([root], root))

    def test_set_default_none_unsets(self):
        root = self.make("notes")
        set_default(root, config_home=self.config_home)

        set_default(None, config_home=self.config_home)

        self.assertIsNone(self.config().default)

    def test_tilde_path_under_home_starts_with_tilde(self):
        self.assertEqual(tilde(Path("/home/u/notes"), home=Path("/home/u")), "~/notes")

    def test_tilde_path_outside_home_stays_absolute(self):
        self.assertEqual(tilde(Path("/srv/notes"), home=Path("/home/u")), "/srv/notes")

    def test_read_user_config_tilde_path_is_expanded(self):
        path = user_config_path(self.config_home)
        path.parent.mkdir(parents=True)
        path.write_text('trees = ["~/notes"]\ndefault = "~/notes"\n')

        config = self.config()

        self.assertEqual((config.trees, config.default), ([Path.home() / "notes"], Path.home() / "notes"))


class LocateTest(RegistryTestCase):
    def setUp(self):
        super().setUp()
        self.a, self.b = self.make("a"), self.make("b")
        set_default(None, config_home=self.config_home)
        self.checkout = self.tmp / "api-checkout"
        subprocess.run(["git", "init", "-q", str(self.checkout)], check=True)
        remote = "git@github.com:acme/api.git"
        subprocess.run(["git", "-C", str(self.checkout), "remote", "add", "origin", remote], check=True)

    def locate(self, cwd, env=None, cli_root=None):
        return locate(cli_root=cli_root, env=env or {}, cwd=cwd, config_home=self.config_home)

    def link(self, root, project="api"):
        tree = Tree(root)
        add_project(tree, project, "x")
        roadmap = root / "projects" / project / "ROADMAP.md"
        roadmap.write_text(roadmap.read_text().replace("repos: []", "repos: [github.com/acme/api]"))

    def test_locate_explicit_root_wins(self):
        found = self.locate(self.a, env={"MILEPOST_ROOT": str(self.b)}, cli_root=self.b)

        self.assertEqual((found.root, found.reason), (self.b, "--root"))

    def test_locate_env_beats_working_directory(self):
        found = self.locate(self.a, env={"MILEPOST_ROOT": str(self.b)})

        self.assertEqual((found.root, found.reason), (self.b, "MILEPOST_ROOT"))

    def test_locate_inside_tree_walks_up(self):
        found = self.locate(self.a / "projects" / "shared")

        self.assertEqual(found.root, self.a)
        self.assertIn("milepost.toml", found.reason)

    def test_locate_linked_checkout_picks_its_tree(self):
        self.link(self.b)

        found = self.locate(self.checkout)

        self.assertEqual(found.root, self.b)
        self.assertIn("github.com/acme/api", found.reason)

    def test_locate_linked_checkout_beats_default(self):
        self.link(self.b)
        set_default(self.a, config_home=self.config_home)

        self.assertEqual(self.locate(self.checkout).root, self.b)

    def test_locate_repo_linked_in_two_trees_raises_naming_both(self):
        self.link(self.a)
        self.link(self.b)

        with self.assertRaises(MilepostError) as ctx:
            self.locate(self.checkout)

        self.assertIn(str(self.a), str(ctx.exception))
        self.assertIn(str(self.b), str(ctx.exception))

    def test_locate_unlinked_folder_uses_default(self):
        set_default(self.a, config_home=self.config_home)

        found = self.locate(self.tmp)

        self.assertEqual((found.root, found.reason), (self.a, "default"))

    def test_locate_nothing_matches_raises_with_report(self):
        with self.assertRaises(MilepostError) as ctx:
            self.locate(self.checkout)

        message = str(ctx.exception)
        self.assertIn("github.com/acme/api is not linked", message)
        self.assertIn("default: not set", message)
        self.assertIn("tree default", message)

    def test_locate_missing_listed_tree_is_skipped(self):
        self.link(self.b)
        shutil.rmtree(self.a)

        self.assertEqual(self.locate(self.checkout).root, self.b)

    def test_locate_path_link_picks_its_tree(self):
        folder = self.tmp / "plain"
        (folder / "deep").mkdir(parents=True)
        set_path_link(folder, self.b, "api", config_home=self.config_home)

        found = self.locate(folder / "deep")

        self.assertEqual(found.root, self.b)
        self.assertIn(f"linked: {folder}", found.reason)

    def test_locate_longest_path_link_wins(self):
        outer, inner = self.tmp / "outer", self.tmp / "outer" / "inner"
        inner.mkdir(parents=True)
        set_path_link(outer, self.a, "x", config_home=self.config_home)
        set_path_link(inner, self.b, "y", config_home=self.config_home)

        self.assertEqual(self.locate(inner).root, self.b)

    def test_locate_path_link_to_missing_tree_is_skipped(self):
        folder = self.tmp / "plain"
        folder.mkdir()
        set_path_link(folder, self.a, "x", config_home=self.config_home)
        shutil.rmtree(self.a)
        set_default(self.b, config_home=self.config_home)

        self.assertEqual(self.locate(folder).root, self.b)

    def test_user_config_links_round_trip(self):
        folder = self.tmp / "plain"
        folder.mkdir()

        set_path_link(folder, self.a, "api", config_home=self.config_home)

        self.assertEqual(self.config().links, {folder: (self.a, "api")})
        self.assertEqual(self.config().trees, [self.a, self.b])

    def test_remove_path_link_drops_it(self):
        folder = self.tmp / "plain"
        folder.mkdir()
        set_path_link(folder, self.a, "api", config_home=self.config_home)

        remove_path_link(folder, config_home=self.config_home)

        self.assertEqual(self.config().links, {})

    def test_locate_path_without_toml_raises(self):
        with self.assertRaises(MilepostError):
            self.locate(self.tmp, cli_root=self.tmp)


class ConfigTest(TreeTestCase):
    def test_config_defaults_when_toml_is_empty(self):
        (self.root / "milepost.toml").write_text("")

        config = Tree(self.root).config

        self.assertEqual(config.retention_days, 365)
        self.assertEqual(config.on_expiry, "drop")

    def test_config_reads_history_section(self):
        (self.root / "milepost.toml").write_text('[history]\nretention_days = 30\non_expiry = "delete"\n')

        config = Tree(self.root).config

        self.assertEqual((config.retention_days, config.on_expiry), (30, "delete"))

    def test_config_capture_defaults_to_always(self):
        self.assertEqual(Tree(self.root).config.capture, "always")

    def test_config_reads_findings_capture(self):
        (self.root / "milepost.toml").write_text('[findings]\ncapture = "ask"\n')

        self.assertEqual(Tree(self.root).config.capture, "ask")

    def test_config_bad_capture_raises(self):
        (self.root / "milepost.toml").write_text('[findings]\ncapture = "sometimes"\n')

        with self.assertRaises(MilepostError):
            _ = Tree(self.root).config

    def test_config_bad_on_expiry_raises(self):
        (self.root / "milepost.toml").write_text('[history]\non_expiry = "burn"\n')

        with self.assertRaises(MilepostError):
            _ = Tree(self.root).config


class AddProjectTest(TreeTestCase):
    def test_add_project_creates_folder_and_roadmap_frontmatter(self):
        add_project(self.tree, "api", "Backend API")

        self.assertIn("api", self.tree.projects())
        self.assertEqual(self.tree.project_meta("api")["description"], "Backend API")
        self.assertEqual(self.tree.project_meta("api")["repos"], [])

    def test_add_project_reserved_name_raises(self):
        with self.assertRaises(MilepostError):
            add_project(self.tree, "shared", "x")

    def test_add_project_existing_name_raises(self):
        add_project(self.tree, "api", "x")

        with self.assertRaises(MilepostError):
            add_project(self.tree, "api", "x")

    def test_add_project_invalid_names_raise(self):
        for name in ["Api", "my project", "-api", "_alba", "a/b", ""]:
            with self.subTest(name=name), self.assertRaises(MilepostError):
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


class ParseReposTest(unittest.TestCase):
    def test_parse_repos_stored_ssh_host_reads_as_web_host(self):
        urls, trackers, problems = parse_repos([{"url": "ssh.bitbucket.org/acme/fat", "tracker": "none"}])

        expected = (["bitbucket.org/acme/fat"], {"bitbucket.org/acme/fat": "none"}, [])
        self.assertEqual((urls, trackers, problems), expected)
