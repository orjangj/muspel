import datetime
import json
from pathlib import Path

from muspel.check import check_tree
from muspel.model import dump_frontmatter, parse_note
from muspel.ops import new_epic, new_issue, number_notes, transfer_issue
from muspel.render import generate
from tests.helpers import DEFAULT_META, DONE_WHEN, TreeTestCase
from tests.test_cli import CliTestCase

TODAY = datetime.date(2026, 12, 17)


class NoteIdTestCase(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")

    def meta(self, path):
        return parse_note(Path(path).read_text())[0]

    def project_meta(self, project="api"):
        return parse_note((self.root / "projects" / project / "PROJECT.md").read_text())[0]

    def issue(self, title, project="api"):
        return new_issue(self.tree, project, "task", title, TODAY)

    def hand_note(self, project, folder, name, **meta):
        """A note written by hand, without an id."""
        path = self.root / "projects" / project / folder / name
        path.parent.mkdir(parents=True, exist_ok=True)
        merged = {**DEFAULT_META, **meta} if folder == "issues" else {"status": "open", "since": "2026-12-01", **meta}
        if meta.get("type") == "epic":
            merged = {"status": "open", "since": "2026-12-01", **meta}
        path.write_text(dump_frontmatter(merged) + f"\n# {name}\n{DONE_WHEN}")
        return path

    def findings(self, level):
        return [f.message for f in check_tree(self.tree, today=TODAY) if f.level == level]


class NewNoteIdTest(NoteIdTestCase):
    def test_new_issue_first_in_project_gets_id_one_as_first_key(self):
        path = self.issue("Fix login")

        self.assertTrue(path.read_text().startswith("---\nid: 1\n"))

    def test_new_issue_file_name_starts_with_id(self):
        path = self.issue("Fix login")

        self.assertEqual(path.name, "1-fix-login.md")

    def test_new_notes_of_each_kind_share_one_number_space(self):
        issue = self.issue("Fix login")
        epic = new_epic(self.tree, "api", "Login rework", TODAY)

        self.assertEqual([self.meta(p)["id"] for p in (issue, epic)], [1, 2])

    def test_new_note_stores_next_id_in_project_file(self):
        self.issue("Fix login")
        self.issue("Fix logout")

        self.assertEqual(self.project_meta()["next_id"], 3)

    def test_new_note_numbers_count_per_project(self):
        self.issue("Fix login")

        self.assertEqual(self.meta(self.issue("Fix home page", project="web"))["id"], 1)

    def test_new_note_without_stored_counter_follows_highest_id(self):
        self.hand_note("api", "issues", "7-old.md", id=7)

        self.assertEqual(self.meta(self.issue("Fix login"))["id"], 8)

    def test_new_note_never_reuses_the_number_of_a_deleted_note(self):
        self.issue("Fix login")
        self.issue("Fix logout").unlink()

        self.assertEqual(self.meta(self.issue("Fix signup"))["id"], 3)


class IdCheckTest(NoteIdTestCase):
    def test_check_note_without_id_is_warning(self):
        self.hand_note("api", "issues", "x.md")

        self.assertIn("no id yet; `muspel forge` gives it one", self.findings("warning"))

    def test_check_id_not_a_positive_number_is_error(self):
        self.hand_note("api", "issues", "x.md", id="x")

        self.assertIn("id 'x' must be a whole number, at least 1", self.findings("error"))

    def test_check_duplicate_id_in_project_is_warning_on_both(self):
        self.hand_note("api", "issues", "1-a.md", id=1)
        self.hand_note("api", "issues", "1-b.md", id=1)

        self.assertEqual(self.findings("warning").count("id 1 is also used by another note in api"), 2)

    def test_check_same_id_in_two_projects_passes(self):
        self.hand_note("api", "issues", "1-a.md", id=1)
        self.hand_note("web", "issues", "1-b.md", id=1)

        self.assertEqual(self.findings("warning"), [])

    def test_check_id_at_or_above_next_id_is_warning(self):
        self.issue("Fix login")
        self.hand_note("api", "issues", "2-b.md", id=2)

        self.assertIn("id 2 is not below next_id 2 in PROJECT.md; a new note can take it", self.findings("warning"))


class NumberNotesTest(NoteIdTestCase):
    def test_number_gives_ids_by_created_date_then_file_name(self):
        late = self.hand_note("api", "issues", "a.md", created="2026-12-05")
        early = self.hand_note("api", "issues", "b.md", created="2026-12-01")
        same_day = self.hand_note("api", "issues", "c.md", created="2026-12-01")

        number_notes(self.tree)

        named = sorted(p.name for p in (self.root / "projects" / "api").rglob("*.md") if p.name[0].isdigit())
        self.assertEqual(named, ["1-b.md", "2-c.md", "3-a.md"])
        self.assertFalse(any(p.exists() for p in (late, early, same_day)))

    def test_number_continues_after_the_counter(self):
        self.issue("Fix login")
        self.hand_note("api", "issues", "x.md")

        number_notes(self.tree)

        self.assertEqual(self.meta(self.root / "projects" / "api" / "issues" / "2-x.md")["id"], 2)
        self.assertEqual(self.project_meta()["next_id"], 3)

    def test_number_repoints_links_and_blockers(self):
        target = self.hand_note("api", "issues", "x.md")
        waiting = self.hand_note("api", "issues", "1-y.md", id=1, blocked_by=["x.md"])
        waiting.write_text(waiting.read_text() + "See [x](x.md).\n")

        number_notes(self.tree)

        text = waiting.read_text()
        self.assertIn("blocked_by: [api:2]", text)
        self.assertIn("See [x](2-x.md).", text)
        self.assertFalse(target.exists())

    def test_number_leaves_a_numbered_note_without_prefix(self):
        path = self.hand_note("api", "issues", "x.md", id=4)

        number_notes(self.tree)

        self.assertTrue(path.is_file())

    def test_number_twice_changes_nothing(self):
        self.hand_note("api", "issues", "x.md")
        number_notes(self.tree)

        self.assertEqual(number_notes(self.tree), [])

    def test_number_dry_run_writes_nothing(self):
        path = self.hand_note("api", "issues", "x.md")
        before = path.read_text()

        numbered = number_notes(self.tree, dry_run=True)

        self.assertEqual([(n.ref, n.new.name) for n in numbered], [("api:1", "1-x.md")])
        self.assertEqual(path.read_text(), before)

    def test_number_leaves_check_without_id_findings(self):
        self.hand_note("api", "issues", "x.md")
        self.hand_note("api", "issues", "e.md", type="epic", created="2026-12-01")

        number_notes(self.tree)

        self.assertEqual([m for m in self.findings("error") if "id" in m], [])


class TransferIdTest(NoteIdTestCase):
    def test_transfer_gives_a_new_id_in_the_target_project(self):
        self.issue("Fix home page", project="web")
        path = self.issue("Fix login")
        issue = next(i for i in self.tree.issues() if i.path == path)

        new = transfer_issue(self.tree, issue, "web")

        self.assertEqual((new.name, self.meta(new)["id"]), ("2-fix-login.md", 2))


class IdOutputTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        _, out, _ = self.run_cli("issue", "new", "Fix login", "--type", "task", "-p", "api")
        self.path = Path(out.strip())

    def test_issue_list_shows_reference_first(self):
        _, out, _ = self.run_cli("issue", "list")

        lines = out.splitlines()
        self.assertEqual((lines[0].split()[0], lines[1].split()[0]), ("ID", "api:1"))

    def test_list_shows_reference_first(self):
        _, out, _ = self.run_cli("list")

        self.assertEqual(out.splitlines()[1].split()[0], "api:1")

    def test_list_json_has_id_and_ref(self):
        _, out, _ = self.run_cli("list", "--json")

        row = json.loads(out)["issues"][0]
        self.assertEqual((row["id"], row["ref"]), (1, "api:1"))

    def test_issue_show_takes_a_reference(self):
        code, out, err = self.run_cli("issue", "show", "--path", "api:1")

        self.assertEqual((code, out.strip()), (0, str(self.path)), err)

    def test_epic_close_takes_a_reference(self):
        self.run_cli("issue", "new", "Login rework", "--type", "epic", "-p", "api")

        code, _, err = self.run_cli("issue", "close", "api:2")

        self.assertEqual(code, 0, err)

    def test_issue_transfer_takes_an_epic_reference(self):
        self.run_cli("project", "add", "web", "Frontend")
        self.run_cli("issue", "new", "Login rework", "--type", "epic", "-p", "api")

        code, out, err = self.run_cli("issue", "transfer", "api:2", "web")

        self.assertEqual((code, Path(out.strip()).parent.parent.name), (0, "web"), err)

    def test_reference_to_missing_id_fails(self):
        code, _, err = self.run_cli("issue", "close", "api:9")

        self.assertEqual(code, 2)
        self.assertIn("no note api:9", err)

    def test_roadmap_row_shows_reference_after_rank(self):
        self.run_cli("forge")

        text = (self.root / "projects" / "api" / "ROADMAP.md").read_text()
        self.assertIn("| 1 | api:1 | [Fix login](issues/1-fix-login.md) |", text)


class RoadmapIdMovesTest(NoteIdTestCase):
    def test_generate_over_roadmap_without_id_column_reports_no_moves(self):
        path = self.issue("Fix login")
        generate(self.tree, today=TODAY)
        roadmap = self.root / "projects" / "api" / "ROADMAP.md"
        roadmap.write_text(
            roadmap.read_text().replace("| api:1 ", "").replace("| ID ", "").replace("---|---|", "---|", 1)
        )

        moves = generate(self.tree, today=TODAY).moves

        self.assertEqual((moves, path.exists()), ([], True))


class ForgeNumbersTest(NoteIdTestCase):
    def test_forge_numbers_a_note_written_by_hand(self):
        path = self.hand_note("api", "issues", "x.md")

        generate(self.tree, today=TODAY)

        new = self.root / "projects" / "api" / "issues" / "1-x.md"
        self.assertEqual((path.exists(), self.meta(new)["id"]), (False, 1))

    def test_forge_reports_what_it_numbered(self):
        self.hand_note("api", "issues", "x.md")

        numbered = generate(self.tree, today=TODAY).numbered

        self.assertEqual([(n.ref, n.new.name) for n in numbered], [("api:1", "1-x.md")])

    def test_forge_check_numbers_nothing_and_reports_it(self):
        path = self.hand_note("api", "issues", "x.md")

        result = generate(self.tree, today=TODAY, check=True)

        self.assertEqual((len(result.numbered), path.exists()), (1, True))

    def test_forge_rename_of_a_ranked_note_is_not_a_rank_move(self):
        path = self.hand_note("api", "issues", "x.md", plan="now")
        roadmap = self.root / "projects" / "api" / "ROADMAP.md"
        roadmap.write_text("| # | Issue |\n|---|---|\n| 1 | [x.md](issues/x.md) |\n")
        roadmap.write_text(f"<!-- BEGIN GENERATED -->\n## Now\n\n{roadmap.read_text()}<!-- END GENERATED -->\n")

        moves = generate(self.tree, today=TODAY).moves

        self.assertEqual((moves, path.exists()), ([], False))


class TransferLinkLabelTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.run_cli("project", "add", "web", "Frontend")
        moved = Path(self.run_cli("issue", "new", "Slow page", "-p", "api")[1].strip())
        self.linker = Path(self.run_cli("issue", "new", "Links to it", "-p", "api")[1].strip())
        self.link = f"({moved.name})"

    def transfer_and_read_linker(self, text):
        self.linker.write_text(self.linker.read_text() + text)
        code, _, err = self.run_cli("issue", "transfer", "api:1", "web")
        self.assertEqual(code, 0, err)
        return self.linker.read_text()

    def test_issue_transfer_relabels_a_link_labelled_with_the_old_reference(self):
        text = self.transfer_and_read_linker(f"\nSee [api:1]{self.link}.\n")

        self.assertIn("See [web:1](../../web/issues/1-slow-page.md).", text)

    def test_issue_transfer_keeps_a_link_label_that_is_not_the_reference(self):
        text = self.transfer_and_read_linker(f"\nSee [the slow page]{self.link}.\n")

        self.assertIn("See [the slow page](../../web/issues/1-slow-page.md).", text)

    def test_issue_transfer_keeps_a_label_naming_another_reference(self):
        text = self.transfer_and_read_linker(f"\nSee [api:2]{self.link}.\n")

        self.assertIn("See [api:2](../../web/issues/1-slow-page.md).", text)
