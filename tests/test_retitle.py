"""`issue edit --title` sets a note's heading, and its file name follows unless --keep-name."""

from pathlib import Path

import pytest


@pytest.fixture
def gate(realm):
    """api:1 Old gate, and api:2 Waiter, blocked by it and linking to it."""
    gate = realm.issue("Old gate")
    realm.issue("Waiter", "--blocked-by", str(gate))
    realm.append("api:2", f"\nSee [the gate]({gate.name}).\n")
    return gate


def test_issue_edit_title_sets_the_heading_and_renames_the_file(realm, gate):
    out = realm.ok("issue", "edit", "api:1", "--title", "New gate")

    assert out == str(gate.with_name("1-new-gate.md"))
    assert "\n# New gate\n" in gate.with_name("1-new-gate.md").read_text()
    assert not gate.exists()


def test_issue_edit_title_rewrites_links_and_keeps_blockers(realm, gate):
    realm.ok("issue", "edit", "api:1", "--title", "New gate")

    text = realm.note("api:2").read_text()
    assert "blocked_by: [api:1]" in text
    assert "[the gate](1-new-gate.md)" in text


def test_issue_edit_title_keep_name_keeps_the_file(realm, gate):
    realm.ok("issue", "edit", "api:1", "--title", "New gate", "--keep-name")

    assert "\n# New gate\n" in gate.read_text()


def test_issue_edit_same_title_changes_nothing(realm, gate):
    before = gate.read_text()

    realm.ok("issue", "edit", "api:1", "--title", "Old gate")

    assert gate.read_text() == before


@pytest.mark.parametrize("title", [" ", "One\nTwo"], ids=["empty", "two lines"])
def test_issue_edit_title_fails_and_writes_nothing(realm, gate, title):
    before = gate.read_text()

    assert "title" in realm.refused("issue", "edit", "api:1", "--title", title)
    assert gate.read_text() == before


def test_issue_edit_title_json_lists_written_and_removed(realm, gate):
    data = realm.json("issue", "edit", "api:1", "--title", "New gate")

    assert data["path"].endswith("1-new-gate.md")
    assert str(gate) in data["removed"]
    assert str(realm.note("api:2")) in data["written"]


def test_issue_edit_title_of_an_epic_renames_it_and_keeps_its_childrens_parent(realm, gate):
    realm.epic("Old epic")
    child = realm.issue("Child", "--parent", "api:3")

    realm.ok("issue", "edit", "api:3", "--title", "New epic")

    assert realm.note("api:3").name == "3-new-epic.md"
    assert "parent: api:3" in child.read_text()


UNTOUCHED = "[outside](../../../../../outside.md) `[code](2-waiter.md)` [web](https://example.com)"


def test_issue_transfer_leaves_links_outside_the_realm_in_code_and_urls_as_written(realm, gate):
    realm.ok("project", "add", "web", "Web")
    realm.append("api:1", f"\n{UNTOUCHED}\n")

    moved = realm.ok("issue", "transfer", "api:1", "web")

    assert f"\n{UNTOUCHED}\n" in Path(moved).read_text()


def test_issue_edit_title_rewrites_an_absolute_link_to_the_note(realm, gate):
    realm.append("api:2", f"\nAlso [the gate]({gate}).\n")

    realm.ok("issue", "edit", "api:1", "--title", "New gate")

    assert f"[the gate]({gate.with_name('1-new-gate.md')})" in realm.note("api:2").read_text()
