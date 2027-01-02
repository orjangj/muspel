"""Each writing command commits the files it wrote and removed as one snapshot; hooks commit an agent's hand
edits per turn, and `forge` commits what is left."""

import os
from unittest import mock

import pytest

from tests.conftest import git
from tests.helpers import TASK_SCORE
from tests.system.conftest import snapshot_realm


def test_each_writing_command_leaves_nothing_uncommitted(tmp_path):
    realm = snapshot_realm(tmp_path / "realm")
    (tmp_path / "shop").mkdir()
    steps = [
        ("project", "add", "shop", "Web shop"),
        ("project", "edit", "shop", "--description", "The web shop"),
        ("project", "link", "shop", str(tmp_path / "shop")),
        ("issue", "new", "First", "--type", "task", "-p", "api", *TASK_SCORE),
        ("issue", "new", "Second", "--type", "task", "-p", "api", *TASK_SCORE),
        ("issue", "new", "Third", "--type", "task", "-p", "api", *TASK_SCORE),
        ("issue", "new", "Goal", "--type", "epic", "-p", "api", "--score", "business_value=3"),
        ("forge",),
        ("issue", "edit", "api:1", "--plan", "now"),
        ("issue", "edit", "api:1", "--title", "First renamed"),
        ("issue", "edit", "api:2", "--type", "epic"),
        ("issue", "close", "api:1"),
        ("issue", "reopen", "api:1"),
        ("issue", "merge", "api:3", "--into", "api:1"),
        ("issue", "transfer", "api:1", "web"),
        ("issue", "delete", "web:1"),
        ("forge",),
    ]
    left = {}
    for step in steps:
        realm.ok(*step)
        left[" ".join(step[:2])] = realm.status()

    assert set(left.values()) == {""}, left


def test_issue_close_snapshot_names_the_command_the_note_and_the_session(realm):
    realm.ok("issue", "close", "api:1", session="s-1")

    assert realm.last() == "issue close: api:1"
    assert "muspel issue close api:1" in realm.last("%b")
    assert realm.last("%(trailers:key=Session,valueonly)") == "s-1"


def test_reading_command_makes_no_snapshot(realm):
    before = realm.head()

    realm.ok("issue", "list")

    assert realm.head() == before


def test_failed_snapshot_warns_and_keeps_the_exit_code(realm):
    realm.git("checkout", "-q", "--detach")

    code, _, err = realm.run("issue", "new", "Third", "-p", "api")

    assert code == 0
    assert "warning: no snapshot taken" in err


# Hand edits: the post-edit hook records them, the Stop and SessionEnd hooks commit them per session.


@pytest.fixture(scope="module")
def forged(template, tmp_path_factory):
    """The module's realm with its roadmaps forged, so that only the test's own edits are left."""
    forged = template.copy(tmp_path_factory.mktemp("forged"))
    forged.ok("forge")
    return forged


@pytest.fixture
def edited(forged, tmp_path):
    return forged.copy(tmp_path)


def edit(realm, ref, session="s-1"):
    path = realm.append(ref, "\nMore text.\n")
    code, err = realm.hook("post-edit", {"session_id": session, "tool_input": {"file_path": str(path)}})
    assert code == 0, err


def stop(realm, session="s-1", **extra):
    return realm.hook("stop", {"session_id": session, "cwd": str(realm.tmp), **extra})


def test_stop_commits_the_turns_hand_edits_as_one_snapshot_of_the_session(edited):
    edit(edited, "api:1")
    edit(edited, "api:2")

    assert stop(edited) == (0, "")

    assert edited.last() == "edit: api:1, api:2"
    assert edited.last("%(trailers:key=Session,valueonly)") == "s-1"
    assert edited.status() == ""


def test_stop_with_no_hand_edits_makes_no_snapshot(edited):
    before = edited.head()

    stop(edited)

    assert edited.head() == before


def test_stop_leaves_another_sessions_edits_to_that_session(edited):
    edit(edited, "api:1", session="s-1")
    edit(edited, "api:2", session="s-2")

    stop(edited, session="s-1")

    assert edited.last() == "edit: api:1"
    assert edited.note("api:2").name in edited.status()


def test_stop_that_sends_claude_back_to_forge_commits_at_the_next_stop(edited):
    edit(edited, "api:1")
    edited.ok("issue", "new", "Third", "-p", "api")
    before = edited.head()

    assert (stop(edited)[0], edited.head()) == (2, before)
    stop(edited, stop_hook_active=True)

    assert edited.last() == "edit: api:1"


def test_session_end_commits_what_the_session_left(edited):
    edit(edited, "api:1")

    assert edited.hook("session-end", {"session_id": "s-1", "cwd": str(edited.tmp)}) == (0, "")

    assert edited.last() == "edit: api:1"


