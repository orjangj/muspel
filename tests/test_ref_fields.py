"""`parent` and `blocked_by` hold refs like `api:3`; a relative path, as written before, still reads, and `forge`
rewrites it as a ref and repairs a link to a renamed note."""

import pytest

GATE_PATH = "../../api/issues/1-upgrade-the-driver.md"
EPIC_PATH = "../../api/issues/2-faster-checkout.md"
OLD_LINK = "../../api/issues/1-old-name.md"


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


# Paths, as written before refs


@pytest.fixture
def legacy(refs):
    """refs with web:1, whose fields name api's notes by path."""
    path = refs.issue("Show the cart", project="web")
    refs.edit_text(path, "parent:\n", f"parent: {EPIC_PATH}\n")
    refs.edit_text(path, "blocked_by: []", f"blocked_by: [{GATE_PATH}]")
    return refs


def test_issue_list_json_reads_a_blocker_given_by_path(legacy):
    row = web_row(legacy)

    assert row["open_blocker_refs"] == ["api:1"]


def test_forge_rewrites_paths_as_refs(legacy):
    legacy.ok("forge")

    assert ref_fields(legacy, legacy.note("web:1")) == (["api:1"], "api:2")


def test_forge_check_warns_about_a_path_and_writes_nothing(legacy):
    before = legacy.note("web:1").read_text()

    out = legacy.run("forge", "--check")[1]

    assert "api:1" in out
    assert legacy.note("web:1").read_text() == before


def test_forge_numbers_a_note_then_writes_its_ref(refs):
    gate = refs.note("api:1")
    gate.with_name("hand-written.md").write_text(gate.read_text().replace("id: 1\n", ""))
    path = refs.issue("Show the cart", project="web")
    refs.edit_text(path, "blocked_by: []", "blocked_by: [../../api/issues/hand-written.md]")

    refs.ok("forge")

    assert refs.meta(path)["blocked_by"] == ["api:3"]


# Links to a renamed note


@pytest.fixture
def old_link(refs):
    """refs with web:1, which links to api:1 by a name it no longer has."""
    path = refs.issue("Show the cart", project="web")
    path.write_text(path.read_text() + f"\nSee [the driver]({OLD_LINK}#steps).\n")
    return refs


def test_forge_repairs_a_link_to_a_renamed_note(old_link):
    out = old_link.ok("forge")

    assert f"[the driver]({GATE_PATH}#steps)" in old_link.note("web:1").read_text()
    assert "1-old-name.md" in out


def test_forge_json_lists_the_repaired_link(old_link):
    repaired = old_link.json("forge")["repaired"]

    assert repaired == [{"path": "projects/web/issues/1-show-the-cart.md", "from": OLD_LINK, "to": GATE_PATH}]


def test_forge_check_reports_the_repair_and_writes_nothing(old_link):
    before = old_link.note("web:1").read_text()

    out = old_link.run("forge", "--check")[1]

    assert "would repair" in out
    assert old_link.note("web:1").read_text() == before


def test_stop_reports_a_note_with_only_a_link_forge_would_repair(refs):
    path = refs.issue("Show the cart", project="web")
    refs.ok("forge")
    path.write_text(path.read_text() + f"\nSee [the driver]({OLD_LINK}).\n")

    code, err = refs.hook("stop", {"cwd": str(refs.tmp), "stop_hook_active": False})

    assert (code, str(path.relative_to(refs.root)) in err) == (2, True)


def test_forge_leaves_a_link_with_several_matches(old_link):
    (old_link.root / "projects" / "api" / "issues" / "1-copy.md").write_text("# Copy\n")
    before = old_link.note("web:1").read_text()

    old_link.ok("forge")

    assert old_link.note("web:1").read_text() == before


def test_forge_leaves_a_link_to_the_note_that_holds_it(refs):
    path = refs.issue("Show the cart", project="web")
    path.write_text(path.read_text() + "\nSee [old](1-old-name.md).\n")
    before = path.read_text()

    refs.ok("forge")

    assert path.read_text() == before
