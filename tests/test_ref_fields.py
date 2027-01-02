"""`parent` and `blocked_by` hold refs like `api:3`."""

import pytest


@pytest.fixture
def refs(realm):
    """realm with project web, task api:1 "Upgrade the driver" and epic api:2 "Faster checkout"."""
    realm.ok("project", "add", "web", "Frontend")
    realm.issue("Upgrade the driver")
    realm.epic("Faster checkout")
    return realm


def ref_fields(realm, path):
    """(blocked_by, parent) of the note at path."""
    meta = realm.meta(path)
    return meta["blocked_by"], meta["parent"]


def web_row(realm):
    """The `issue list --json` row of web:1."""
    return next(r for r in realm.json("issue", "list")["issues"] if r["ref"] == "web:1")


# Writing refs


def test_issue_new_stores_the_refs_given(refs):
    path = refs.issue("Retry webhooks", "--blocked-by", "api:1", "--parent", "api:2")

    assert ref_fields(refs, path) == (["api:1"], "api:2")


def test_issue_edit_stores_the_refs_of_a_ref_and_a_path_in_another_project(refs):
    path = refs.issue("Show the cart", project="web")

    refs.ok("issue", "edit", "web:1", "--blocked-by", "api:1", "--parent", str(refs.note("api:2")))

    assert ref_fields(refs, path) == (["api:1"], "api:2")


def test_issue_transfer_rewrites_refs_to_the_moved_note(refs):
    path = refs.issue("Show the cart", "--blocked-by", "api:1", project="web")

    refs.ok("issue", "transfer", "api:1", "web")

    assert refs.meta(path)["blocked_by"] == ["web:2"]


def test_issue_transfer_keeps_the_moved_notes_own_refs(refs):
    refs.issue("Show the cart", project="web")
    refs.issue("Retry webhooks", "--blocked-by", "api:1", "--parent", "api:2")

    refs.ok("issue", "transfer", "api:3", "web")

    assert ref_fields(refs, refs.note("web:2")) == (["api:1"], "api:2")


def test_issue_transfer_of_an_epic_rewrites_its_childrens_parent(refs):
    child = refs.issue("Retry webhooks", "--parent", "api:2")

    refs.ok("issue", "transfer", "api:2", "web")

    assert refs.meta(child)["parent"] == "web:1"


# Reading refs


def test_issue_list_json_row_holds_the_refs(refs):
    refs.issue("Show the cart", "--blocked-by", "api:1", "--parent", "api:2", project="web")

    row = web_row(refs)

    assert (row["blocked_by"], row["parent"], row["open_blocker_refs"]) == (["api:1"], "api:2", ["api:1"])


def test_roadmap_links_the_blocker_and_parent_named_by_ref(refs):
    refs.issue("Show the cart", "--blocked-by", "api:1", "--parent", "api:2", project="web")

    refs.ok("forge")

    assert "[Upgrade the driver](../api/issues/1-upgrade-the-driver.md)" in refs.roadmap("web")
    assert "[Faster checkout](../api/issues/2-faster-checkout.md)" in refs.roadmap("web")
