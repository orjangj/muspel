"""The operations on notes and projects, called in-process: linking repos, new notes, editing, transferring, listing,
searching and pruning; and the repo ids and slugs they build on."""

import json

import pytest

from muspel.forge import expired_notes
from muspel.listing import list_json, search_issues
from muspel.model import parse_note
from muspel.note.create import new_epic, new_issue, slugify
from muspel.note.edit import edit_issue
from muspel.note.move import transfer_issue
from muspel.note.refs import resolve_note
from muspel.projects import edit_project, link_repo, set_fields, which_project
from muspel.repo import checkout_repo, git_env, remote_id
from muspel.tree import MuspelError, Tree, add_project, init_tree, read_user_config
from tests.conftest import git
from tests.helpers import TODAY

API_REMOTE = "git@github.com:acme/api.git"
API_REPO = "github.com/acme/api"
MAX_SLUG = 80
UPSTREAM = "https://github.com/o/r/issues/1"


# Repo ids


@pytest.mark.parametrize(
    ("url", "expected"),
    [
        ("git@github.com:acme/api.git", API_REPO),
        ("https://github.com/acme/api", API_REPO),
        ("https://github.com/acme/api.git", API_REPO),
        ("ssh://git@github.com/acme/api.git", API_REPO),
        ("git@gitlab.com:acme/api.git", "gitlab.com/acme/api"),
        ("https://user@Git.Example.com:8443/team/sub/fw.git", "git.example.com/team/sub/fw"),
        ("ssh://git@host.example:2222/team/fw/", "host.example/team/fw"),
        ("git@bitbucket.org:acme/api.git", "bitbucket.org/acme/api"),
        ("git@ssh.bitbucket.org:acme/api.git", "bitbucket.org/acme/api"),
        ("ssh://git@altssh.bitbucket.org:443/acme/api.git", "bitbucket.org/acme/api"),
        ("ssh://git@ssh.github.com:443/acme/api.git", API_REPO),
        ("ssh://git@altssh.gitlab.com:443/acme/api.git", "gitlab.com/acme/api"),
        ("git@github-work:acme/api.git", "github-work/acme/api"),
        ("/srv/git/fw.git", None),
        ("file:///srv/git/fw.git", None),
        ("../fw.git", None),
    ],
    ids=[
        "github scp",
        "github https",
        "github https .git",
        "github ssh",
        "gitlab",
        "user, port and case",
        "ssh port, trailing slash",
        "bitbucket",
        "bitbucket ssh-only host",
        "bitbucket altssh",
        "github ssh-only host",
        "gitlab altssh",
        "ssh alias kept as written",
        "local path",
        "file url",
        "relative path",
    ],
)
def test_remote_id_returns_host_and_path_or_none_for_a_local_remote(url, expected):
    assert remote_id(url) == expected


@pytest.mark.parametrize(
    "name", ["GIT_DIR", "GIT_WORK_TREE", "GIT_INDEX_FILE", "GIT_COMMON_DIR", "GIT_OBJECT_DIRECTORY"]
)
def test_git_env_drops_a_variable_that_points_git_at_another_repo(monkeypatch, name):
    monkeypatch.setenv(name, "/elsewhere")

    env = git_env()

    assert name not in env


def test_git_env_keeps_other_variables_and_adds_the_extra_ones(monkeypatch):
    monkeypatch.setenv("GIT_AUTHOR_NAME", "Ada")

    env = git_env(GIT_INDEX_FILE="/tmp/index")

    assert (env["GIT_AUTHOR_NAME"], env["GIT_INDEX_FILE"]) == ("Ada", "/tmp/index")


