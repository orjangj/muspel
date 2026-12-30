"""The command line: realms, projects, issue commands, forge, history and the hooks, run in-process."""

import json
import os
from pathlib import Path

import pytest

from tests.helpers import TODAY

# Realms


def test_no_realm_fails_with_hint(bare):
    assert "muspel realm init" in bare.refused("forge")


def test_realm_init_prints_the_realm_and_makes_it_yours(bare):
    out = bare.ok("realm", "init", str(bare.root))

    assert str(bare.root) in out
    assert bare.ok("realm", "which") == f"{bare.root} (your realm)"


def test_realm_init_relative_path_is_from_the_working_directory(bare):
    bare.ok("realm", "init", "notes")

    assert (bare.root / "muspel.toml").is_file()


def test_realm_init_second_realm_says_it_replaces_the_first(bare):
    bare.ok("realm", "init", str(bare.root))

    assert f"replaces {bare.root}" in bare.ok("realm", "init", str(bare.tmp / "other"))


def test_realm_set_points_to_an_existing_realm(bare):
    bare.ok("realm", "init", str(bare.root))
    bare.ok("realm", "init", str(bare.tmp / "other"))

    bare.ok("realm", "set", str(bare.root))

    assert bare.ok("realm", "which") == f"{bare.root} (your realm)"


def test_realm_set_folder_without_toml_fails(bare):
    bare.refused("realm", "set", str(bare.tmp))


def test_realm_which_without_a_realm_exits_one_with_report(bare):
    code, _, err = bare.run("realm", "which")

    assert code == 1
    assert "your realm: not set" in err


@pytest.mark.parametrize(
    "args",
    [
        ("realm", "list"),
        ("realm", "add"),
        ("realm", "remove"),
        ("realm", "default"),
        ("burn",),
        ("number",),
        ("issue", "edit", "api:1", "--add-evidence", "observed"),
        ("issue", "edit", "api:1", "--add-blocked-by", "api:2"),
    ],
)
def test_removed_command_is_a_usage_error(realm, args):
    realm.refused(*args)


def test_help_hides_the_hook_command(bare):
    assert "hook" not in bare.run("--help")[1]


def test_realm_option_after_the_command_is_accepted(realm):
    other = realm.tmp / "other"
    realm.ok("realm", "init", str(other))

    realm.ok("project", "add", "solo", "x", "--realm", str(other))

    assert (other / "projects" / "solo").is_dir()


def test_second_command_in_one_process_keeps_none_of_the_first_ones_options(realm):
    realm.ok("issue", "list", "--json")

    assert not realm.ok("issue", "list").startswith("{")


# Projects


def test_project_add_from_outside_the_realm_uses_the_user_config(realm):
    assert (realm.root / "projects" / "api" / "PROJECT.md").is_file()


def test_project_add_reserved_name_fails(realm):
    assert "reserved" in realm.refused("project", "add", "shared", "x")


def test_project_add_bad_repo_writes_no_project(realm):
    err = realm.refused("project", "add", "demo", "x", "--repo", str(realm.tmp / "missing"))

    assert "not a folder" in err
    assert not (realm.root / "projects" / "demo").exists()


def test_project_add_repo_linked_to_another_project_writes_no_project(realm):
    checkout = realm.linked_checkout("api")

    realm.refused("project", "add", "demo", "x", "--repo", str(checkout))

    assert not (realm.root / "projects" / "demo").exists()


def test_project_add_repo_links_it(realm):
    checkout = realm.checkout("web")

    realm.ok("project", "add", "web", "Web", "--repo", str(checkout))

    assert "github.com/acme/web" in (realm.root / "projects" / "web" / "PROJECT.md").read_text()


def test_project_link_plain_folder_then_issue_new_there_needs_no_project(realm):
    folder = realm.tmp / "scratch"
    folder.mkdir()

    out = realm.ok("project", "link", "api", str(folder), "--realm", str(realm.root))
    path = realm.ok("issue", "new", "Try it", "--type", "task", cwd=folder)

    assert "this machine" in out
    assert path.endswith("/projects/api/issues/1-try-it.md")


def test_project_list_json_shows_paths_linked_on_this_machine(realm):
    folder = realm.tmp / "scratch"
    folder.mkdir()
    realm.ok("project", "link", "api", str(folder))

    rows = realm.json("project", "list")["projects"]

    assert next(r for r in rows if r["name"] == "api")["paths"] == [str(folder)]


def test_project_list_json_has_counts(realm):
    realm.issue("Slow login")

    names = {p["name"]: p for p in realm.json("project", "list")["projects"]}

    assert names["api"]["open"] == 1
    assert "shared" in names


