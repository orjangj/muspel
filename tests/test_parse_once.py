"""One command reads and parses each note once, and still sees a note that changed during the run."""

from collections import Counter

import pytest

import muspel.tree
from muspel.tree import Tree

KINDS = ("issues", "epics", "drafts")


@pytest.fixture
def notes(realm):
    """realm with an epic, tasks First and Second (blocked by First), a task with a due date, and an idea."""
    realm.epic("Checkout", scored=False)
    realm.issue("First", scored=False)
    realm.issue("Second", "--blocked-by", "api:2", scored=False)
    realm.issue("Renew cert", "--due", "2027-01-15", scored=False)
    realm.ok("issue", "new", "An idea", "-p", "api")
    return realm


def counted(calls, name, function):
    """function, counting its calls in calls[name]."""

    def wrapper(*args, **kwargs):
        calls[name] += 1
        return function(*args, **kwargs)

    return wrapper


def test_list_parses_no_note_twice(notes, monkeypatch):
    texts = []
    parse_note = muspel.tree.parse_note
    monkeypatch.setattr(muspel.tree, "parse_note", lambda text: texts.append(text) or parse_note(text))

    notes.ok("list", "--json")

    assert len(texts) == len(set(texts))
    assert len(texts) >= len(list(notes.root.glob("projects/*/*/*.md")))


def test_list_loads_each_kind_of_note_once(notes, monkeypatch):
    calls = Counter()
    for kind in KINDS:
        monkeypatch.setattr(Tree, kind, counted(calls, kind, getattr(Tree, kind)))

    notes.ok("list", "--json")

    assert calls == Counter(dict.fromkeys(KINDS, 1))


def test_tree_issues_parses_again_a_note_written_during_the_run(notes):
    tree = notes.tree
    tree.issues()
    notes.edit_text(notes.note("api:2"), "# First", "# First, renamed")

    titles = sorted(issue.title for issue in tree.issues())

    assert titles == ["An idea", "First, renamed", "Renew cert", "Second"]  # a draft is an issue


def test_tree_issues_change_to_a_returned_note_does_not_reach_the_next_read(notes):
    tree = notes.tree
    second = next(issue for issue in tree.issues() if issue.title == "Second")
    second.meta["blocked_by"].append("api:9")
    second.meta["plan"] = "now"

    again = next(issue for issue in tree.issues() if issue.title == "Second")

    assert (again.meta["blocked_by"], again.meta["plan"]) == (["api:2"], "backlog")
