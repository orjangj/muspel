"""Evidence follows its note: the `<id>-<topic>` folders a note owns move with `issue transfer`, keeping links, and
go with `issue delete` and `forge --prune`."""

import pytest

from tests.helpers import TODAY

LOG = "timeout after 30 s\n"
EVIDENCE = "\n## Evidence\n\n- observed: [run](../evidence/1-retry/run.log)\n"
OTHER_LINK = "\nSee [the run](../evidence/1-retry/run.log).\n"


@pytest.fixture
def owner(realm):
    """api:1 Retry webhooks, which owns and links to evidence/1-retry/run.log; returns the log."""
    realm.issue("Retry webhooks")
    log = realm.root / "projects" / "api" / "evidence" / "1-retry" / "run.log"
    log.parent.mkdir(parents=True)
    log.write_text(LOG)
    realm.append("api:1", EVIDENCE)
    return log


def ignore_traces(realm, folder):
    """Make the realm a git repo that ignores *.trace, and put a trace in folder; returns it."""
    realm.git("init", "-q")
    (realm.root / ".gitignore").write_text("*.trace\n")
    trace = folder / "capture.trace"
    trace.write_text("bytes\n")
    return trace


# issue transfer


@pytest.fixture
def moving(realm, owner):
    """Project web with note web:1, and api:2 Alert on retries, which links to api:1's evidence; returns the log
    folder that web:2, as api:1 becomes, owns after a transfer."""
    realm.ok("project", "add", "web", "Frontend")
    realm.issue("Cache headers", project="web")
    realm.issue("Alert on retries")
    realm.append("api:2", OTHER_LINK)
    return realm.root / "projects" / "web" / "evidence" / "2-retry"


def transfer(realm):
    return realm.json("issue", "transfer", "api:1", "web")


def test_issue_transfer_moves_the_evidence_folder_under_the_new_id(realm, owner, moving):
    transfer(realm)

    assert (moving / "run.log").read_text() == LOG
    assert not owner.parent.exists()


def test_issue_transfer_keeps_the_moved_notes_links_to_its_evidence(realm, owner, moving):
    path = transfer(realm)["path"]

    assert "[run](../evidence/2-retry/run.log)" in realm.root.joinpath(path).read_text()


def test_issue_transfer_rewrites_other_notes_links_to_the_evidence(realm, owner, moving):
    transfer(realm)

    assert "[the run](../../web/evidence/2-retry/run.log)" in realm.note("api:2").read_text()


def test_issue_transfer_json_lists_the_evidence_files_as_written_and_removed(realm, owner, moving):
    result = transfer(realm)

    assert str(moving / "run.log") in result["written"]
    assert str(owner) in result["removed"]


def test_issue_transfer_moves_files_git_ignores_without_listing_them(realm, owner, moving):
    trace = ignore_traces(realm, owner.parent)

    result = transfer(realm)

    assert (moving / "capture.trace").is_file()
    assert str(moving / "capture.trace") not in result["written"] + result["removed"]
    assert str(trace) not in result["written"] + result["removed"]


def test_issue_transfer_leaves_evidence_without_the_notes_id_alone(realm, owner, moving):
    shared = realm.root / "projects" / "api" / "evidence" / "retry-design" / "notes.md"
    other = realm.root / "projects" / "api" / "evidence" / "11-other" / "a.log"
    for path in (shared, other):
        path.parent.mkdir(parents=True)
        path.write_text("x\n")

    transfer(realm)

    assert (shared.is_file(), other.is_file()) == (True, True)


def test_issue_transfer_keeps_links_inside_a_moved_analysis(realm, owner, moving):
    (owner.parent / "analysis.md").write_text("[log](run.log) backs [the alert](../../issues/2-alert-on-retries.md).\n")

    transfer(realm)

    text = (moving / "analysis.md").read_text()
    assert text == "[log](run.log) backs [the alert](../../../api/issues/2-alert-on-retries.md).\n"


def test_issue_transfer_leaves_check_without_evidence_findings(realm, owner, moving):
    transfer(realm)

    assert "names note" not in "".join(realm.run("forge", "--check")[1:])


def test_issue_merge_into_another_project_keeps_evidence_links(realm, owner, moving):
    realm.ok("issue", "merge", "api:2", "--into", "web:1")

    assert "[the run](../../api/evidence/1-retry/run.log)" in realm.note("web:1").read_text()


# issue delete and forge --prune


def link_from_another_note(realm):
    """api:2 Alert on retries, linking to api:1's evidence."""
    path = realm.issue("Alert on retries")
    realm.append("api:2", OTHER_LINK)
    return path


def test_issue_delete_removes_the_notes_evidence_folder_and_lists_its_files(realm, owner):
    (owner.parent / "analysis.md").write_text("[log](run.log) backs [the note](../../issues/1-retry-webhooks.md).\n")

    result = realm.json("issue", "delete", "api:1")

    assert not owner.parent.exists()
    assert str(owner) in result["removed"]


def test_issue_delete_removes_files_git_ignores_without_listing_them(realm, owner):
    trace = ignore_traces(realm, owner.parent)

    result = realm.json("issue", "delete", "api:1")

    assert not trace.exists()
    assert str(trace) not in result["removed"]


def test_issue_delete_fails_while_another_note_links_into_the_evidence(realm, owner):
    other = link_from_another_note(realm)

    assert other.name in realm.refused("issue", "delete", "api:1")
    assert (realm.note("api:1").exists(), owner.exists()) == (True, True)


def test_issue_delete_leaves_the_evidence_of_other_notes_alone(realm, owner):
    kept = realm.root / "projects" / "api" / "evidence" / "11-retry" / "run.log"
    kept.parent.mkdir(parents=True)
    kept.write_text("kept\n")

    realm.ok("issue", "delete", "api:1")

    assert kept.is_file()


@pytest.fixture
def expired(realm, owner):
    """api:1, closed in 2024: past the retention of HISTORY.md."""
    realm.edit_text(realm.note("api:1"), "status: open", "status: done")
    realm.edit_text(realm.note("api:1"), f"since: {TODAY}", "since: 2024-01-01")
    return owner


def test_forge_prune_removes_the_evidence_folder_of_an_expired_note(realm, expired):
    out = realm.ok("forge", "--prune")

    assert not expired.parent.exists()
    assert "  with evidence projects/api/evidence/1-retry" in out


def test_forge_check_prune_lists_the_evidence_folder_and_keeps_it(realm, expired):
    out = realm.run("forge", "--check", "--prune")[1]

    assert expired.exists()
    assert "  with evidence projects/api/evidence/1-retry" in out


def test_forge_prune_lists_notes_that_link_into_the_evidence(realm, expired):
    link_from_another_note(realm)

    out = realm.run("forge", "--prune")[1]

    assert "  linked from projects/api/issues/2-alert-on-retries.md" in out


def test_forge_prune_json_lists_the_evidence_folder_and_its_files(realm, expired):
    result = realm.json("forge", "--prune")

    assert result["evidence"] == {"projects/api/issues/1-retry-webhooks.md": ["projects/api/evidence/1-retry"]}
    assert str(expired) in result["removed"]
