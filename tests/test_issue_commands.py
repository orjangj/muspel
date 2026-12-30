"""The `issue` commands on every kind of note: tasks, bugs, epics and drafts, which are untyped issues."""

from pathlib import Path

import pytest

PULL = "https://github.com/acme/api/pull/1"
OLD_TODO = "---\nid: 4\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\n---\n\n# Renew cert\n"


@pytest.fixture
def draft(realm):
    """api:1, a draft: an issue written with a title alone."""
    return Path(realm.ok("issue", "new", "Idea", "-p", "api"))


# Removed commands and folders


@pytest.mark.parametrize(
    ("args", "choice"),
    [
        (("epic", "list"), "epic"),
        (("draft", "list"), "draft"),
        (("todo", "list"), "todo"),
        (("issue", "move"), "move"),
        (("trial",), "trial"),
    ],
    ids=["epic", "draft", "todo", "issue move", "trial"],
)
def test_removed_command_is_an_invalid_choice(realm, args, choice):
    assert f"invalid choice: '{choice}'" in realm.refused(*args)


def test_check_note_left_in_a_todos_folder_is_an_error_naming_the_migration(realm):
    folder = realm.root / "projects" / "api" / "todos"
    folder.mkdir()
    (folder / "4-renew-cert.md").write_text(OLD_TODO)

    errors = realm.findings("error")

    assert any("scripts/migrate_realm.py" in m for m in errors), errors


# issue new


@pytest.mark.parametrize("field", ["blocked_by", "upstream"])
def test_issue_new_writes_an_empty_list_field_as_an_empty_list(realm, field):
    assert realm.meta(realm.issue("Gate"))[field] == []


def test_issue_new_bug_takes_comma_separated_evidence(realm):
    path = realm.issue("It hangs", "--evidence", "observed,static", type="bug")

    assert realm.meta(path)["evidence"] == ["observed", "static"]


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("It hangs", "--type", "bug"), "write a hypothesis as a draft"),
        (("Tidy", "--type", "task", "--evidence", "static"), "evidence is for bugs only"),
        (("It hangs", "--type", "bug", "--evidence", "assumed"), "['assumed'] not in"),
        (("Rework", "--type", "epic", "--blocked-by", PULL), "an epic has no parent, blockers"),
    ],
    ids=["bug without evidence", "task with evidence", "assumed evidence", "epic with a blocker"],
)
def test_issue_new_refuses_and_writes_no_note(realm, args, error):
    err = realm.refused("issue", "new", "-p", "api", *args)

    assert error in err
    assert list((realm.root / "projects" / "api" / "issues").glob("*.md")) == []


# issue edit


def test_issue_edit_type_bug_on_a_draft_without_evidence_fails_and_keeps_it_a_draft(realm, draft):
    assert "--evidence" in realm.refused("issue", "edit", "api:1", "--type", "bug")
    assert not realm.meta(draft)["type"]


def test_issue_edit_type_on_an_epic_fails(realm):
    realm.epic("Rework")

    assert "an epic stays an epic" in realm.refused("issue", "edit", "api:1", "--type", "task")


def test_issue_edit_due_and_score_change_an_epic(realm):
    path = realm.epic("Rework")

    realm.ok("issue", "edit", "api:1", "--due", "2027-02-01", "--score", "business_value=5")

    assert (str(realm.meta(path)["due"]), realm.meta(path)["score"]["business_value"]) == ("2027-02-01", 5)


def test_issue_edit_plan_on_an_epic_fails(realm):
    realm.epic("Rework")

    assert "an epic takes only" in realm.refused("issue", "edit", "api:1", "--plan", "now")


# issue close on a draft


def test_issue_close_on_a_draft_without_a_type_fails_naming_both_ways_out(realm, draft):
    err = realm.refused("issue", "close", "api:1")

    assert "muspel issue edit api:1 --type" in err
    assert "--wontfix" in err
    assert realm.meta(draft)["status"] == "open"


def test_issue_close_on_a_draft_without_an_id_names_its_path(realm, draft):
    realm.edit_text(draft, "id: 1\n", "id:\n")

    assert f"muspel issue edit {draft} --type" in realm.refused("issue", "close", str(draft))


@pytest.mark.parametrize(
    ("args", "flags", "status"),
    [((), ("--wontfix",), "wontfix"), (("--type", "task"), (), "done")],
    ids=["untyped, --wontfix", "typed"],
)
def test_issue_close_closes_a_draft(realm, args, flags, status):
    path = Path(realm.ok("issue", "new", "Idea", "-p", "api", *args))

    realm.ok("issue", "close", "api:1", *flags)

    assert realm.meta(path)["status"] == status


# issue list


@pytest.mark.parametrize(
    ("args", "error"),
    [(("--type", "epic", "--type", "bug"), "lists the epics alone"), (("--children",), "give it with --type epic")],
    ids=["epic with another type", "children without type epic"],
)
def test_issue_list_refuses(realm, args, error):
    assert error in realm.refused("issue", "list", *args)


def test_issue_list_type_epic_status_draft_lists_the_unscored_epics(realm):
    realm.epic("Scored")
    realm.epic("Unscored", scored=False)

    rows = realm.json("issue", "list", "--type", "epic", "--status", "draft")["issues"]

    assert [e["title"] for e in rows] == ["Unscored"]
