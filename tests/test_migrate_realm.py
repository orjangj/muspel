"""scripts/migrate_realm.py: moves a realm's epics, drafts and todos into issues/, and gives every issue the same
frontmatter."""

import datetime
import importlib.util
from pathlib import Path
from types import SimpleNamespace

import pytest

from muspel.check import check_tree
from muspel.model import FIELDS
from tests.helpers import DONE_WHEN

SCRIPT = Path(__file__).resolve().parent.parent / "scripts" / "migrate_realm.py"
TODAY = datetime.date(2026, 12, 23)
OLD_EPIC = "---\nid: 1\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\ndue: 2027-01-31\n---\n\n# Login rework\n"
OLD_DRAFT = "---\nid: 2\ncreated: 2026-12-05\n---\n\n# Session timeout is never logged\n\n" + (
    "Seen on [login](../issues/child.md).\n"
)
OLD_TODO = (
    "---\nid: 3\nstatus: open\nsince: 2026-12-02\ncreated: 2026-12-01\ndue: 2027-01-10\n"
    "parent: ../issues/child.md\nblocked_by: [../issues/gate.md]\n---\n\n# Read the trace\n\n## Done when\n\nRead.\n"
)


def migrate(realm):
    spec = importlib.util.spec_from_file_location("migrate_realm", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.migrate(realm.root)


def old_note(realm, folder, name, text):
    """(old path, new path in issues/) of a note written by hand in the old folder of project api."""
    old = realm.root / "projects" / "api" / folder / name
    old.parent.mkdir(parents=True)
    old.write_text(text)
    return old, realm.root / "projects" / "api" / "issues" / name


@pytest.fixture
def epic(realm):
    """An old epic api:1 in epics/, its child api:2 and api:3 linking to it, all by path."""
    old, new = old_note(
        realm, "epics", "1-login-rework.md", OLD_EPIC + f"\nSee [the first child](../issues/child.md).\n{DONE_WHEN}"
    )
    child = realm.write_issue("api", "child", id=2, parent="../epics/1-login-rework.md")
    linker = realm.write_issue("api", "linker", id=3, body="See [the epic](../epics/1-login-rework.md).\n")
    return SimpleNamespace(realm=realm, old=old, new=new, child=child, linker=linker, notes=(new, child, linker))


@pytest.fixture
def draft(realm):
    """An old draft api:2 in drafts/ linking to api:1, and api:3 blocked by it."""
    old, new = old_note(realm, "drafts", "2-session-timeout-is-never-logged.md", OLD_DRAFT)
    child = realm.write_issue("api", "child", id=1, plan="backlog")
    waiter = realm.write_issue("api", "waiter", id=3, blocked_by=["../drafts/2-session-timeout-is-never-logged.md"])
    return SimpleNamespace(realm=realm, old=old, new=new, waiter=waiter, notes=(new, child, waiter))


@pytest.fixture
def todo(realm):
    """An old todo api:3 in todos/ with parent api:1 and blocker api:2, and api:4 blocked by it."""
    old, new = old_note(realm, "todos", "3-read-the-trace.md", OLD_TODO)
    child = realm.write_issue("api", "child", id=1, plan="backlog")
    realm.write_issue("api", "gate", id=2, plan="backlog")
    waiter = realm.write_issue("api", "waiter", id=4, blocked_by=["../todos/3-read-the-trace.md"])
    return SimpleNamespace(realm=realm, old=old, new=new, waiter=waiter, notes=(new, child, waiter))


KINDS = pytest.mark.parametrize("kind", ["epic", "draft", "todo"])


# Every kind


@KINDS
def test_migrate_moves_the_note_and_removes_the_empty_old_folder(request, kind):
    old = request.getfixturevalue(kind)

    migrate(old.realm)

    assert old.new.exists()
    assert not old.old.parent.exists()


@KINDS
def test_migrate_leaves_a_realm_without_errors(request, kind):
    old = request.getfixturevalue(kind)

    migrate(old.realm)

    assert [f.message for f in check_tree(old.realm.tree, TODAY) if f.level == "error"] == []


@KINDS
def test_migrate_twice_changes_nothing_the_second_time(request, kind):
    old = request.getfixturevalue(kind)
    migrate(old.realm)
    texts = {p: p.read_text() for p in old.notes}

    migrate(old.realm)

    assert {p: p.read_text() for p in texts} == texts


# Epics


def test_migrate_epic_becomes_an_issue_of_type_epic_with_its_due_date(epic):
    migrate(epic.realm)

    meta = epic.realm.meta(epic.new)
    assert (meta["type"], str(meta["due"])) == ("epic", "2027-01-31")


def test_migrate_epic_repoints_parents_and_links_to_it(epic):
    migrate(epic.realm)

    assert epic.realm.meta(epic.child)["parent"] == "1-login-rework.md"
    assert "](1-login-rework.md)" in epic.linker.read_text()


def test_migrate_epic_rewrites_its_own_links_for_its_new_folder(epic):
    migrate(epic.realm)

    assert "](child.md)" in epic.new.read_text()


def test_migrate_gives_every_issue_and_epic_every_field_in_order(epic):
    migrate(epic.realm)

    assert [list(epic.realm.meta(path)) for path in epic.notes] == [list(FIELDS)] * len(epic.notes)


def test_migrate_keeps_the_values_and_body_of_an_issue(epic):
    before = epic.realm.meta(epic.linker)

    migrate(epic.realm)

    after = epic.realm.meta(epic.linker)
    assert {k: after[k] for k in before} == before
    assert "## Done when" in epic.linker.read_text()


# Drafts


def test_migrate_draft_becomes_an_open_untyped_issue_in_the_backlog(draft):
    migrate(draft.realm)

    meta = draft.realm.meta(draft.new)
    assert list(meta) == list(FIELDS)
    assert (meta["id"], meta["type"], meta["status"], str(meta["since"]), str(meta["created"]), meta["plan"]) == (
        2,
        "",
        "open",
        "2026-12-05",
        "2026-12-05",
        "backlog",
    )


def test_migrate_draft_stays_a_draft(draft):
    migrate(draft.realm)

    assert [d.path for d in draft.realm.tree.drafts()] == [draft.new]


def test_migrate_draft_repoints_its_blockers_and_its_own_links(draft):
    migrate(draft.realm)

    assert draft.realm.meta(draft.waiter)["blocked_by"] == ["2-session-timeout-is-never-logged.md"]
    assert "](child.md)" in draft.new.read_text()


# Todos


def test_migrate_todo_becomes_a_task_in_the_backlog(todo):
    migrate(todo.realm)

    meta = todo.realm.meta(todo.new)
    assert list(meta) == list(FIELDS)
    assert (meta["id"], meta["type"], meta["status"], meta["plan"], str(meta["since"]), str(meta["due"])) == (
        3,
        "task",
        "open",
        "backlog",
        "2026-12-02",
        "2027-01-10",
    )


def test_migrate_open_todo_becomes_a_draft(todo):
    migrate(todo.realm)

    assert todo.new in [d.path for d in todo.realm.tree.drafts()]


def test_migrate_todo_keeps_its_parent_and_blockers(todo):
    migrate(todo.realm)

    meta = todo.realm.meta(todo.new)
    assert (meta["parent"], meta["blocked_by"]) == ("child.md", ["gate.md"])


def test_migrate_todo_repoints_blockers_that_name_it(todo):
    migrate(todo.realm)

    assert todo.realm.meta(todo.waiter)["blocked_by"] == ["3-read-the-trace.md"]


def test_migrate_todo_blocked_by_a_todo_that_moved_first_points_at_its_new_name(todo):
    todo.old.with_name("4-after.md").write_text(
        OLD_TODO.replace("id: 3", "id: 4").replace("../issues/gate.md", "3-read-the-trace.md")
    )

    migrate(todo.realm)

    assert todo.realm.meta(todo.new.with_name("4-after.md"))["blocked_by"] == ["3-read-the-trace.md"]


def test_migrate_closed_todo_stays_closed(todo):
    todo.old.write_text(OLD_TODO.replace("status: open\nsince: 2026-12-02", "status: done\nsince: 2026-12-09"))

    migrate(todo.realm)

    meta = todo.realm.meta(todo.new)
    assert (meta["type"], meta["status"], str(meta["since"])) == ("task", "done", "2026-12-09")