def test_project_which_unlinked_folder_exits_one(realm):
    code, _, err = realm.run("project", "which")

    assert code == 1
    assert "not linked" in err


@pytest.fixture
def described(realm):
    """Project api with a repo and a hand-written header in its PROJECT.md."""
    path = realm.root / "projects" / "api" / "PROJECT.md"
    path.write_text(
        "---\ndescription: Backend API\nrepos:\n  - url: github.com/acme/api\n---\n\n# api\n\nHand-written header.\n"
    )
    return path


def test_project_edit_description_replaces_it_and_keeps_repos_and_header(realm, described):
    realm.ok("project", "edit", "api", "--description", "Public REST API")

    text = described.read_text()
    assert realm.meta(described)["description"] == "Public REST API"
    assert "repos: [github.com/acme/api]\n" in text
    assert "Hand-written header." in text


@pytest.mark.parametrize(
    ("project", "description", "error"),
    [("ghost", "x", "no project 'ghost'"), ("api", " ", "description")],
    ids=["unknown project", "empty description"],
)
def test_project_edit_refuses(realm, described, project, description, error):
    assert error in realm.refused("project", "edit", project, "--description", description)


# issue new


def test_issue_new_prints_the_path_of_the_note(realm):
    out = realm.ok("issue", "new", "-p", "api", "It hangs", "--type", "bug", "--evidence", "static")

    assert out == str(realm.root / "projects" / "api" / "issues" / "1-it-hangs.md")


def test_issue_new_without_project_outside_a_linked_checkout_fails(realm):
    assert "project" in realm.refused("issue", "new", "It hangs", "--type", "bug")


def test_issue_new_without_project_in_a_linked_checkout_uses_its_project(realm):
    checkout = realm.linked_checkout("api")

    out = realm.ok("issue", "new", "Upgrade driver", "--type", "task", cwd=checkout)

    assert os.path.join("projects", "api", "issues") in out


@pytest.mark.parametrize(
    "args",
    [("Rotate keys", "--type", "task", "-p", "api"), ("--type", "task", "-p", "api", "Rotate keys")],
    ids=["options after the title", "options before the title"],
)
def test_issue_new_takes_options_anywhere(realm, args):
    path = realm.ok("issue", "new", *args)

    assert "type: task\n" in Path(path).read_text()


def test_issue_new_title_alone_is_a_draft_even_when_it_is_a_type_name(realm):
    path = realm.ok("issue", "new", "bug", "-p", "api")

    assert "type:\n" in Path(path).read_text()


def test_issue_new_with_two_words_is_a_usage_error(realm):
    assert "unrecognized arguments: Rotate keys" in realm.refused("issue", "new", "task", "Rotate keys", "-p", "api")


# issue show, list, search


def test_issue_show_by_rank_prints_the_note(realm):
    realm.ok("issue", "edit", str(realm.issue("Only one")), "--plan", "now")
    realm.ok("forge")

    assert "# Only one" in realm.ok("issue", "show", "api:now:1")


def test_issue_show_path_by_rank_prints_only_the_path(realm):
    path = realm.issue("Only one")
    realm.ok("forge")

    assert realm.ok("issue", "show", "--path", "api:backlog:1") == str(path)


def test_issue_show_path_of_a_note_path_prints_it(realm):
    path = realm.issue("By path")

    assert realm.ok("issue", "show", "--path", str(path)) == str(path)


def test_issue_show_path_outside_the_realm_fails(realm):
    stray = realm.tmp / "stray.md"
    stray.write_text("# Stray\n")

    realm.refused("issue", "show", str(stray))


@pytest.fixture
def listed(realm):
    """Project api with an open task One and a done task Done thing, and project payments with an open task Two."""
    realm.ok("project", "add", "payments", "Payments")
    realm.issue("One", scored=False)
    realm.issue("Two", project="payments", scored=False)
    done = realm.issue("Done thing", scored=False)
    realm.edit_text(done, "status: open", "status: done")
    return realm


def test_issue_list_json_prints_the_open_issues(listed):
    assert [i["title"] for i in listed.json("issue", "list")["issues"]] == ["One", "Two"]


def test_issue_list_project_option_filters(listed):
    assert [i["title"] for i in listed.json("issue", "list", "-p", "api")["issues"]] == ["One"]


def test_issue_list_text_has_a_header_row_and_aligns_titles_across_projects(listed):
    header, one, two = listed.ok("issue", "list").splitlines()

    assert header.split() == ["ID", "TYPE", "STATUS", "PLAN", "DUE", "P", "TITLE"]
    assert one.index("One") == two.index("Two")


