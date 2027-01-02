"""Note ids: each project numbers its notes 1, 2, 3, ..., names them `<id>-<slug>.md`, and readers name a note by
its reference `api:1`. forge numbers notes written by hand."""

import pytest

from muspel.model import parse_note
from muspel.ops import new_epic, new_issue, number_notes, transfer_issue
from muspel.render import generate
from tests.helpers import TODAY


@pytest.fixture
def two(realm):
    """A realm with projects api and web."""
    realm.ok("project", "add", "web", "Frontend")
    return realm


def issue(realm, title, project="api"):
    """A task written in-process."""
    return new_issue(realm.tree, project, "task", title, TODAY)


def hand_note(realm, slug, project="api", **meta):
    """A note written by hand, with no id unless meta gives one."""
    return realm.write_issue(project, slug, **{"id": None, **meta})


def next_id(realm, project="api"):
    return parse_note((realm.root / "projects" / project / "PROJECT.md").read_text())[0]["next_id"]


def numbered(realm):
    return sorted(p.name for p in (realm.root / "projects" / "api" / "issues").glob("*.md"))


# New notes


def test_new_issue_first_in_a_project_has_id_one_as_its_first_key(two):
    assert issue(two, "Fix login").read_text().startswith("---\nid: 1\n")


def test_new_issue_and_new_epic_share_one_number_space(two):
    first = issue(two, "Fix login")

    second = new_epic(two.tree, "api", "Login rework", TODAY)

    assert [two.meta(p)["id"] for p in (first, second)] == [1, 2]


def test_new_issue_stores_the_next_id_in_the_project_file(two):
    issue(two, "Fix login")

    issue(two, "Fix logout")

    assert next_id(two) == 3


def test_new_issue_ids_count_per_project(two):
    issue(two, "Fix login")

    assert two.meta(issue(two, "Fix home page", project="web"))["id"] == 1


def test_new_issue_without_a_stored_counter_follows_the_highest_id(two):
    hand_note(two, "7-old", id=7)

    assert two.meta(issue(two, "Fix login"))["id"] == 8


def test_new_issue_never_reuses_the_id_of_a_deleted_note(two):
    issue(two, "Fix login")
    issue(two, "Fix logout").unlink()

    assert two.meta(issue(two, "Fix signup"))["id"] == 3


# check


def test_check_note_without_an_id_is_a_warning(two):
    hand_note(two, "x")

    assert "no id yet; `muspel forge` gives it one" in two.findings("warning")


def test_check_id_that_is_not_a_positive_number_is_an_error(two):
    hand_note(two, "x", id="x")

    assert "id 'x' must be a whole number, at least 1" in two.findings("error")


def test_check_duplicate_id_in_a_project_warns_on_both_notes(two):
    hand_note(two, "1-a", id=1)
    hand_note(two, "1-b", id=1)

    assert two.findings("warning").count("id 1 is also used by another note in api") == 2


def test_check_same_id_in_two_projects_passes(two):
    hand_note(two, "1-a", id=1)
    hand_note(two, "1-b", project="web", id=1)

    assert two.findings("warning") == []


def test_check_id_at_or_above_next_id_is_a_warning(two):
    issue(two, "Fix login")
    hand_note(two, "2-b", id=2)

    assert "id 2 is not below next_id 2 in PROJECT.md; a new note can take it" in two.findings("warning")


# number_notes


def test_number_notes_gives_ids_by_created_date_then_file_name(two):
    hand_note(two, "a", created="2026-12-05")
    hand_note(two, "b", created="2026-12-01")
    hand_note(two, "c", created="2026-12-01")

    number_notes(two.tree)

    assert numbered(two) == ["1-b.md", "2-c.md", "3-a.md"]


def test_number_notes_puts_the_id_first_with_no_blank_line_in_the_frontmatter(two):
    hand_note(two, "fix-login")

    number_notes(two.tree)

    (path,) = (two.root / "projects" / "api" / "issues").glob("*fix-login.md")
    front = path.read_text().split("---\n")[1]
    assert (front.startswith("id: 1\n"), "\n\n" in front) == (True, False)


