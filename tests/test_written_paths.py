"""A command that writes gives with `--json` the files it wrote and deleted, as absolute paths."""

import pytest


@pytest.fixture
def project_file(realm):
    return str(realm.root / "projects" / "api" / "PROJECT.md")


def test_issue_new_json_lists_the_note_and_the_project_file_that_counts_ids(realm, project_file):
    data = realm.json("issue", "new", "First", "-p", "api")

    path = str(realm.root / "projects" / "api" / "issues" / "1-first.md")
    assert (data["path"], sorted(data["written"]), data["removed"]) == (path, sorted([path, project_file]), [])


def test_issue_transfer_json_lists_the_moved_note_the_notes_that_link_to_it_and_the_target_project_file(realm):
    realm.ok("project", "add", "web", "Web")
    note = realm.issue("Move me")
    linker = realm.issue("Links to it")
    linker.write_text(linker.read_text() + f"\nSee [it]({note.name}).\n")
    untouched = realm.issue("Unrelated")

    data = realm.json("issue", "transfer", str(note), "web")

    web = realm.root / "projects" / "web"
    new = str(web / "issues" / note.name)
    written = sorted([new, str(linker), str(web / "PROJECT.md")])
    assert (data["path"], sorted(data["written"]), data["removed"]) == (new, written, [str(note)])
    assert str(untouched) not in data["written"]


def test_issue_edit_type_epic_json_lists_only_the_note_written_in_place(realm):
    old = realm.issue("Sensor bugs")
    realm.issue("CO2 drift", "--parent", str(old))

    data = realm.json("issue", "edit", str(old), "--type", "epic")

    assert (data["path"], data["written"], data["removed"]) == (str(old), [str(old)], [])


def test_issue_close_json_lists_the_note_and_the_issues_it_unblocks(realm):
    blocker = realm.issue("Blocker")
    waiter = realm.issue("Waiter", "--blocked-by", str(blocker))

    data = realm.json("issue", "close", str(blocker))

    assert (data["path"], data["written"], data["unblocked"]) == (str(blocker), [str(blocker)], [str(waiter)])


def test_issue_close_epic_json_lists_its_open_children(realm):
    epic = realm.epic("Goal")
    child = realm.issue("Child", "--parent", str(epic))

    data = realm.json("issue", "close", str(epic))

    assert data["open_children"] == [str(child)]


def test_issue_reopen_json_lists_the_note(realm):
    note = realm.issue("First")
    realm.ok("issue", "close", str(note))

    data = realm.json("issue", "reopen", str(note))

    assert (data["path"], data["written"]) == (str(note), [str(note)])


def test_project_add_json_gives_the_folder_and_lists_the_project_file(realm):
    data = realm.json("project", "add", "web", "Web app")

    web = realm.root / "projects" / "web"
    assert (data["path"], data["written"]) == (str(web), [str(web / "PROJECT.md")])


def test_project_edit_json_lists_the_project_file(realm, project_file):
    data = realm.json("project", "edit", "api", "--description", "The API")

    assert (data["path"], data["written"]) == (project_file, [project_file])


def test_project_link_json_lists_the_one_file_it_wrote(realm):
    folder = realm.tmp / "api-checkout"
    folder.mkdir()

    data = realm.json("project", "link", "api", str(folder))

    assert (len(data["written"]), data["removed"]) == (1, [])


def test_forge_check_prune_json_without_expired_notes_writes_nothing(realm):
    realm.issue("Current")
    realm.ok("forge")

    data = realm.json("forge", "--check", "--prune")

    assert (data["written"], data["removed"]) == ([], [])