def test_issue_list_paths_adds_a_path_column(listed):
    header, one, _ = listed.ok("issue", "list", "--paths").splitlines()

    assert "issues/1-one.md" not in listed.ok("issue", "list")
    assert header.split()[-1] == "PATH"
    assert "projects/api/issues/1-one.md" in one


def test_issue_list_all_shows_a_closed_issue_without_a_plan(listed):
    row = next(line for line in listed.ok("issue", "list", "--all").splitlines() if "Done thing" in line)

    assert "backlog" not in row


def test_issue_list_status_draft_lists_drafts(realm):
    realm.issue("Slow login", "--evidence", "static", type="bug", scored=False)
    realm.issue("Ranked")

    assert [i["title"] for i in realm.json("issue", "list", "--status", "draft")["issues"]] == ["Slow login"]


def test_issue_search_json_finds_a_note(realm):
    realm.issue("Slow login")
    realm.issue("Other")

    assert [i["title"] for i in realm.json("issue", "search", "login")["issues"]] == ["Slow login"]


# issue close, reopen, edit, transfer


@pytest.mark.parametrize("kind", ["issue", "epic"])
def test_issue_close_sets_status_since_and_an_empty_outcome(realm, kind):
    path = getattr(realm, kind)("Finish me")

    realm.ok("issue", "close", str(path))

    text = path.read_text()
    assert ("status: done\n" in text, f"since: {TODAY}\n" in text, "\n## Outcome\n" in text) == (True, True, True)


@pytest.mark.parametrize("kind", ["issue", "epic"])
def test_issue_close_wontfix_adds_no_outcome(realm, kind):
    path = getattr(realm, kind)("Not doing")

    realm.ok("issue", "close", str(path), "--wontfix")

    assert "status: wontfix\n" in path.read_text()
    assert "## Outcome" not in path.read_text()


def test_issue_close_by_reference(realm):
    realm.issue("Ref close")
    realm.ok("forge")

    realm.ok("issue", "close", "api:backlog:1")

    assert realm.meta(realm.note("api:1"))["status"] == "done"


@pytest.mark.parametrize("args", [("issue", "close"), ("issue", "edit", "--plan", "now")], ids=["close", "edit --plan"])
def test_issue_command_on_a_closed_issue_fails(realm, args):
    path = realm.issue("Closed")
    realm.ok("issue", "close", str(path))

    realm.refused(*args[:2], str(path), *args[2:])


@pytest.mark.parametrize("kind", ["issue", "epic"])
def test_issue_reopen_sets_open_and_since(realm, kind):
    path = getattr(realm, kind)("Again")
    realm.ok("issue", "close", str(path))
    realm.edit_text(path, f"since: {TODAY}", "since: 2026-01-01")

    realm.ok("issue", "reopen", str(path))

    assert (realm.meta(path)["status"], str(realm.meta(path)["since"])) == ("open", str(TODAY))


@pytest.mark.parametrize("kind", ["issue", "epic"])
def test_issue_reopen_of_an_open_note_fails(realm, kind):
    path = getattr(realm, kind)("Open")

    err = realm.refused("issue", "reopen", str(path))

    assert "is already open" in err


def test_issue_reopen_of_an_epic_leaves_it_unplanned(realm):
    path = realm.epic("Again")
    realm.ok("issue", "close", str(path))

    realm.ok("issue", "reopen", str(path))

    assert not realm.meta(path)["plan"]


def test_issue_edit_plan_keeps_since(realm):
    path = realm.issue("Promote")
    realm.edit_text(path, f"since: {TODAY}", "since: 2026-01-01")

    realm.ok("issue", "edit", str(path), "--plan", "now")

    assert "plan: now\n" in path.read_text()
    assert "since: 2026-01-01\n" in path.read_text()


def test_issue_edit_options_set_fields(realm):
    path = realm.issue("Slow login", "--evidence", "static", type="bug", scored=False)
    score = ("--score", "business_value=3", "--score", "risk_reduction=5", "--score", "job_size=2")

    realm.ok("issue", "edit", str(path), *score, "--append", "--evidence", "observed")

    meta = realm.meta(path)
    assert (meta["score"]["risk_reduction"], meta["evidence"]) == (5, ["static", "observed"])


def test_issue_edit_rejects_an_out_of_range_score(realm):
    path = realm.issue("Slow login")

    assert "risk_reduction '7' must be one of" in realm.refused(
        "issue", "edit", str(path), "--score", "risk_reduction=7"
    )


def test_issue_edit_has_no_status_option(realm):
    realm.refused("issue", "edit", str(realm.issue("Slow login")), "--status", "done")


