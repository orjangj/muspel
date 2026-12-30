"""`issue show --at` prints a note as a snapshot held it; `issue restore` brings its text back."""

import datetime
from types import SimpleNamespace

import pytest

from tests.system.conftest import Realm

NO_SNAPSHOTS = "this realm keeps no snapshots; run `muspel realm init` to start them"


@pytest.fixture(scope="module")
def history(template, tmp_path_factory):
    """The module's realm after api:1 was edited twice, api:3 deleted with its evidence, and api:2 transferred to
    web:1, with the snapshot before each step."""
    realm = template.copy(tmp_path_factory.mktemp("history"))
    realm.append("api:1", "\nOld text.\n")
    realm.ok("forge")
    old = realm.head()
    note = realm.note("api:1")
    note.write_text(note.read_text().replace("Old text.", "New text."))
    realm.ok("forge")
    realm.issue("Third")
    evidence = realm.root / "projects" / "api" / "evidence" / "3-trace" / "notes.md"
    evidence.parent.mkdir(parents=True)
    evidence.write_text("trace notes\n")
    realm.ok("forge")
    third = realm.note("api:3").read_text()
    before_delete = realm.head()
    realm.ok("issue", "delete", "api:3")
    before_transfer = realm.head()
    realm.ok("issue", "transfer", "api:2", "web")
    return SimpleNamespace(
        realm=realm,
        old=old,
        third=third,
        evidence=evidence,
        before_delete=before_delete,
        before_transfer=before_transfer,
    )


@pytest.fixture
def copy(history, tmp_path):
    """A copy of the history realm, for a test that writes."""
    return history.realm.copy(tmp_path)


def test_show_at_a_snapshot_prints_the_note_as_it_was(history):
    sha = history.old[:7]

    out = history.realm.ok("issue", "show", "api:1", "--at", sha)

    assert out.startswith(f"{history.realm.note('api:1')} at {sha}")
    assert "Old text." in out
    assert "New text." not in out


def test_show_at_today_prints_the_latest_snapshot(history):
    out = history.realm.ok("issue", "show", "api:1", "--at", datetime.date.today().isoformat())

    assert "New text." in out


def test_show_at_finds_a_deleted_note_by_its_reference(history):
    out = history.realm.ok("issue", "show", "api:3", "--at", history.before_delete)

    assert "# Third" in out


def test_show_at_finds_a_transferred_note_under_its_new_reference(history):
    out = history.realm.ok("issue", "show", "web:1", "--at", history.before_transfer)

    assert out.startswith(f"{history.realm.root / 'projects' / 'api' / 'issues'}/2-second.md at")


@pytest.mark.parametrize(
    ("args", "error"),
    [
        (("issue", "show", "api:1", "--at", "2000-01-01"), "no snapshot on or before 2000-01-01"),
        (("issue", "show", "api:1", "--at", "deadbeef"), "no snapshot 'deadbeef'"),
        (("issue", "restore", "api:1"), "api:1 exists; give --at"),
        (("issue", "restore", "api:9"), "api:9 is in no snapshot of this realm"),
    ],
    ids=["date before every snapshot", "unknown snapshot", "live note without --at", "unknown note"],
)
def test_show_at_and_restore_refuse_what_no_snapshot_holds(history, args, error):
    assert error in history.realm.refused(*args)


def test_show_at_a_snapshot_before_the_note_existed_fails(history):
    first = history.realm.git("rev-list", "--max-parents=0", "HEAD")

    err = history.realm.refused("issue", "show", "api:1", "--at", first)

    assert f"api:1 is not in snapshot {first[:7]}" in err


def test_restore_of_a_live_note_writes_its_old_body_under_its_current_frontmatter_as_a_snapshot(copy, history):
    copy.ok("issue", "close", "api:1")

    data = copy.json("issue", "restore", "api:1", "--at", history.old)

    text = copy.note("api:1").read_text()
    assert ("Old text." in text, "New text." in text, "status: done" in text) == (True, False, True)
    assert data["written"] == [str(copy.note("api:1"))]
    assert copy.last() == "issue restore: api:1"
    assert copy.last("%(trailers:key=Restored-from,valueonly)") == history.old
    assert copy.status() == ""


def test_restore_brings_a_deleted_note_back_as_it_was_with_its_evidence(copy, history):
    copy.ok("issue", "restore", "api:3")

    assert copy.note("api:3").read_text() == history.third
    assert (copy.root / history.evidence.relative_to(history.realm.root)).read_text() == "trace notes\n"
    assert copy.status() == ""


def test_restore_refuses_a_merged_note(copy):
    copy.ok("issue", "merge", "web:1", "--into", "api:1")

    err = copy.refused("issue", "restore", "web:1")

    assert f"web:1 was merged into api:1 on {datetime.date.today().isoformat()}; its text is there" in err
    assert not list((copy.root / "projects" / "web" / "issues").glob("1-*.md"))


@pytest.mark.parametrize(
    "args",
    [
        ("issue", "show", "api:1", "--at", "HEAD"),
        ("issue", "restore", "api:1", "--at", "HEAD"),
        ("log",),
        ("issue", "log", "api:1"),
        ("issue", "diff", "api:1"),
    ],
)
def test_snapshot_commands_in_a_realm_without_snapshots_refuse(tmp_path, args):
    realm = Realm(tmp_path)
    realm.ok("realm", "init", "--no-snapshots", str(realm.root))
    realm.ok("project", "add", "api", "Backend API")
    realm.ok("issue", "new", "First", "-p", "api")

    assert NO_SNAPSHOTS in realm.refused(*args)