def test_post_edit_outside_a_realm_with_snapshots_records_nothing(edited):
    outside = edited.tmp / "elsewhere.md"
    outside.write_text("text\n")

    code, _ = edited.hook("post-edit", {"session_id": "s-1", "tool_input": {"file_path": str(outside)}})

    assert code == 0
    assert not (edited.root / ".git" / "muspel").exists()


# forge


def edit_outside(realm, ref="api:2"):
    realm.append(ref, "\nFrom an editor.\n")


def test_forge_commits_the_sessions_edits_then_edits_outside_muspel_then_its_own_files(edited):
    edited.env["CLAUDE_CODE_SESSION_ID"] = "s-1"
    edit(edited, "api:1")
    edit_outside(edited)
    edited.ok("issue", "new", "Third", "-p", "api")
    before = len(edited.subjects())

    edited.ok("forge")

    subjects = edited.subjects()
    assert subjects[: len(subjects) - before] == ["forge", "edit outside muspel: api:2", "edit: api:1"]
    assert edited.status() == ""


def test_forge_leaves_a_temp_file_of_another_muspel_command_out_of_its_snapshot(edited):
    temp = edited.note("api:2").parent / f".{edited.note('api:2').name}.muspel-a1b2c3.tmp"
    temp.write_text("half a note")
    edit_outside(edited)

    edited.ok("forge")

    assert edited.git("log", "-1", "--name-only", "--format=", "--grep=^edit outside muspel").splitlines() == [
        str(edited.note("api:2").relative_to(edited.root))
    ]
    assert edited.status() == f"?? {temp.relative_to(edited.root)}"


HAND_NOTE = "---\ntype: task\nstatus: open\nsince: 2027-01-01\ncreated: 2027-01-01\nplan: backlog\n---\n\n# Hand note\n"


def test_forge_that_numbers_a_hand_written_note_commits_the_project_file_and_leaves_nothing(edited):
    edited.write("projects/api/issues/hand.md", HAND_NOTE)
    edited.ok("forge")

    data = edited.json("forge")

    assert "projects/api/PROJECT.md" in edited.git("log", "-1", "--name-only", "--format=", "--grep=^forge").split()
    assert (edited.status(), data["snapshots"]) == ("", [])


def test_forge_json_lists_its_snapshots_with_the_message_in_their_body(edited):
    edit_outside(edited)

    data = edited.json("forge", "-m", "Tidy the notes")

    assert [s["subject"] for s in data["snapshots"]] == ["edit outside muspel: api:2"]
    assert data["snapshots"][0]["commit"] == edited.head()
    assert "Tidy the notes" in edited.last("%b")


def test_forge_leaves_a_file_the_user_staged(edited):
    (edited.root / "draft.md").write_text("mine\n")
    edited.git("add", "draft.md")
    edit_outside(edited)

    edited.ok("forge")

    assert edited.status() == "A  draft.md"


def test_forge_takes_edits_of_a_session_that_ended_long_ago_as_outside_muspel(edited):
    edit(edited, "api:1", session="gone")
    pending = edited.root / ".git" / "muspel" / "pending" / "gone"
    os.utime(pending, (0, 0))

    edited.ok("forge")

    assert "edit outside muspel: api:1" in edited.subjects()
    assert edited.status() == ""
    assert not pending.exists()


def test_forge_with_an_error_in_a_note_commits_nothing(edited):
    note = edited.note("api:2")
    note.write_text(note.read_text().replace("type: task", "type: nonsense"))
    before = edited.head()

    edited.run("forge")

    assert edited.head() == before


def test_forge_check_commits_nothing(edited):
    edit_outside(edited)
    before = edited.head()

    edited.run("forge", "--check")

    assert edited.head() == before


# A realm without snapshots


@pytest.fixture
def plain(bare):
    return bare.init("--no-snapshots")


def test_forge_json_in_a_realm_without_snapshots_gives_null_snapshots(plain):
    assert plain.json("forge")["snapshots"] is None


def test_command_in_a_realm_without_snapshots_runs_no_git(plain):
    with mock.patch("subprocess.run", side_effect=AssertionError("git ran")):
        plain.ok("issue", "new", "First", "-p", "api")

    assert not (plain.root / ".git").exists()


def test_issue_new_with_git_dir_of_another_repo_commits_to_the_realm(realm, tmp_path, monkeypatch):
    other = tmp_path / "other"
    other.mkdir()
    git(other, "init", "-q")
    git(
        other,
        "-c",
        "user.name=Other",
        "-c",
        "user.email=other@example.com",
        "commit",
        "-q",
        "--allow-empty",
        "-m",
        "base",
    )
    other_head, realm_head = git(other, "rev-parse", "HEAD"), realm.head()
    with monkeypatch.context() as patch:
        patch.setenv("GIT_DIR", str(other / ".git"))
        patch.setenv("GIT_WORK_TREE", str(other))

        realm.ok("issue", "new", "Third", "--type", "task", "-p", "api", *TASK_SCORE)

    assert (git(other, "rev-parse", "HEAD"), realm.head() != realm_head) == (other_head, True)