def test_issue_transfer_moves_the_note(realm):
    realm.ok("project", "add", "web", "Web front end")

    out = realm.ok("issue", "transfer", str(realm.issue("Slow login")), "web")

    assert os.path.isfile(out)
    assert os.path.join("projects", "web") in out


# forge


def test_forge_check_with_an_error_exits_one(realm):
    (realm.root / "projects" / "api" / "issues" / "bad.md").write_text("---\ntype: story\n---\n# Bad\n")

    code, out, _ = realm.run("forge", "--check")

    assert code == 1
    assert "projects/api/issues/bad.md: error: type 'story'" in out


def test_forge_check_with_only_warnings_exits_zero(realm):
    realm.issue("Unscored", scored=False)
    realm.ok("forge")

    code, out, _ = realm.run("forge", "--check")

    assert code == 0
    assert "warning: no `## Done when`" in out


def test_forge_check_exits_one_while_roadmaps_are_stale(realm):
    realm.issue("One")

    stale = realm.run("forge", "--check")[0]
    realm.ok("forge")

    assert (stale, realm.run("forge", "--check")[0]) == (1, 0)


def test_forge_check_json_lists_findings(realm):
    realm.issue("Unscored", scored=False)

    code, data = realm.check()

    assert (code, data["version"], data["errors"]) == (0, 9, 0)
    assert data["findings"][0]["level"] == "warning"


def hand_note(realm, name):
    """A task written by hand, with no id yet."""
    note = realm.root / "projects" / "api" / "issues" / name
    note.parent.mkdir(parents=True, exist_ok=True)
    note.write_text(
        "---\ntype: task\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\nplan: now\n"
        "score:\n  business_value: 2\n  risk_reduction: 3\n  job_size: 2\n---\n\n# X\n"
    )


def test_forge_numbers_hand_written_notes_and_prints_them(realm):
    hand_note(realm, "x.md")

    out = realm.ok("forge")

    assert "numbered api:1 projects/api/issues/x.md -> 1-x.md" in out


def test_forge_json_lists_numbered_notes(realm):
    hand_note(realm, "x.md")

    assert realm.json("forge")["numbered"][0]["ref"] == "api:1"


def test_forge_check_with_a_note_to_number_exits_one(realm):
    realm.ok("forge")
    hand_note(realm, "y.md")

    assert realm.run("forge", "--check")[0] == 1


@pytest.fixture
def expired(realm):
    """api:1 closed in 2024, past the retention of HISTORY.md, and api:2 linking to it."""
    path = realm.issue("Ancient")
    realm.edit_text(path, "status: open", "status: done")
    realm.edit_text(path, f"since: {TODAY}", "since: 2024-01-01")
    linker = realm.issue("Linker")
    linker.write_text(linker.read_text() + "\nSee [it](1-ancient.md).\n")
    return path


def test_forge_keeps_expired_notes_without_prune(realm, expired):
    realm.ok("forge")

    assert expired.exists()


def test_forge_check_prune_lists_expired_notes_and_deletes_none(realm, expired):
    realm.ok("forge")

    code, out, _ = realm.run("forge", "--check", "--prune")

    assert code == 1
    assert "would delete expired projects/api/issues/1-ancient.md" in out
    assert expired.exists()


def test_forge_prune_deletes_expired_notes_and_lists_their_linkers(realm, expired):
    out = realm.ok("forge", "--prune")

    assert not expired.exists()
    assert "delete expired projects/api/issues/1-ancient.md" in out
    assert "  linked from projects/api/issues/2-linker.md" in out


# history


def test_history_since_lists_done_issues_with_their_outcome(realm):
    path = realm.issue("Done thing")
    realm.ok("issue", "close", str(path))
    path.write_text(path.read_text() + "Shipped.\n")

    out = realm.ok("history", "--since", "2026-12-01")

    assert "1 done: 1 task." in out
    assert "Shipped." in out


def test_history_bad_date_fails(realm):
    assert "YYYY-MM-DD" in realm.refused("history", "--since", "last-quarter")


def test_history_project_option_filters(realm):
    realm.ok("project", "add", "web", "Web front end")
    realm.ok("issue", "close", str(realm.issue("Mine")))
    realm.ok("issue", "close", str(realm.issue("Theirs", project="web")))

    out = realm.ok("history", "-p", "api")

    assert ("Mine" in out, "Theirs" in out) == (True, False)


def test_history_wontfix_option_adds_wontfix_issues(realm):
    realm.ok("issue", "close", str(realm.issue("Dropped")), "--wontfix")

    assert ("Dropped" in realm.ok("history"), "Dropped" in realm.ok("history", "--wontfix")) == (False, True)


