"""`muspel log` and `issue log` list snapshots, folding runs of small ones; `issue diff` shows a note's change.

The folding rules and the line format are unit tests in tests/test_snapshot_rules.py; these tests read them back
from a real realm.
"""

import itertools
from types import SimpleNamespace

import pytest

TIMES = ("2027-01-04T10:00:00", "2027-06-01T10:00:00", "2027-06-01T10:01:00", "2027-06-01T11:00:00")
TIMES += ("2027-06-01T12:00:00", "2027-06-01T13:00:00", "2027-06-01T13:01:00", "2027-06-01T13:02:00")
TIMES += ("2027-06-01T14:00:00", "2027-06-01T14:30:00")


@pytest.fixture(scope="module")
def logged(template, tmp_path_factory):
    """The module's realm, then at fixed times: api:2 planned; api:1 retitled and forged by session s-1; web:1
    written; api:2 transferred to web:2; api:3 written, planned and merged into api:1; api:1 edited twice by hand."""
    realm = template.copy(tmp_path_factory.mktemp("logged"))
    steps = iter(TIMES)
    with pytest.MonkeyPatch.context() as patch:

        def at():
            stamp = next(steps)
            patch.setenv("GIT_COMMITTER_DATE", stamp)
            patch.setenv("GIT_AUTHOR_DATE", stamp)

        at(), realm.ok("issue", "edit", "api:2", "--plan", "next")
        at(), realm.ok("issue", "edit", "api:1", "--title", "Renamed", session="s-1")
        at(), realm.ok("forge", session="s-1")
        at(), realm.ok("issue", "new", "Page", "-p", "web")
        at(), realm.ok("issue", "transfer", "api:2", "web")
        at(), realm.issue("Extra")
        at(), realm.ok("issue", "edit", "api:3", "--plan", "next")
        at(), realm.ok("issue", "merge", "api:3", "--into", "api:1")
        before_old = realm.head()
        at(), realm.append("api:1", "\nOld text.\n"), realm.ok("forge")
        at(), realm.append("api:1", "New text.\n"), realm.ok("forge")
    return SimpleNamespace(realm=realm, before_old=before_old)


def subjects(entries):
    return [e["subject"] for e in entries]


def test_log_lists_the_snapshots_newest_first_with_the_notes_each_touched(logged):
    entries = logged.realm.json("log")["entries"]

    assert entries[0]["commit"] == logged.realm.head()
    assert entries[-1]["subject"] == "realm init"
    merge = next(e for e in entries if e["subject"].startswith("issue merge"))
    assert sorted(merge["notes"]) == ["api:1", "api:3"]


def test_log_entry_of_a_transfer_names_the_old_and_the_new_reference(logged):
    entries = logged.realm.json("log")["entries"]

    transfer = next(e for e in entries if e["subject"].startswith("issue transfer"))
    assert sorted(transfer["notes"]) == ["api:2", "web:2"]


def test_log_folds_forge_into_the_change_of_its_session(logged):
    lines = logged.realm.ok("log").splitlines()

    assert any(line.endswith("  2027-06-01 10:00-10:01  issue edit: api:1 + forge  (2 snapshots)") for line in lines)


def test_log_all_shows_each_snapshot(logged):
    entries = logged.realm.json("log", "--all")["entries"]

    names = subjects(entries)
    assert ("forge", "issue edit: api:1") in set(itertools.pairwise(names))
    assert {len(e["commits"]) for e in entries} == {1}


def test_log_for_a_project_lists_only_snapshots_that_touched_it(logged):
    names = subjects(logged.realm.json("log", "-p", "web")["entries"])

    assert "issue new: web:1" in names
    assert "issue edit: api:3" not in names


def test_log_since_leaves_out_older_snapshots(logged):
    dates = {e["last"][:10] for e in logged.realm.json("log", "--since", "2027-03-01")["entries"]}

    assert dates == {"2027-06-01"}


def test_issue_log_follows_a_retitle_and_includes_notes_merged_into_it(logged):
    names = subjects(logged.realm.json("issue", "log", "api:1", "--all")["entries"])

    assert names[-1] == "issue new: api:1"
    assert {"issue edit: api:1", "issue edit: api:3"} <= set(names)
    assert "issue edit: api:2" not in names


def test_issue_log_follows_a_transfer_to_the_old_reference(logged):
    names = subjects(logged.realm.json("issue", "log", "web:2")["entries"])

    assert names[-1] == "issue new: api:2"


def test_issue_diff_shows_the_notes_last_change(logged):
    out = logged.realm.ok("issue", "diff", "api:1")

    assert "+New text." in out
    assert "+Old text." not in out


def test_issue_diff_since_a_snapshot_shows_every_change_after_it(logged):
    out = logged.realm.ok("issue", "diff", "api:1", "--since", logged.before_old)

    assert ("+Old text." in out, "+New text." in out) == (True, True)


def test_issue_diff_with_no_change_prints_nothing(logged):
    assert logged.realm.ok("issue", "diff", "api:1", "--since", logged.realm.head()) == ""


def test_issue_diff_includes_uncommitted_edits(logged, tmp_path):
    realm = logged.realm.copy(tmp_path)
    realm.append("api:1", "\nNot yet snapshotted.\n")

    out = realm.ok("issue", "diff", "api:1", "--since", realm.head())

    assert "+Not yet snapshotted." in out