def test_number_notes_continues_after_the_counter(two):
    issue(two, "Fix login")
    hand_note(two, "x")

    number_notes(two.tree)

    assert (two.meta(two.note("api:2"))["id"], two.note("api:2").name, next_id(two)) == (2, "2-x.md", 3)


def test_number_notes_repoints_links_and_blockers(two):
    target = hand_note(two, "x")
    waiting = hand_note(two, "1-y", id=1, blocked_by=["x.md"], body="See [x](x.md).\n")

    number_notes(two.tree)

    assert "blocked_by: [api:2]" in waiting.read_text()
    assert "See [x](2-x.md)." in waiting.read_text()
    assert not target.exists()


def test_number_notes_leaves_a_note_with_an_id_and_no_prefix_alone(two):
    path = hand_note(two, "x", id=4)

    number_notes(two.tree)

    assert path.is_file()


def test_number_notes_twice_numbers_nothing_the_second_time(two):
    hand_note(two, "x")
    number_notes(two.tree)

    assert number_notes(two.tree) == []


def test_number_notes_dry_run_reports_and_writes_nothing(two):
    path = hand_note(two, "x")
    before = path.read_text()

    result = number_notes(two.tree, dry_run=True)

    assert [(n.ref, n.new.name) for n in result] == [("api:1", "1-x.md")]
    assert path.read_text() == before


def test_number_notes_leaves_check_without_id_errors(two):
    hand_note(two, "x")
    hand_note(two, "e", type="epic", created="2026-12-01")

    number_notes(two.tree)

    assert [m for m in two.findings("error") if "id" in m] == []


# forge


def test_forge_check_numbers_nothing_and_reports_the_note(two):
    path = hand_note(two, "x")

    result = generate(two.tree, today=TODAY, check=True)

    assert (len(result.numbered), path.exists()) == (1, True)


def test_forge_over_a_roadmap_without_the_id_column_reports_no_moves(two):
    path = issue(two, "Fix login")
    generate(two.tree, today=TODAY)
    roadmap = two.root / "projects" / "api" / "ROADMAP.md"
    roadmap.write_text(roadmap.read_text().replace("| api:1 ", "").replace("| ID ", "").replace("---|---|", "---|", 1))

    moves = generate(two.tree, today=TODAY).moves

    assert (moves, path.exists()) == ([], True)


def test_forge_renaming_a_ranked_note_is_no_rank_move(two):
    path = hand_note(two, "x", plan="now")
    roadmap = two.root / "projects" / "api" / "ROADMAP.md"
    table = "| # | Issue |\n|---|---|\n| 1 | [x.md](issues/x.md) |\n"
    roadmap.write_text(f"<!-- BEGIN GENERATED -->\n## Now\n\n{table}<!-- END GENERATED -->\n")

    moves = generate(two.tree, today=TODAY).moves

    assert (moves, path.exists()) == ([], False)


# References on the command line


def test_list_json_row_has_the_id_and_the_reference(realm):
    realm.issue("Fix login")

    row = realm.json("list")["issues"][0]

    assert (row["id"], row["ref"]) == (1, "api:1")


def test_reference_to_a_missing_id_fails(realm):
    assert "no note api:9" in realm.refused("issue", "close", "api:9")


# issue transfer


def test_transfer_issue_gives_the_next_id_of_the_target_project(two):
    issue(two, "Fix home page", project="web")
    path = issue(two, "Fix login")
    note = next(i for i in two.tree.issues() if i.path == path)

    new = transfer_issue(two.tree, note, "web")

    assert (new.name, two.meta(new)["id"]) == ("2-fix-login.md", 2)


@pytest.mark.parametrize(
    ("label", "expected"),
    [("api:1", "web:1"), ("the slow page", "the slow page"), ("api:2", "api:2")],
    ids=["the old reference", "a title", "another reference"],
)
def test_issue_transfer_relabels_only_a_link_labelled_with_the_old_reference(two, label, expected):
    moved = two.issue("Slow page")
    two.issue("Links to it")
    linker = two.append("api:2", f"\nSee [{label}]({moved.name}).\n")

    two.ok("issue", "transfer", "api:1", "web")

    assert f"See [{expected}](../../web/issues/1-slow-page.md)." in linker.read_text()
