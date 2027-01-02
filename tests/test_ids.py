"""Note ids: each project numbers its notes 1, 2, 3, ..., names them `<id>-<slug>.md`, and readers name a note by
its reference `api:1`."""

import pytest

from muspel.model import parse_note
from muspel.note.create import new_epic, new_issue
from muspel.note.move import transfer_issue
from tests.helpers import TODAY


@pytest.fixture
def two(realm):
    """A realm with projects api and web."""
    realm.ok("project", "add", "web", "Frontend")
    return realm


def issue(realm, title, project="api"):
    """A task written in-process."""
    return new_issue(realm.tree, project, "task", title, TODAY)


def hand_note(realm, slug, project="api", **meta):
    """A note written by hand, with no id unless meta gives one."""
    return realm.write_issue(project, slug, **{"id": None, **meta})


def next_id(realm, project="api"):
    return parse_note((realm.root / "projects" / project / "PROJECT.md").read_text())[0]["next_id"]


# New notes


def test_new_issue_first_in_a_project_has_id_one_as_its_first_key(two):
    assert issue(two, "Fix login").read_text().startswith("---\nid: 1\n")


def test_new_issue_and_new_epic_share_one_number_space(two):
    first = issue(two, "Fix login")

    second = new_epic(two.tree, "api", "Login rework", TODAY)

    assert [two.meta(p)["id"] for p in (first, second)] == [1, 2]


def test_new_issue_stores_the_next_id_in_the_project_file(two):
    issue(two, "Fix login")

    issue(two, "Fix logout")

    assert next_id(two) == 3


def test_new_issue_ids_count_per_project(two):
    issue(two, "Fix login")

    assert two.meta(issue(two, "Fix home page", project="web"))["id"] == 1


def test_new_issue_without_a_stored_counter_follows_the_highest_id(two):
    hand_note(two, "7-old", id=7)

    assert two.meta(issue(two, "Fix login"))["id"] == 8


def test_new_issue_never_reuses_the_id_of_a_deleted_note(two):
    issue(two, "Fix login")
    issue(two, "Fix logout").unlink()

    assert two.meta(issue(two, "Fix signup"))["id"] == 3


# check


def test_check_id_that_is_not_a_positive_number_is_an_error(two):
    hand_note(two, "x", id="x")

    assert "id 'x' must be a whole number, at least 1" in two.findings("error")


def test_check_duplicate_id_in_a_project_warns_on_both_notes(two):
    hand_note(two, "1-a", id=1)
    hand_note(two, "1-b", id=1)

    assert two.findings("warning").count("id 1 is also used by another note in api") == 2


def test_check_same_id_in_two_projects_passes(two):
    hand_note(two, "1-a", id=1)
    hand_note(two, "1-b", project="web", id=1)

    assert two.findings("warning") == []


def test_check_id_at_or_above_next_id_is_a_warning(two):
    issue(two, "Fix login")
    hand_note(two, "2-b", id=2)

    assert "id 2 is not below next_id 2 in PROJECT.md; a new note can take it" in two.findings("warning")


# References on the command line


def test_list_json_row_has_the_id_and_the_reference(realm):
    realm.issue("Fix login")

    row = realm.json("list")["issues"][0]

    assert (row["id"], row["ref"]) == (1, "api:1")


def test_reference_to_a_missing_id_fails(realm):
    assert "no note api:9" in realm.refused("issue", "close", "api:9")


# issue transfer


def test_transfer_issue_gives_the_next_id_of_the_target_project(two):
    issue(two, "Fix home page", project="web")
    path = issue(two, "Fix login")
    note = next(i for i in two.tree.issues() if i.path == path)

    new = transfer_issue(two.tree, note, "web")

    assert (new.name, two.meta(new)["id"]) == ("2-fix-login.md", 2)


@pytest.mark.parametrize(
    ("label", "expected"),
    [("api:1", "web:1"), ("the slow page", "the slow page"), ("api:2", "api:2")],
    ids=["the old reference", "a title", "another reference"],
)
def test_issue_transfer_relabels_only_a_link_labelled_with_the_old_reference(two, label, expected):
    moved = two.issue("Slow page")
    two.issue("Links to it")
    linker = two.append("api:2", f"\nSee [{label}]({moved.name}).\n")

    two.ok("issue", "transfer", "api:1", "web")

    assert f"See [{expected}](../../web/issues/1-slow-page.md)." in linker.read_text()
