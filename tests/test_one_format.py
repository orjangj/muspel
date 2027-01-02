"""muspel reads and writes one format: a note that does not match it is an error that names the fix, and forge
writes nothing while one is there."""

import pytest

PR = "https://github.com/acme/api/pull/7"


@pytest.fixture
def forged(realm):
    """realm, forged, with api:1 and api:2."""
    realm.issue("Gate")
    realm.issue("Waiter")
    realm.ok("forge")
    return realm


def forge_refuses(realm, message):
    """forge exits 1 with message among its errors, and changes no file of the realm."""
    before = {p: p.read_bytes() for p in realm.root.rglob("*") if p.is_file()}

    code, out, _ = realm.run("forge")

    after = {p: p.read_bytes() for p in realm.root.rglob("*") if p.is_file()}
    assert (code, message in out, after) == (1, True, before)


def test_forge_refuses_a_note_without_an_id(forged):
    forged.write_issue("api", "hand", id=None)

    forge_refuses(forged, "has no id; write notes with `muspel issue new`")


def test_forge_refuses_a_file_in_issues_without_frontmatter(forged):
    forged.write("projects/api/issues/plain.md", "# Plain\n")

    forge_refuses(forged, "no frontmatter; write notes with `muspel issue new`")


def test_forge_refuses_an_upstream_that_is_not_a_list(forged):
    forged.edit_text(forged.note("api:1"), "upstream: []", f"upstream: {PR}")

    forge_refuses(forged, "upstream must be a list of URLs, like [https://…]")


@pytest.mark.parametrize(
    ("old", "new", "message"),
    [
        ("parent:\n", "parent: 1-gate.md\n", "parent '1-gate.md' names no note; give a ref like api:3"),
        ("blocked_by: []", "blocked_by: [1-gate.md]", "blocked_by '1-gate.md' names no note; give a ref like api:3"),
    ],
    ids=["parent", "blocked_by"],
)
def test_forge_refuses_a_field_that_names_a_note_by_path(forged, old, new, message):
    forged.edit_text(forged.note("api:2"), old, new)

    forge_refuses(forged, message)
