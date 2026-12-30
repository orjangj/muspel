"""Epics are issues of type epic in the issues folder, and every issue has the same frontmatter."""

from pathlib import Path

import pytest

from muspel.model import FIELDS, parse_note

OLD_NOTE = "---\nid: 9\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\ndue:\n---\n\n# Old\n"
BUG = ("--evidence", "static")


def keys(path):
    return list(parse_note(path.read_text())[0])


# Frontmatter


@pytest.mark.parametrize(
    "args",
    [("--type", "epic"), ("--type", "task"), ("--type", "bug", *BUG), ()],
    ids=["epic", "task", "bug", "draft"],
)
def test_issue_new_writes_every_field_in_order(realm, args):
    path = Path(realm.ok("issue", "new", "Login rework", "-p", "api", *args))

    assert keys(path) == list(FIELDS)


def test_check_bug_with_assumed_evidence_is_an_error_that_names_the_way_out(realm):
    path = realm.issue("Login fails", *BUG, type="bug")
    realm.edit_text(path, "evidence: [static]\n", "evidence: [assumed]\n")

    assert (
        "evidence `assumed` is gone: set what was checked with `muspel issue edit --evidence`, one or more of "
        "['static', 'observed', 'reproduced']"
    ) in realm.findings("error")


@pytest.mark.parametrize(
    ("old", "new", "error"),
    [
        ("plan:\n", "plan: now\n", "an epic has no plan"),
        ("evidence: []\n", "evidence: [static]\n", "evidence is for bugs only"),
        ("parent:\n", "parent: 1-platform.md\n", "an epic has no parent"),
    ],
    ids=["plan", "evidence", "parent"],
)
def test_check_epic_with_a_field_only_issues_have_is_an_error(realm, old, new, error):
    realm.epic("Platform")
    realm.edit_text(realm.epic("Login rework"), old, new)

    assert error in realm.findings("error")


@pytest.mark.parametrize("folder", ["epics", "drafts"])
def test_check_note_left_in_an_old_folder_is_an_error_naming_the_migration(realm, folder):
    old = realm.root / "projects" / "api" / folder / "9-old.md"
    old.parent.mkdir()
    old.write_text(OLD_NOTE)

    errors = realm.findings("error")

    assert any("scripts/migrate_realm.py" in m for m in errors), errors


# Reading epics


def test_tree_reads_epics_from_the_issues_folder_and_not_as_issues(realm):
    path = realm.epic("Login rework")

    tree = realm.tree

    assert [e.path for e in tree.epics()] == [path]
    assert path not in [i.path for i in tree.issues()]


@pytest.mark.parametrize(
    ("args", "titles"),
    [((), ["Rotate keys"]), (("--type", "epic"), ["Login rework"])],
    ids=["issue list", "type epic"],
)
def test_issue_list_lists_issues_and_epics_apart(realm, args, titles):
    epic = realm.epic("Login rework")
    realm.issue("Rotate keys", "--parent", str(epic))

    rows = realm.json("issue", "list", *args)["issues"]

    assert [r["title"] for r in rows] == titles


def test_check_issue_with_an_epic_parent_has_no_errors(realm):
    realm.issue("Rotate keys", "--parent", str(realm.epic("Login rework")))

    assert realm.findings("error") == []


# Turning an issue into an epic


def test_issue_edit_type_epic_on_a_bug_keeps_the_path_and_clears_what_an_epic_has_not(realm):
    path = realm.issue("Login fails", *BUG, type="bug")

    out = realm.ok("issue", "edit", str(path), "--type", "epic")

    meta = realm.meta(path)
    assert out == str(path)
    assert (meta["type"], meta["subtype"], meta["evidence"], meta["plan"], meta["score"]) == ("epic", "", [], "", "")
    assert keys(path) == list(FIELDS)
