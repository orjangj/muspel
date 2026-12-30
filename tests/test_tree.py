"""The realm on disk: creating it, the user config that names it, finding it, its config and its projects."""

import shutil
from pathlib import Path

import pytest

from muspel.tree import (
    MuspelError,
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

HOME = Path("/home/u")


class Registry:
    """A temporary folder for realms, with the user config in its `config` folder."""

    def __init__(self, tmp):
        self.tmp = tmp
        self.config_home = tmp / "config"

    def make(self, name):
        return init_tree(self.tmp / name, config_home=self.config_home)

    def config(self):
        return read_user_config(self.config_home)

    def write_config(self, text):
        path = user_config_path(self.config_home)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text)

    def locate(self, cwd, env=None, cli_root=None):
        return locate(cli_root=cli_root, env=env or {}, cwd=cwd, config_home=self.config_home)


@pytest.fixture
def registry(tmp_path):
    return Registry(tmp_path.resolve())


@pytest.fixture
def two(registry):
    """registry with realms a and b; b, made last, is the realm."""
    registry.a, registry.b = registry.make("a"), registry.make("b")
    return registry


# init_tree and the user config


def test_init_tree_empty_folder_creates_layout(registry):
    root = registry.make("notes")

    assert (root / "muspel.toml").is_file()
    assert (root / "ROADMAP.md").is_file()
    assert (root / "projects" / "shared" / "issues").is_dir()
    assert (root / "projects" / "shared" / "PROJECT.md").is_file()


def test_init_tree_becomes_the_realm(registry):
    root = registry.make("notes")

    assert registry.config().realm == root


def test_init_tree_second_tree_replaces_the_realm(registry):
    registry.make("a")

    second = registry.make("b")

    assert registry.config().realm == second


def test_init_tree_existing_tree_raises(registry):
    registry.make("notes")

    with pytest.raises(MuspelError):
        registry.make("notes")


def test_set_realm_existing_realm_is_recorded(registry):
    root = registry.make("notes")
    user_config_path(registry.config_home).unlink()

    set_realm(root, config_home=registry.config_home)

    assert registry.config().realm == root


def test_set_realm_folder_without_toml_raises(registry):
    (registry.tmp / "plain").mkdir()

    with pytest.raises(MuspelError):
        set_realm(registry.tmp / "plain", config_home=registry.config_home)


@pytest.mark.parametrize(
    ("path", "expected"),
    [(HOME / "notes", "~/notes"), (Path("/srv/notes"), "/srv/notes")],
    ids=["under home", "outside home"],
)
def test_tilde_shortens_a_path_under_home_only(path, expected):
    assert tilde(path, home=HOME) == expected


@pytest.mark.parametrize(
    ("text", "realm"),
    [
        ('realm = "~/notes"\n', "notes"),
        ('realms = ["~/a", "~/b"]\ndefault = "~/b"\n', "b"),
        ('realms = ["~/a", "~/b"]\n', "a"),
    ],
    ids=["tilde path expanded", "old list reads its default", "old list without default reads the first"],
)
def test_read_user_config_reads_the_realm(registry, text, realm):
    registry.write_config(text)

    config = registry.config()

    assert config.realm == Path.home() / realm


def test_set_path_link_records_the_link_and_keeps_the_realm(two):
    folder = two.tmp / "plain"
    folder.mkdir()

    set_path_link(folder, two.b, "api", config_home=two.config_home)

    assert (two.config().links, two.config().realm) == ({folder: (two.b, "api")}, two.b)


def test_remove_path_link_drops_it(two):
    folder = two.tmp / "plain"
    folder.mkdir()
    set_path_link(folder, two.b, "api", config_home=two.config_home)

    remove_path_link(folder, config_home=two.config_home)

    assert two.config().links == {}


# locate


def test_locate_explicit_root_wins(two):
    found = two.locate(two.a, env={"MUSPEL_REALM": str(two.b)}, cli_root=two.b)

    assert (found.root, found.reason) == (two.b, "--realm")


