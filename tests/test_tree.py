import shutil
import tempfile
import unittest
from pathlib import Path

from muspel.tree import (
    MuspelError,
    Tree,
    add_project,
    init_tree,
    locate,
    parse_repos,
    read_user_config,
    remove_path_link,
    set_path_link,
    set_realm,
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

        self.assertTrue((root / "muspel.toml").is_file())
        self.assertTrue((root / "ROADMAP.md").is_file())
        self.assertTrue((root / "projects" / "shared" / "issues").is_dir())
        self.assertTrue((root / "projects" / "shared" / "PROJECT.md").is_file())

    def test_init_tree_becomes_the_realm(self):
        root = self.make("notes")

        self.assertEqual(self.config().realm, root)

    def test_init_tree_second_tree_replaces_the_realm(self):
        self.make("a")

        second = self.make("b")

        self.assertEqual(self.config().realm, second)

    def test_init_tree_existing_tree_raises(self):
        self.make("notes")

        with self.assertRaises(MuspelError):
            self.make("notes")


class RealmConfigTest(RegistryTestCase):
    def test_set_realm_existing_realm_is_recorded(self):
        root = self.make("notes")
        user_config_path(self.config_home).unlink()

        set_realm(root, config_home=self.config_home)

        self.assertEqual(self.config().realm, root)

    def test_set_realm_folder_without_toml_raises(self):
        (self.tmp / "plain").mkdir()

        with self.assertRaises(MuspelError):
            set_realm(self.tmp / "plain", config_home=self.config_home)

    def test_tilde_path_under_home_starts_with_tilde(self):
        self.assertEqual(tilde(Path("/home/u/notes"), home=Path("/home/u")), "~/notes")

    def test_tilde_path_outside_home_stays_absolute(self):
        self.assertEqual(tilde(Path("/srv/notes"), home=Path("/home/u")), "/srv/notes")

    def test_read_user_config_tilde_path_is_expanded(self):
        path = user_config_path(self.config_home)
        path.parent.mkdir(parents=True)
        path.write_text('realm = "~/notes"\n')

        self.assertEqual(self.config().realm, Path.home() / "notes")

    def test_read_user_config_old_list_reads_its_default_as_the_realm(self):
        path = user_config_path(self.config_home)
        path.parent.mkdir(parents=True)
        path.write_text('realms = ["~/a", "~/b"]\ndefault = "~/b"\n')

        self.assertEqual(self.config().realm, Path.home() / "b")

    def test_read_user_config_old_list_without_default_reads_the_first(self):
        path = user_config_path(self.config_home)
        path.parent.mkdir(parents=True)
        path.write_text('realms = ["~/a", "~/b"]\n')

        self.assertEqual(self.config().realm, Path.home() / "a")


class LocateTest(RegistryTestCase):
    def setUp(self):
        super().setUp()
        self.a, self.b = self.make("a"), self.make("b")

    def locate(self, cwd, env=None, cli_root=None):
        return locate(cli_root=cli_root, env=env or {}, cwd=cwd, config_home=self.config_home)

    def test_locate_explicit_root_wins(self):
        found = self.locate(self.a, env={"MUSPEL_REALM": str(self.b)}, cli_root=self.b)

        self.assertEqual((found.root, found.reason), (self.b, "--realm"))

    def test_locate_env_beats_working_directory(self):
        found = self.locate(self.a, env={"MUSPEL_REALM": str(self.b)})

        self.assertEqual((found.root, found.reason), (self.b, "MUSPEL_REALM"))

    def test_locate_inside_tree_walks_up(self):
        found = self.locate(self.a / "projects" / "shared")

        self.assertEqual(found.root, self.a)
        self.assertIn("muspel.toml", found.reason)

    def test_locate_outside_any_tree_uses_the_realm(self):
        found = self.locate(self.tmp)

        self.assertEqual((found.root, found.reason), (self.b, "your realm"))

    def test_locate_no_realm_raises_with_report(self):
        user_config_path(self.config_home).unlink()

        with self.assertRaises(MuspelError) as ctx:
            self.locate(self.tmp)

        message = str(ctx.exception)
        self.assertIn("your realm: not set", message)
        self.assertIn("muspel realm set", message)

    def test_locate_realm_without_toml_raises(self):
        shutil.rmtree(self.b)

        with self.assertRaises(MuspelError) as ctx:
            self.locate(self.tmp)

        self.assertIn(f"{self.b} has no muspel.toml", str(ctx.exception))

    def test_user_config_links_round_trip(self):
        folder = self.tmp / "plain"
        folder.mkdir()

        set_path_link(folder, self.b, "api", config_home=self.config_home)

        self.assertEqual((self.config().links, self.config().realm), ({folder: (self.b, "api")}, self.b))

    def test_remove_path_link_drops_it(self):
        folder = self.tmp / "plain"
        folder.mkdir()
        set_path_link(folder, self.b, "api", config_home=self.config_home)

        remove_path_link(folder, config_home=self.config_home)

        self.assertEqual(self.config().links, {})

    def test_locate_path_without_toml_raises(self):
        with self.assertRaises(MuspelError):
            self.locate(self.tmp, cli_root=self.tmp)


class ConfigTest(TreeTestCase):
    def test_config_defaults_when_toml_is_empty(self):
        (self.root / "muspel.toml").write_text("")

        config = Tree(self.root).config

        self.assertEqual(config.retention_days, 365)
        self.assertEqual(config.on_expiry, "drop")

    def test_config_reads_history_section(self):
        (self.root / "muspel.toml").write_text('[history]\nretention_days = 30\non_expiry = "delete"\n')

        config = Tree(self.root).config

        self.assertEqual((config.retention_days, config.on_expiry), (30, "delete"))

    def test_config_capture_defaults_to_always(self):
        self.assertEqual(Tree(self.root).config.capture, "always")

    def test_config_reads_findings_capture(self):
        (self.root / "muspel.toml").write_text('[findings]\ncapture = "ask"\n')

        self.assertEqual(Tree(self.root).config.capture, "ask")

    def test_config_bad_capture_raises(self):
        (self.root / "muspel.toml").write_text('[findings]\ncapture = "sometimes"\n')

        with self.assertRaises(MuspelError):
            _ = Tree(self.root).config

    def test_config_bad_on_expiry_raises(self):
        (self.root / "muspel.toml").write_text('[history]\non_expiry = "burn"\n')

        with self.assertRaises(MuspelError):
            _ = Tree(self.root).config


class AddProjectTest(TreeTestCase):
    def test_add_project_creates_folder_and_roadmap_frontmatter(self):
        add_project(self.tree, "api", "Backend API")

        self.assertIn("api", self.tree.projects())
        self.assertEqual(self.tree.project_meta("api")["description"], "Backend API")
        self.assertEqual(self.tree.project_meta("api")["repos"], [])

    def test_add_project_reserved_name_raises(self):
        with self.assertRaises(MuspelError):
            add_project(self.tree, "shared", "x")

    def test_add_project_existing_name_raises(self):
        add_project(self.tree, "api", "x")

        with self.assertRaises(MuspelError):
            add_project(self.tree, "api", "x")

    def test_add_project_invalid_names_raise(self):
        for name in ["Api", "my project", "-api", "_shop", "a/b", ""]:
            with self.subTest(name=name), self.assertRaises(MuspelError):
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
