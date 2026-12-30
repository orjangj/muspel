"""`issue delete` removes a note nothing names; `issue merge NOTE --into OTHER` moves NOTE's text into OTHER, which
keeps its own fields, and points what named NOTE at OTHER."""

import pytest

UPSTREAM = "https://github.com/acme/api/issues/7"
MERGED = "Merged from Gone (2026-12-17)"


def notes(realm):
    return sorted(p.name for p in (realm.root / "projects" / "api" / "issues").glob("*.md"))


# issue delete


@pytest.mark.parametrize("kind", ["issue", "epic"])
def test_issue_delete_removes_the_note(realm, kind):
    getattr(realm, kind)("Noise")

    realm.ok("issue", "delete", "api:1")

    assert notes(realm) == []


def test_issue_delete_json_lists_the_removed_file(realm):
    realm.issue("Noise")

    assert realm.json("issue", "delete", "api:1")["removed"][0].endswith("1-noise.md")


def test_issue_delete_of_a_blocker_fails_naming_the_blocked_note(realm):
    realm.issue("Waiter", "--blocked-by", str(realm.issue("Gate")))

    assert "2-waiter.md" in realm.refused("issue", "delete", "api:1")
    assert notes(realm) == ["1-gate.md", "2-waiter.md"]


def test_issue_delete_of_a_note_linked_from_prose_fails_naming_the_linker(realm):
    realm.issue("Target")
    realm.issue("Other")
    realm.append("api:2", "\nSee [it](1-target.md).\n")

    assert "2-other.md" in realm.refused("issue", "delete", "api:1")


def test_issue_delete_of_an_epic_with_children_fails_naming_the_child(realm):
    realm.issue("Child", "--parent", str(realm.epic("Group")))

    assert "2-child.md" in realm.refused("issue", "delete", "api:1")


def test_issue_delete_of_a_note_linked_only_from_generated_files_removes_it(realm):
    realm.issue("Noise")
    realm.ok("forge")

    realm.ok("issue", "delete", "api:1")

    assert notes(realm) == []


# issue merge


@pytest.fixture
def pair(realm):
    """api:1 Keep and api:2 Gone, whose text holds a line only it has."""
    keep, gone = realm.issue("Keep"), realm.issue("Gone")
    realm.append("api:2", "\nDetail only in gone.\n")
    return keep, gone


def test_issue_merge_appends_the_text_under_a_merged_heading_and_removes_the_note(realm, pair):
    keep, gone = pair

    realm.ok("issue", "merge", "api:2", "--into", "api:1")

    assert f"## {MERGED}" in keep.read_text()
    assert "Detail only in gone." in keep.read_text()
    assert not gone.exists()


def test_issue_merge_points_the_kept_notes_link_to_the_merged_section(realm, pair):
    realm.append("api:1", "\nRelated: [gone](2-gone.md#detail).\n")

    realm.ok("issue", "merge", "api:2", "--into", "api:1")

    assert "[gone](#merged-from-gone-2026-12-17)" in pair[0].read_text()


def test_issue_merge_repoints_links_and_blockers_of_other_notes(realm, pair):
    waiter = realm.issue("Waiter", "--blocked-by", str(pair[1]))
    realm.append("api:3", "\nSee [gone](2-gone.md).\n")

    realm.ok("issue", "merge", "api:2", "--into", "api:1")

    assert "blocked_by: [api:1]" in waiter.read_text()
    assert "[gone](1-keep.md)" in waiter.read_text()


def test_issue_merge_drops_a_blocker_that_would_block_itself(realm, pair):
    realm.ok("issue", "edit", "api:1", "--append", "--blocked-by", "api:2")

    realm.ok("issue", "merge", "api:2", "--into", "api:1")

    assert realm.meta(pair[0]).get("blocked_by") in (None, "", [])


def test_issue_merge_carries_the_merged_notes_blockers(realm, pair):
    realm.ok("issue", "edit", "api:2", "--append", "--blocked-by", str(realm.issue("Gate")))

    realm.ok("issue", "merge", "api:2", "--into", "api:1")

    assert realm.meta(pair[0])["blocked_by"] == ["api:3"]


def test_issue_merge_lists_the_upstream_link_in_the_text(realm, pair):
    realm.ok("issue", "edit", "api:2", "--upstream", UPSTREAM)

    realm.ok("issue", "merge", "api:2", "--into", "api:1")

    assert f"Upstream: {UPSTREAM}" in pair[0].read_text()


def test_issue_merge_json_lists_written_and_removed(realm, pair):
    data = realm.json("issue", "merge", "api:2", "--into", "api:1")

    assert data["path"].endswith("1-keep.md")
    assert data["removed"][0].endswith("2-gone.md")


def test_issue_merge_into_itself_fails(realm, pair):
    realm.refused("issue", "merge", "api:1", "--into", "api:1")


def test_issue_merge_of_a_task_into_an_epic_fails_and_keeps_the_task(realm, pair):
    realm.epic("Chore")

    assert "merge like into like" in realm.refused("issue", "merge", "api:2", "--into", "api:3")
    assert pair[1].exists()


def test_issue_merge_of_a_draft_into_an_epic_appends_its_text(realm):
    epic = realm.epic("Rework")
    realm.ok("issue", "new", "Idea", "-p", "api")

    realm.ok("issue", "merge", "api:2", "--into", "api:1")

    assert "## Merged from Idea" in epic.read_text()


def test_issue_merge_of_an_epic_repoints_its_children(realm):
    realm.epic("Epic A")
    child = realm.issue("Child", "--parent", str(realm.epic("Epic B")))

    realm.ok("issue", "merge", "api:2", "--into", "api:1")

    assert "parent: api:1" in child.read_text()