def test_checkout_repo_without_git_installed_returns_none(monkeypatch):
    def no_git(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr("muspel.repo.subprocess.run", no_git)

    assert checkout_repo(".") == (None, None)


# Slugs


@pytest.mark.parametrize(
    ("title", "expected"),
    [
        ("--", "issue"),
        ("Fix the --json output", "fix-the-json-output"),
        ("Pick a host and", "pick-a-host-and"),
        ("a" * 39 + " " + "b" * 40, "a" * 39 + "-" + "b" * 40),
        (
            "project add --repo leaves the project behind when the link fails and the repo is unknown to it",
            "project-add-repo-leaves-the-project-behind-when-the-link-fails-and-the-repo-is",
        ),
        ("x" * 70 + " for the shop and the web", "x" * 70),
        ("x" * 90, "x" * MAX_SLUG),
    ],
    ids=[
        "empty",
        "short",
        "short ending in a stop word",
        "exactly the maximum",
        "long, cut at a word",
        "cut drops trailing stop words",
        "one word over the maximum",
    ],
)
def test_slugify_returns_the_slug(title, expected):
    assert slugify(title) == expected


# Linking repos


def config_home(realm):
    return realm.tmp / "config"


def link(realm, project, target):
    return link_repo(realm.tree, project, target, config_home=config_home(realm))


def which(realm, folder):
    return which_project(realm.tree, folder, config_home=config_home(realm))


def checkout(realm, name, *remotes):
    """A git checkout at name with remotes, each (remote name, url)."""
    path = realm.tmp / name
    git(realm.tmp, "init", "-q", str(path))
    for remote, url in remotes:
        git(path, "remote", "add", remote, url)
    return path


def repos(realm, project="api"):
    return realm.tree.project_meta(project)["repos"]


@pytest.fixture
def two(realm):
    """realm with projects api and web."""
    realm.ok("project", "add", "web", "Web front end")
    return realm


def test_link_repo_stores_the_repo_id_in_the_project_file(realm):
    link(realm, "api", realm.checkout("api"))

    assert repos(realm) == [API_REPO]


def test_link_repo_keeps_the_project_file_body(realm):
    project_file = realm.root / "projects" / "api" / "PROJECT.md"
    project_file.write_text(project_file.read_text() + "\nHand text.\n")

    link(realm, "api", realm.checkout("api"))

    assert "Hand text." in project_file.read_text()


def test_link_repo_twice_stores_the_repo_once(realm):
    link(realm, "api", realm.checkout("api"))

    link(realm, "api", realm.tmp / "api-checkout")

    assert repos(realm) == [API_REPO]


def test_link_repo_keeps_repos_written_as_items(realm):
    realm.edit_text(realm.root / "projects" / "api" / "PROJECT.md", "repos: []", "repos:\n  - url: github.com/acme/web")

    link(realm, "api", realm.checkout("api"))

    assert repos(realm) == ["github.com/acme/web", API_REPO]


@pytest.mark.parametrize(
    ("remotes", "expected"),
    [
        ((("origin", "git@gitlab.com:acme/api.git"),), "gitlab.com/acme/api"),
        ((("upstream", API_REMOTE),), API_REPO),
    ],
    ids=["other host", "sole remote not named origin"],
)
def test_link_repo_stores_the_repo_id_of_the_remote(realm, remotes, expected):
    linked = checkout(realm, "co", *remotes)

    link(realm, "api", linked)

    assert repos(realm) == [expected]


def test_link_repo_several_remotes_without_origin_raises_naming_origin(realm):
    linked = checkout(realm, "co", ("a", API_REMOTE), ("b", "git@github.com:x/api.git"))

    with pytest.raises(MuspelError, match="origin"):
        link(realm, "api", linked)


def test_link_repo_owned_by_another_project_raises(two):
    link(two, "web", two.checkout("api"))

    with pytest.raises(MuspelError):
        link(two, "api", two.tmp / "api-checkout")


def test_link_repo_checkout_without_remote_links_its_top_on_this_machine(realm):
    top = checkout(realm, "local")
    (top / "src").mkdir()

    link(realm, "api", top / "src")

    assert repos(realm) == []
    assert top.resolve() in read_user_config(config_home(realm)).links


def test_link_repo_remote_added_later_moves_the_link_into_the_project_file(realm):
    linked = checkout(realm, "local")
    link(realm, "api", linked)
    git(linked, "remote", "add", "origin", API_REMOTE)

    link(realm, "api", linked)

    assert repos(realm) == [API_REPO]
    assert read_user_config(config_home(realm)).links == {}


def test_link_repo_path_linked_to_another_project_raises(two):
    folder = two.tmp / "plain"
    folder.mkdir()
    link(two, "web", folder)

    with pytest.raises(MuspelError):
        link(two, "api", folder)


def test_link_repo_missing_folder_raises(realm):
    with pytest.raises(MuspelError):
        link(realm, "api", realm.tmp / "nope")


@pytest.mark.parametrize(
    "make_folder",
    [lambda realm: realm.checkout("api"), lambda realm: checkout(realm, "local"), lambda realm: realm.tmp / "plain"],
    ids=["checkout", "checkout without remote", "plain folder"],
)
def test_which_project_in_a_subfolder_of_a_linked_folder_returns_the_project(realm, make_folder):
    folder = make_folder(realm)
    (folder / "src").mkdir(parents=True)
    link(realm, "api", folder)

    assert which(realm, folder / "src") == "api"


@pytest.mark.parametrize(
    "make_folder",
    [lambda realm: realm.checkout("api"), lambda realm: realm.tmp],
    ids=["unlinked checkout", "outside git"],
)
def test_which_project_in_an_unlinked_folder_returns_none(realm, make_folder):
    assert which(realm, make_folder(realm)) is None


def test_which_project_path_linked_to_another_realm_returns_none(realm):
    folder = realm.tmp / "plain"
    folder.mkdir()
    other = Tree(init_tree(realm.tmp / "other", config_home=config_home(realm)))
    add_project(other, "api", "x")
    link_repo(other, "api", folder, config_home=config_home(realm))

    assert which(realm, folder) is None


# New notes


def new(realm, *args, **kwargs):
    """(path, meta, title, body) of a note written by new_issue."""
    path = new_issue(realm.tree, *args, today=TODAY, **kwargs)
    return path, *parse_note(path.read_text())


def written(realm):
    return list((realm.root / "projects" / "api" / "issues").glob("*.md"))


def test_new_issue_writes_an_open_unscored_backlog_note(realm):
    path, meta, title, _ = new(realm, "api", "task", "Upgrade the driver")

    assert (path.name, title) == ("1-upgrade-the-driver.md", "Upgrade the driver")
    assert (meta["status"], meta["plan"], meta["since"], meta["created"], meta["score"]) == (
        "open",
        "backlog",
        str(TODAY),
        str(TODAY),
        "",
    )


def test_new_issue_subtype_word_sets_type_and_subtype(realm):
    _, meta, _, _ = new(realm, "api", "investigation", "Why")

    assert (meta["type"], meta["subtype"]) == ("task", "investigation")


def test_new_issue_bug_keeps_its_evidence_and_has_the_bug_sections(realm):
    _, meta, _, body = new(realm, "api", "bug", "It hangs", evidence=["static"])

    assert meta["evidence"] == ["static"]
    assert "## Mechanism" in body


def test_new_issue_feature_ends_with_done_when(realm):
    _, _, _, body = new(realm, "api", "feature", "Export roadmaps")

    assert body.rstrip().endswith("## Done when")


def test_new_issue_shared_lists_no_projects(realm):
    _, meta, _, _ = new(realm, "shared", "task", "Both")

    assert meta["projects"] == []


def test_new_issue_same_title_gets_the_next_id(realm):
    new(realm, "api", "task", "Same")

    path, _, _, _ = new(realm, "api", "task", "Same")

    assert path.name == "2-same.md"


@pytest.mark.parametrize(("project", "kind"), [("api", "story"), ("ghost", "task")], ids=["type", "project"])
def test_new_issue_unknown_name_raises(realm, project, kind):
    with pytest.raises(MuspelError):
        new(realm, project, kind, "x")


def test_new_issue_passes_check(realm):
    new(realm, "api", "maintenance", "x")

    assert realm.findings("error") == []


def test_new_issue_explicit_template_wins(realm):
    template = realm.tmp / "t.md"
    template.write_text("## Mine\n")

    _, _, _, body = new(realm, "api", "task", "x", template=template)

    assert "## Mine" in body


def test_new_issue_repo_template_beats_the_realm_template_and_loses_its_frontmatter(realm):
    linked = realm.linked_checkout()
    (linked / ".github" / "ISSUE_TEMPLATE").mkdir(parents=True)
    (linked / ".github" / "ISSUE_TEMPLATE" / "bug_report.md").write_text("---\nname: Bug report\n---\n## From repo\n")
    realm.write("muspel.toml", '[templates]\nbug = "bug.md"\n')
    realm.write("bug.md", "## From toml\n")

    _, _, _, body = new(realm, "api", "bug", "x", cwd=linked, evidence=["static"])

    assert "## From repo" in body
    assert "name: Bug report" not in body


def test_new_issue_realm_template_beats_the_builtin(realm):
    realm.write("muspel.toml", '[templates]\ntask = "task.md"\n')
    realm.write("task.md", "## From toml\n")

    _, _, _, body = new(realm, "api", "task", "x")

    assert "## From toml" in body


def test_new_issue_title_with_unicode_text_is_kept(realm):
    title = "Måle CO₂ \u2013 ved 85 %RH"

    _, _, written_title, _ = new(realm, "api", "task", title)

    assert written_title == title


# Text a command writes into a note holds no control character: a newline would start a new line.


@pytest.mark.parametrize(
    ("title", "kwargs", "error"),
    [
        ("Title one\nstatus: done", {}, "title must be one line without control characters"),
        ("Red \x1b[31mtitle", {}, "title must be one line"),
        ("Review\rnow", {}, "title must be one line"),
        ("Title one\u2028status: done", {}, "title must be one line"),
        ("Wait", {"blocked_by": ["https://x.org/1\nstatus: done"]}, "blocked_by must be one line"),
    ],
    ids=["newline", "escape", "carriage return", "line separator", "newline in a blocker url"],
)
def test_new_issue_control_character_is_refused_and_writes_no_note(realm, title, kwargs, error):
    with pytest.raises(MuspelError, match=error):
        new_issue(realm.tree, "api", "task", title, TODAY, **kwargs)

    assert written(realm) == []


def test_new_epic_title_with_newline_is_refused_and_writes_no_note(realm):
    with pytest.raises(MuspelError, match="title must be one line"):
        new_epic(realm.tree, "api", "Rework\nstatus: done", TODAY)

    assert written(realm) == []


# Setting fields


def test_set_fields_changes_values_and_keeps_the_key_order_and_body(realm):
    path = realm.write_issue("api", "x", body="Body stays.\n")

    set_fields(path, {"status": "done", "plan": "next"})

    meta, _, body = parse_note(path.read_text())
    assert (meta["status"], meta["plan"], list(meta)[:3]) == ("done", "next", ["id", "type", "subtype"])
    assert "Body stays." in body


def test_set_fields_missing_key_is_added(realm):
    path = realm.write_issue("api", "x", plan=None)

    set_fields(path, {"plan": "now"})

    assert realm.meta(path)["plan"] == "now"


def test_set_fields_block_value_replaces_the_old_block_and_keeps_the_next_key(realm):
    path = realm.write_issue("api", "x", upstream=UPSTREAM)

    set_fields(path, {"score": {"business_value": 8, "job_size": 1}})

    assert (realm.meta(path)["score"], realm.meta(path)["upstream"]) == ({"business_value": 8, "job_size": 1}, UPSTREAM)


def test_set_fields_empty_value_removes_the_old_block(realm):
    path = realm.write_issue("api", "x")

    set_fields(path, {"score": ""})

    assert "job_size" not in path.read_text()
    assert realm.meta(path)["score"] == ""


# Editing issues


def edit(realm, path, **kwargs):
    tree = realm.tree
    edit_issue(tree, resolve_note(tree, str(path), realm.root), today=TODAY, **kwargs)
    return realm.meta(path)


@pytest.fixture
def unscored(realm):
    """The path of api issue x in now, written by hand without a score."""
    return realm.write_issue("api", "x", job_size=None, risk_reduction=None, business_value=None, time_criticality=None)


def test_edit_issue_some_score_inputs_in_now_raise_and_write_nothing(realm, unscored):
    before = unscored.read_text()

    with pytest.raises(MuspelError):
        edit(realm, unscored, scores={"risk_reduction": 5})

    assert unscored.read_text() == before


@pytest.mark.parametrize(
    "updates", [{"evidence": ["static"]}, {"upstream": "not a url"}], ids=["evidence on a task", "bad upstream url"]
)
def test_edit_issue_bad_field_raises(realm, unscored, updates):
    with pytest.raises(MuspelError):
        edit(realm, unscored, updates=updates)


def test_edit_issue_existing_error_does_not_block_the_edit(realm, unscored):
    realm.edit_text(unscored, "since: 2026-12-01", "since: soon")

    meta = edit(realm, unscored, scores={"business_value": 1, "risk_reduction": 1, "job_size": 1})

    assert meta["score"]["job_size"] == 1


def test_edit_issue_append_evidence_appends_each_value_once(realm):
    bug = realm.write_issue("api", "bug", type="bug", subtype=None, evidence=["static"])

    meta = edit(realm, bug, lists={"evidence": ["observed", "static"]}, mode="append")

    assert meta["evidence"] == ["static", "observed"]


def test_edit_issue_parent_writes_the_reference(two):
    epic = two.write_issue("web", "epic")
    shared = two.write_issue("shared", "both", projects=["api", "web"])

    meta = edit(two, shared, parent=str(epic))

    assert meta["parent"] == "web:1"


# Transferring issues


@pytest.fixture
def linked(two):
    """two with api notes x (api:1), other (api:2) linking to each other, and child (api:3), whose parent is x."""
    two.write_issue("api", "x", body="See [other](other.md).\n")
    two.write_issue("api", "other", body="Back to [x](x.md).\n")
    two.write_issue("api", "child", parent="api:1")
    return two


def transfer(realm, path, project, projects=None):
    tree = realm.tree
    return transfer_issue(tree, resolve_note(tree, str(path), realm.root), project, projects=projects)


def api_note(realm, slug):
    return realm.root / "projects" / "api" / "issues" / f"{slug}.md"


def test_transfer_issue_moves_the_note_to_the_project(linked):
    new_path = transfer(linked, api_note(linked, "x"), "web")

    assert new_path == linked.root / "projects" / "web" / "issues" / "1-x.md"
    assert not api_note(linked, "x").exists()


def test_transfer_issue_rewrites_inbound_links_and_parents(linked):
    transfer(linked, api_note(linked, "x"), "web")

    assert "[x](../../web/issues/1-x.md)" in api_note(linked, "other").read_text()
    assert linked.meta(api_note(linked, "child"))["parent"] == "web:1"


def test_transfer_issue_rewrites_the_links_inside_the_moved_note(linked):
    new_path = transfer(linked, api_note(linked, "x"), "web")

    assert "[other](../../api/issues/other.md)" in new_path.read_text()


def test_transfer_issue_to_shared_sets_projects(linked):
    new_path = transfer(linked, api_note(linked, "x"), "shared", projects=["api", "web"])

    assert linked.meta(new_path)["projects"] == ["api", "web"]


def test_transfer_issue_keeps_the_moved_notes_parent_and_blockers(linked):
    linked.ok("issue", "edit", "api:3", "--blocked-by", "api:2")

    moved = transfer(linked, api_note(linked, "child"), "web")

    assert (linked.meta(moved)["parent"], linked.meta(moved)["blocked_by"]) == ("api:1", ["api:2"])


def test_transfer_issue_out_of_shared_empties_projects(linked):
    shared = transfer(linked, api_note(linked, "x"), "shared", projects=["api", "web"])

    back = transfer(linked, shared, "web")

    assert linked.meta(back)["projects"] == []


def test_transfer_issue_out_of_shared_empties_a_block_list_of_projects_with_its_items(linked):
    shared = transfer(linked, api_note(linked, "x"), "shared", projects=["api", "web"])
    linked.edit_text(shared, "projects: [api, web]", "projects:\n  - api\n  - web")

    back = transfer(linked, shared, "web")

    assert (linked.meta(back)["projects"], "  - api" in back.read_text()) == ([], False)


def test_transfer_issue_to_its_own_project_raises(linked):
    with pytest.raises(MuspelError):
        transfer(linked, api_note(linked, "x"), "api")


def test_transfer_issue_name_taken_gets_a_suffix(linked):
    taken = linked.write_issue("web", "x")
    taken.rename(taken.with_name("2-x.md"))

    assert transfer(linked, api_note(linked, "x"), "web").name == "2-x-2.md"


# Listing, searching and pruning


@pytest.fixture
def listed(realm):
    """api notes now.md and next.md, open in those plans, done.md and dropped.md (wontfix)."""
    realm.write_issue("api", "now", plan="now")
    realm.write_issue("api", "next", plan="next")
    realm.write_issue("api", "done", status="done")
    realm.write_issue("api", "dropped", status="wontfix")
    return realm


@pytest.mark.parametrize(
    ("kwargs", "expected"),
    [
        ({}, ["next.md", "now.md"]),
        ({"plan": "now"}, ["now.md"]),
        ({"include_closed": True}, ["done.md", "dropped.md", "next.md", "now.md"]),
        ({"status": "done"}, ["done.md"]),
    ],
    ids=["open only by default", "plan", "closed too", "status done"],
)
def test_list_json_lists_the_issues_the_filters_keep(listed, kwargs, expected):
    rows = json.loads(list_json(listed.tree, **kwargs))["issues"]

    assert sorted(row["path"].rsplit("/", 1)[1] for row in rows) == expected


def test_search_issues_matches_title_and_body_ignoring_case(realm):
    realm.write_issue("api", "a", title="Login times out")
    realm.write_issue("api", "b", title="Other", body="The LOGIN page is slow.\n")
    realm.write_issue("api", "c", title="Unrelated")

    found = search_issues(realm.tree, "login")

    assert sorted(i.path.stem for i in found) == ["a", "b"]


@pytest.fixture
def expired(realm):
    """api note old.md, done since 2025, past the retention, and open note linker.md linking to it."""
    realm.write_issue("api", "old", status="done", since="2025-01-01")
    realm.write_issue("api", "linker", body="See [old](old.md).\n")
    return realm


def test_expired_notes_lists_the_expired_note_and_deletes_nothing(expired):
    result = expired_notes(expired.tree, today=TODAY)

    assert [r.path for r in result] == [api_note(expired, "old")]
    assert api_note(expired, "old").exists()


def test_expired_notes_names_the_files_that_link_to_each(expired):
    result = expired_notes(expired.tree, today=TODAY)

    assert result[0].linked_from == [api_note(expired, "linker")]


def test_expired_notes_leaves_out_open_and_recently_closed_notes(expired):
    expired.write_issue("api", "recent", status="done", since="2026-12-01")

    result = expired_notes(expired.tree, today=TODAY)

    assert [r.path for r in result] == [api_note(expired, "old")]


# Projects


@pytest.fixture
def uses(realm):
    """realm whose project api has repo github.com/acme/api and uses github.com/acme/lib."""
    realm.edit_text(
        realm.root / "projects" / "api" / "PROJECT.md", "repos: []", f"repos: [{API_REPO}]\nuses: [github.com/acme/lib]"
    )
    return realm


def test_project_meta_reads_uses_as_repo_ids(uses):
    assert uses.tree.project_meta("api")["uses"] == ["github.com/acme/lib"]


def test_edit_project_keeps_uses(uses):
    edit_project(uses.tree, "api", "New description")

    assert uses.tree.project_meta("api")["uses"] == ["github.com/acme/lib"]
