"""`--json` output: every document names its realm, an unset value is null, and every row of a kind has the same keys.

docs/json.md shows the full output of each documented command, and tests/test_json_doc.py compares it; the tests
here cover the cases its examples do not show.
"""

import pytest

LISTS = [("list", "--all"), ("issue", "list", "--all")]
COMMANDS = [
    *LISTS,
    ("issue", "list", "--type", "epic", "--all", "--children"),
    ("issue", "list", "--status", "draft"),
    ("project", "list"),
    ("history",),
    ("forge",),
]
WRITES = [
    ("issue", "edit", "api:3", "--title", "Renamed"),
    ("issue", "merge", "api:3", "--into", "api:6"),
    ("issue", "delete", "api:6"),
]


@pytest.fixture
def notes(realm):
    """realm with scored epic api:1 and its child api:2, unscored task api:3, scored bug api:4 with evidence,
    closed feature api:5, and idea api:6."""
    realm.epic("Checkout")
    realm.issue("Pay by card", "--parent", "api:1")
    realm.issue("Bare task", scored=False)
    realm.issue("Scored bug", "--evidence", "static", type="bug")
    realm.issue("Shipped feature", type="feature")
    realm.ok("issue", "close", "api:5")
    realm.ok("issue", "new", "An idea", "-p", "api")
    return realm


def empty_strings(value, path=""):
    """The paths in value that hold an empty string."""
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in empty_strings(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [p for v in value for p in empty_strings(v, f"{path}[]")]
    return [path] if value == "" else []


def rows(realm, *args):
    """The issue rows of `args --json`, by ref."""
    return {row["ref"]: row for row in realm.json(*args)["issues"]}


@pytest.mark.parametrize("args", COMMANDS, ids=" ".join)
def test_json_output_holds_no_empty_string(notes, args):
    assert empty_strings(notes.json(*args)) == []


@pytest.mark.parametrize("args", LISTS, ids=" ".join)
def test_json_rows_have_the_same_keys_for_every_type_and_status(notes, args):
    keys = {tuple(row) for row in notes.json(*args)["issues"]}

    assert len(keys) == 1


@pytest.mark.parametrize("args", WRITES, ids=" ".join)
def test_json_of_a_writing_command_names_the_realm(notes, args):
    assert notes.json(*args)["realm"] == str(notes.root)


def test_list_epic_without_due_has_null_due(notes):
    assert rows(notes, "list")["api:1"]["due"] is None


def test_list_scored_epic_ranks_by_its_own_priority(notes):
    epic = rows(notes, "list")["api:1"]

    assert (epic["effective_priority"], epic["raised_by"]) == (epic["priority"], None)


def test_history_closed_issue_without_outcome_has_null_outcome(notes):
    assert rows(notes, "history")["api:5"]["outcome"] is None


def test_project_list_project_without_description_has_null_description(realm):
    realm.ok("project", "add", "web", "Web shop")
    realm.edit_text(realm.root / "projects" / "web" / "PROJECT.md", "description: Web shop\n", "")

    projects = {p["name"]: p for p in realm.json("project", "list")["projects"]}

    assert projects["web"]["description"] is None