def test_locate_env_beats_working_directory(two):
    found = two.locate(two.a, env={"MUSPEL_REALM": str(two.b)})

    assert (found.root, found.reason) == (two.b, "MUSPEL_REALM")


def test_locate_inside_tree_walks_up(two):
    found = two.locate(two.a / "projects" / "shared")

    assert found.root == two.a
    assert "muspel.toml" in found.reason


def test_locate_outside_any_tree_uses_the_realm(two):
    found = two.locate(two.tmp)

    assert (found.root, found.reason) == (two.b, "your realm")


def test_locate_no_realm_raises_with_report(two):
    user_config_path(two.config_home).unlink()

    with pytest.raises(MuspelError) as error:
        two.locate(two.tmp)

    assert "your realm: not set" in str(error.value)
    assert "muspel realm set" in str(error.value)


def test_locate_realm_without_toml_raises(two):
    shutil.rmtree(two.b)

    with pytest.raises(MuspelError, match=f"{two.b} has no muspel.toml"):
        two.locate(two.tmp)


def test_locate_path_without_toml_raises(two):
    with pytest.raises(MuspelError):
        two.locate(two.tmp, cli_root=two.tmp)


# The realm's config


@pytest.fixture
def toml(realm):
    """Writes the realm's muspel.toml and returns its config, read fresh."""

    def write(text):
        (realm.root / "muspel.toml").write_text(text)
        return realm.tree.config

    return write


def test_config_defaults_when_toml_is_empty(toml):
    config = toml("")

    assert (config.retention_days, config.on_expiry, config.capture) == (365, "drop", "always")


def test_config_reads_history_section(toml):
    config = toml('[history]\nretention_days = 30\non_expiry = "delete"\n')

    assert (config.retention_days, config.on_expiry) == (30, "delete")


def test_config_reads_findings_capture(toml):
    config = toml('[findings]\ncapture = "ask"\n')

    assert config.capture == "ask"


@pytest.mark.parametrize(
    "text",
    ['[findings]\ncapture = "sometimes"\n', '[history]\non_expiry = "burn"\n'],
    ids=["capture", "on_expiry"],
)
def test_config_bad_value_raises(toml, text):
    with pytest.raises(MuspelError):
        toml(text)


# Projects and their notes


def test_add_project_creates_folder_and_roadmap_frontmatter(realm):
    tree = realm.tree

    add_project(tree, "web", "Web front end")

    assert "web" in tree.projects()
    assert tree.project_meta("web")["description"] == "Web front end"
    assert tree.project_meta("web")["repos"] == []


@pytest.mark.parametrize("name", ["shared", "api"], ids=["reserved", "existing"])
def test_add_project_taken_name_raises(realm, name):
    with pytest.raises(MuspelError):
        add_project(realm.tree, name, "x")


@pytest.mark.parametrize("name", ["Api", "my project", "-api", "_shop", "a/b", ""])
def test_add_project_invalid_name_raises(realm, name):
    with pytest.raises(MuspelError):
        add_project(realm.tree, name, "x")


@pytest.mark.parametrize("name", ["a", "0x", "shop-1", "shop_2"])
def test_add_project_valid_name_adds_it(realm, name):
    tree = realm.tree

    add_project(tree, name, "x")

    assert name in tree.projects()


def test_issues_loads_notes_from_every_project(realm):
    realm.write_issue("api", "one")
    realm.write_issue("shared", "two", projects=[])

    issues = realm.tree.issues()

    assert sorted((i.project, i.path.stem) for i in issues) == [("api", "one"), ("shared", "two")]


def test_issues_skips_readme(realm):
    (realm.root / "projects" / "api" / "issues" / "README.md").write_text("# About\n")

    assert realm.tree.issues() == []


def test_unmigrated_lists_notes_without_frontmatter(realm):
    (realm.root / "projects" / "api" / "issues" / "old.md").write_text("# Old\n")

    assert [p.name for p in realm.tree.unmigrated()] == ["old.md"]


def test_parse_repos_stored_ssh_host_reads_as_web_host():
    result = parse_repos([{"url": "ssh.bitbucket.org/acme/fat"}])

    assert result == (["bitbucket.org/acme/fat"], [], [])