# Hooks


@pytest.fixture
def forged(realm):
    realm.ok("forge")
    return realm


def post_edit(realm, path):
    return realm.hook("post-edit", {"tool_input": {"file_path": str(path)}})


def test_post_edit_invalid_note_exits_two_with_its_errors(forged):
    note = forged.root / "projects" / "api" / "issues" / "bad.md"
    note.write_text("---\ntype: story\n---\n# Bad\n")

    code, err = post_edit(forged, note)

    assert code == 2
    assert "type 'story'" in err


def test_post_edit_valid_note_passes(forged):
    assert post_edit(forged, forged.issue("Fine")) == (0, "")


def test_post_edit_file_outside_the_realm_passes(forged):
    other = forged.tmp / "elsewhere.md"
    other.write_text("---\ntype: story\n---\n")

    assert post_edit(forged, other)[0] == 0


def test_post_edit_of_a_project_file_passes(forged):
    project = forged.root / "projects" / "api" / "PROJECT.md"
    project.write_text(project.read_text() + "\nHand-written intro.\n")

    assert post_edit(forged, project) == (0, "")


@pytest.mark.parametrize(
    ("name", "old", "new"),
    [
        ("ROADMAP.md", "_None._", "| 1 | hand row |"),
        ("ROADMAP.md", "# api roadmap\n", "# api roadmap\n\nHand intro.\n"),
        ("HISTORY.md", "", "\nhand line\n"),
    ],
    ids=["inside a roadmap's generated block", "outside the block", "HISTORY.md"],
)
def test_post_edit_of_a_generated_file_exits_two(forged, name, old, new):
    path = forged.root / "projects" / "api" / name
    text = path.read_text()
    path.write_text(text.replace(old, new, 1) if old else text + new)

    code, err = post_edit(forged, path)

    assert code == 2
    assert "generated" in err


def test_stop_with_stale_roadmaps_exits_two(forged):
    forged.issue("New")

    code, err = forged.hook("stop", {"cwd": str(forged.tmp), "stop_hook_active": False})

    assert code == 2
    assert "muspel forge" in err


def test_stop_already_continuing_passes(forged):
    forged.issue("New")

    assert forged.hook("stop", {"cwd": str(forged.tmp), "stop_hook_active": True})[0] == 0


def test_stop_with_current_roadmaps_passes(forged):
    assert forged.hook("stop", {"cwd": str(forged.tmp), "stop_hook_active": False}) == (0, "")


def test_hook_with_input_that_is_not_json_passes(forged):
    assert forged.hook("stop", "not json")[0] == 0


def test_session_start_without_a_realm_prints_nothing(bare):
    assert bare.session_start(bare.tmp) == (0, "")


def test_session_start_in_an_unlinked_folder_without_your_realm_prints_nothing(realm):
    (realm.tmp / "config" / "muspel" / "config.toml").unlink()

    assert realm.session_start(realm.tmp) == (0, "")


def test_session_start_in_an_unlinked_folder_prints_the_realm_and_the_capture_rule(realm):
    code, out = realm.session_start(realm.tmp)

    assert code == 0
    assert str(realm.root) in out
    assert "before the turn ends, write each finding" in out
    assert "Now:" not in out


def test_session_start_in_a_linked_checkout_prints_the_project_and_its_now_list(realm):
    checkout = realm.linked_checkout("api")
    realm.ok("issue", "edit", str(realm.issue("First thing")), "--plan", "now")
    realm.ok("forge")

    out = realm.session_start(checkout)[1]

    assert "project `api`" in out
    assert "api:now:1 First thing" in out


@pytest.mark.parametrize(
    ("config", "present", "absent"),
    [
        ('[findings]\ncapture = "ask"\n', "offer to write them", "before the turn ends, write each finding"),
        ('[findings]\ncapture = "off"\n', None, "finding"),
    ],
    ids=["ask", "off"],
)
def test_session_start_capture_setting_changes_the_rule(realm, config, present, absent):
    (realm.root / "muspel.toml").write_text(config)

    out = realm.session_start(realm.tmp)[1]

    assert absent not in out
    assert present is None or present in out


def test_session_start_with_a_broken_config_prints_nothing(realm):
    (realm.root / "muspel.toml").write_text("[findings\n")

    assert realm.session_start(realm.tmp) == (0, "")


def test_json_of_issue_list_is_versioned(realm):
    realm.issue("One")

    assert json.loads(realm.ok("issue", "list", "--json"))["version"] == 9
