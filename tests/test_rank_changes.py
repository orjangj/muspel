"""Rank moves: what a roadmap regeneration reports for each note whose place in the roadmap changed."""

import pytest

from muspel.render import generate
from tests.helpers import TODAY

LOW_SCORE = ("--score", "business_value=1", "--score", "risk_reduction=1", "--score", "job_size=2")


def moves(realm, check=False):
    return [m.format() for m in generate(realm.tree, today=TODAY, check=check).moves]


def issue(realm, slug, priority, **meta):
    """A note written by hand with priority 3-10, set through business_value with the other inputs 1."""
    inputs = {"business_value": priority - 2, "risk_reduction": 1, "job_size": 1}
    return realm.write_issue("api", slug, title=slug.title(), **inputs, **meta)


@pytest.fixture
def ranked(realm):
    """Notes A (priority 5) and B (priority 3), both in now, with the roadmap generated."""
    issue(realm, "a", 5)
    path = issue(realm, "b", 3)
    moves(realm)
    return path


# generate


def test_generate_over_a_roadmap_without_a_generated_block_reports_no_moves(realm):
    (realm.root / "projects" / "api" / "ROADMAP.md").write_text("# api roadmap\n")
    issue(realm, "a", 5)

    assert moves(realm) == []


def test_generate_first_issue_reports_it_new(realm):
    issue(realm, "a", 5)

    assert moves(realm) == ['api: "A" new -> now:1']


def test_generate_without_changes_reports_no_moves(ranked, realm):
    assert moves(realm) == []


def test_generate_new_issue_reports_it_new(ranked, realm):
    issue(realm, "c", 4)

    assert moves(realm) == ['api: "C" new -> now:2']


@pytest.mark.parametrize(
    ("old", "new", "move"),
    [("status: open", "status: done", "now:2 -> done"), ("plan: now", "plan: backlog", "now:2 -> backlog:1")],
    ids=["closed", "plan changed"],
)
def test_generate_changed_note_reports_its_move(ranked, realm, old, new, move):
    realm.edit_text(ranked, old, new)

    assert moves(realm) == [f'api: "B" {move}']


def test_generate_deleted_note_reports_it_removed(ranked, realm):
    ranked.unlink()

    assert moves(realm) == ['api: "B" now:2 -> removed']


def test_generate_reports_only_the_issue_that_jumped_not_the_ones_it_passed(ranked, realm):
    realm.edit_text(ranked, "business_value: 1", "business_value: 8")

    assert moves(realm) == ['api: "B" now:2 -> now:1']


def test_generate_new_issue_at_the_top_reports_no_shifted_rows(ranked, realm):
    issue(realm, "c", 9)

    assert moves(realm) == ['api: "C" new -> now:1']


def test_generate_check_reports_moves_without_writing_the_roadmap(ranked, realm):
    issue(realm, "c", 4)
    before = realm.roadmap()

    reported = moves(realm, check=True)

    assert reported == ['api: "C" new -> now:2']
    assert realm.roadmap() == before


# forge


@pytest.fixture
def first(realm):
    """api:1 First, with the roadmap forged."""
    realm.issue("First")
    realm.ok("forge")
    return realm


def forge_moves(realm, *projects):
    return [line for line in realm.ok("forge").splitlines() if line.startswith(projects)]


def test_forge_prints_moves_after_the_updated_files(first):
    first.issue("Second")

    assert first.ok("forge").splitlines() == [
        "update projects/api/ROADMAP.md",
        "update ROADMAP.md",
        'api: "Second" new -> backlog:2',
        "2 issues, 0 errors, 2 warnings",
    ]


def test_forge_json_lists_changed_files_and_moves(first):
    first.issue("Second")

    data = first.json("forge")

    assert data["changed"] == ["projects/api/ROADMAP.md", "ROADMAP.md"]
    assert data["moves"] == [
        {
            "project": "api",
            "title": "Second",
            "path": "projects/api/issues/2-second.md",
            "from": "new",
            "to": "backlog:2",
        }
    ]


def test_forge_after_merge_reports_the_merged_note_removed_and_no_move_for_the_kept_one(first):
    first.issue("Second", *LOW_SCORE)
    first.ok("forge")
    first.ok("issue", "merge", "api:2", "--into", "api:1")

    assert forge_moves(first, "api:") == ['api: "Second" backlog:2 -> removed']


def test_issue_merge_leaves_the_roadmaps_to_forge(first):
    first.issue("Second")
    first.ok("forge")

    data = first.json("issue", "merge", "api:2", "--into", "api:1")

    assert str(first.root / "projects" / "api" / "ROADMAP.md") not in data["written"]


def test_forge_after_retitle_reports_no_move_for_a_note_that_kept_its_rank(first):
    first.ok("issue", "edit", "api:1", "--title", "First renamed")

    assert forge_moves(first, "api:") == []


def test_forge_after_transfer_reports_the_note_leaving_one_project_and_joining_another(first):
    first.ok("project", "add", "web", "Web")
    first.ok("forge")
    first.ok("issue", "transfer", "api:1", "web")

    assert forge_moves(first, "api:", "web:") == ['api: "First" backlog:1 -> removed', 'web: "First" new -> backlog:1']
