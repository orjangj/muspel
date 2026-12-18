import datetime
import json
import unittest
from pathlib import Path

from muspel.check import check_tree
from muspel.model import dump_frontmatter, parse_note
from muspel.render import generate, resolve_ref
from tests.helpers import TreeTestCase
from tests.test_cli import CliTestCase

TODAY = datetime.date(2026, 12, 17)
CHORE_META = {"status": "open", "since": "2026-12-01", "created": "2026-12-01"}


class ChoreTestCase(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def write_chore(self, project, slug, title=None, body="", **meta):
        merged = {k: v for k, v in {**CHORE_META, **meta}.items() if v is not None}
        path = self.root / "projects" / project / "chores" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(dump_frontmatter(merged) + f"\n# {title or slug}\n\n{body}")
        return path


class TreeChoresTest(ChoreTestCase):
    def test_chores_none_written_returns_empty(self):
        self.assertEqual(self.tree.chores(), [])

    def test_chores_one_written_returns_it_with_fields(self):
        self.write_chore(
            "api", "review", title="Review PR 17", due="2026-12-20", parent="../issues/epic.md", blocked_by=["a.md"]
        )

        (chore,) = self.tree.chores()

        self.assertEqual(
            (chore.project, chore.title, chore.due, chore.parent, chore.blocked_by),
            ("api", "Review PR 17", datetime.date(2026, 12, 20), "../issues/epic.md", ["a.md"]),
        )

    def test_chores_are_not_issues(self):
        self.write_chore("api", "review")

        self.assertEqual(self.tree.issues(), [])


class CheckChoresTest(ChoreTestCase):
    def messages(self, level=None):
        return [f.message for f in check_tree(self.tree, today=TODAY) if level is None or f.level == level]

    def assertError(self, fragment):
        errors = self.messages("error")
        self.assertTrue(any(fragment in m for m in errors), f"no error with {fragment!r} in {errors}")

    def test_check_minimal_chore_reports_nothing(self):
        self.write_chore("api", "review")

        self.assertEqual(self.messages(), [])

    def test_check_chore_with_due_parent_and_blockers_reports_nothing(self):
        self.write_issue("api", "epic")
        self.write_chore("api", "other")
        self.write_chore(
            "api",
            "review",
            due="2026-12-20",
            parent="../issues/epic.md",
            blocked_by=["other.md", "https://github.com/acme/api/pull/1"],
        )

        self.assertEqual(self.messages(), [])

    def test_check_chore_unknown_key_is_error(self):
        self.write_chore("api", "review", plan="now")

        self.assertError("unknown key 'plan'")

    def test_check_chore_scores_are_errors(self):
        self.write_chore("api", "review", complexity=2)

        self.assertError("unknown key 'complexity'")

    def test_check_chore_bad_status_is_error(self):
        self.write_chore("api", "review", status="blocked")

        self.assertError("status 'blocked'")

    def test_check_chore_bad_due_is_error(self):
        self.write_chore("api", "review", due="friday")

        self.assertError("due 'friday'")

    def test_check_chore_missing_since_is_error(self):
        self.write_chore("api", "review", since=None)

        self.assertError("since")

    def test_check_chore_parent_missing_is_error(self):
        self.write_chore("api", "review", parent="../issues/gone.md")

        self.assertError("parent")

    def test_check_chore_parent_that_is_a_chore_is_error(self):
        self.write_chore("api", "other")
        self.write_chore("api", "review", parent="other.md")

        self.assertError("parent")

    def test_check_chore_blocker_missing_is_error(self):
        self.write_chore("api", "review", blocked_by=["gone.md"])

        self.assertError("gone.md")

    def test_check_chore_blocked_by_itself_is_error(self):
        self.write_chore("api", "review", blocked_by=["review.md"])

        self.assertError("itself")

    def test_check_chore_blocked_by_not_a_list_is_error(self):
        self.write_chore("api", "review", blocked_by="other.md")

        self.assertError("blocked_by")

    def test_check_chore_without_frontmatter_is_warning(self):
        path = self.root / "projects" / "api" / "chores" / "old.md"
        path.parent.mkdir(parents=True)
        path.write_text("# Old\n")

        self.assertIn("no frontmatter; not a chore yet", self.messages("warning"))


class RenderChoresTest(ChoreTestCase):
    def roadmap(self, project="api"):
        generate(self.tree, today=TODAY)
        path = self.root / "ROADMAP.md" if project is None else self.root / "projects" / project / "ROADMAP.md"
        return path.read_text()

    def chore_rows(self, project="api"):
        section = self.roadmap(project).split("## Chores", 1)[1].split("\n## ", 1)[0]
        return [line for line in section.splitlines() if line.startswith("| ") and not line.startswith("| #")]

    def test_roadmap_without_open_chores_has_no_chores_section(self):
        self.write_chore("api", "old", status="done")

        self.assertNotIn("## Chores", self.roadmap())

    def test_roadmap_open_chore_is_listed_with_due(self):
        self.write_chore("api", "review", title="Review PR 17", due="2026-12-20")

        self.assertEqual(self.chore_rows(), ["| 1 | [Review PR 17](chores/review.md) | 2026-12-20 |  |  |"])

    def test_roadmap_chores_sorted_by_due_then_undated_then_blocked(self):
        self.write_chore("api", "blocked", due="2026-12-18", blocked_by=["https://github.com/acme/api/pull/1"])
        self.write_chore("api", "undated")
        self.write_chore("api", "late", due="2026-12-30")
        self.write_chore("api", "soon", due="2026-12-19")

        titles = [row.split("[", 1)[1].split("]", 1)[0] for row in self.chore_rows()]

        self.assertEqual(titles, ["soon", "late", "undated", "blocked"])

    def test_roadmap_chore_shows_parent_and_open_blockers(self):
        self.write_issue("api", "epic", title="The epic")
        self.write_issue("api", "gate", title="The gate")
        self.write_issue("api", "closed", title="Closed one", status="done", since="2026-12-10")
        self.write_chore(
            "api",
            "review",
            parent="../issues/epic.md",
            blocked_by=["../issues/gate.md", "../issues/closed.md", "https://github.com/acme/api/pull/1"],
        )

        self.assertEqual(
            self.chore_rows(),
            [
                "| 1 | [review](chores/review.md) |  | [The epic](issues/epic.md) | "
                "[The gate](issues/gate.md), [#1](https://github.com/acme/api/pull/1) |"
            ],
        )

    def test_roadmap_chore_with_only_closed_blockers_is_not_blocked(self):
        self.write_chore("api", "first", status="done", since="2026-12-10")
        self.write_chore("api", "second", blocked_by=["first.md"])

        self.assertEqual(self.chore_rows(), ["| 1 | [second](chores/second.md) |  |  |  |"])

    def test_global_roadmap_lists_chores_with_project(self):
        self.write_chore("api", "review", due="2026-12-20")

        self.assertEqual(
            self.chore_rows(project=None), ["| 1 | [review](projects/api/chores/review.md) | api | 2026-12-20 |  |  |"]
        )

    def test_resolve_ref_project_chores_rank_returns_chore_path(self):
        path = self.write_chore("api", "review")
        generate(self.tree, today=TODAY)

        self.assertEqual(resolve_ref(self.tree, "api:chores:1"), path.resolve())

    def test_resolve_ref_global_chores_rank_returns_chore_path(self):
        path = self.write_chore("api", "review")
        generate(self.tree, today=TODAY)

        self.assertEqual(resolve_ref(self.tree, "chores:1"), path.resolve())


class ChoreCliTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.epic = Path(self.run_cli("issue", "new", "task", "The epic", "-p", "api")[1].strip())

    def new(self, title="Review PR 17", *extra):
        code, out, err = self.run_cli("chore", "new", title, "-p", "api", *extra)
        self.assertEqual(code, 0, err)
        return Path(out.strip())

    def meta(self, path):
        return parse_note(path.read_text())[0]

    def test_chore_new_writes_open_chore_in_chores_folder(self):
        path = self.new()

        self.assertEqual(path, self.root / "projects" / "api" / "chores" / "review-pr-17.md")
        self.assertEqual(
            self.meta(path),
            {
                "status": "open",
                "since": "2026-12-17",
                "created": "2026-12-17",
                "due": "",
                "parent": "",
                "blocked_by": [],
            },
        )

    def test_chore_new_with_due_parent_and_blockers_stores_relative_paths(self):
        other = self.new("Other")

        path = self.new(
            "Review", "--due", "2026-12-20", "--parent", str(self.epic), "--blocked-by", str(other),
            "--blocked-by", "https://github.com/acme/api/pull/1",
        )  # fmt: skip

        meta = self.meta(path)
        self.assertEqual(
            (meta["due"], meta["parent"], meta["blocked_by"]),
            ("2026-12-20", "../issues/the-epic.md", ["other.md", "https://github.com/acme/api/pull/1"]),
        )

    def test_chore_new_bad_due_fails_and_writes_nothing(self):
        code, _, err = self.run_cli("chore", "new", "Review", "-p", "api", "--due", "friday")

        self.assertEqual((code, list((self.root / "projects" / "api").glob("chores/*.md"))), (2, []))
        self.assertIn("friday", err)

    def test_chore_new_parent_that_is_a_chore_fails(self):
        other = self.new("Other")

        code, _, err = self.run_cli("chore", "new", "Review", "-p", "api", "--parent", str(other))

        self.assertEqual(code, 2)
        self.assertIn("not an epic or issue note", err)

    def test_chore_list_json_marks_blocked_chores(self):
        self.new("Free")
        self.new("Waiting", "--blocked-by", str(self.epic))

        _, out, _ = self.run_cli("chore", "list", "--json")

        rows = {c["title"]: (c["blocked"], c["open_blockers"]) for c in json.loads(out)["chores"]}
        self.assertEqual(rows, {"Free": (False, []), "Waiting": (True, ["../issues/the-epic.md"])})

    def test_chore_list_by_default_hides_closed_chores(self):
        self.new("Open one")
        self.run_cli("chore", "close", str(self.new("Closed one")))

        _, out, _ = self.run_cli("chore", "list", "--json")

        self.assertEqual([c["title"] for c in json.loads(out)["chores"]], ["Open one"])

    def test_chore_list_all_shows_closed_chores(self):
        self.new("Open one")
        self.run_cli("chore", "close", str(self.new("Closed one")))

        _, out, _ = self.run_cli("chore", "list", "--all", "--json")

        self.assertEqual(sorted(c["title"] for c in json.loads(out)["chores"]), ["Closed one", "Open one"])

    def test_chore_list_text_shows_due_and_title(self):
        self.new("Review", "--due", "2026-12-20")

        _, out, _ = self.run_cli("chore", "list")

        self.assertEqual(out.splitlines()[1].split(), ["api", "open", "2026-12-20", "-", "Review"])

    def test_chore_close_sets_done_and_since(self):
        path = self.new()

        code, _, _ = self.run_cli("chore", "close", str(path))

        self.assertEqual((code, self.meta(path)["status"], self.meta(path)["since"]), (0, "done", "2026-12-17"))

    def test_chore_close_twice_fails(self):
        path = self.new()
        self.run_cli("chore", "close", str(path))

        self.assertEqual(self.run_cli("chore", "close", str(path))[0], 2)

    def test_chore_reopen_sets_open(self):
        path = self.new()
        self.run_cli("chore", "close", str(path), "--wontfix")

        self.run_cli("chore", "reopen", str(path))

        self.assertEqual(self.meta(path)["status"], "open")

    def test_chore_close_by_reference(self):
        path = self.new()
        self.run_cli("generate")

        self.run_cli("chore", "close", "api:chores:1")

        self.assertEqual(self.meta(path)["status"], "done")

    def test_chore_edit_clears_due_and_adds_blocker(self):
        path = self.new("Review", "--due", "2026-12-20")

        code, _, err = self.run_cli("chore", "edit", str(path), "--due", "", "--add-blocked-by", str(self.epic))

        self.assertEqual(code, 0, err)
        self.assertEqual((self.meta(path)["due"], self.meta(path)["blocked_by"]), ("", ["../issues/the-epic.md"]))

    def test_chore_edit_to_invalid_value_writes_nothing(self):
        path = self.new()
        before = path.read_text()

        code, _, _ = self.run_cli("chore", "edit", str(path), "--due", "soon")

        self.assertEqual((code, path.read_text()), (2, before))

    def test_chore_show_prints_note(self):
        path = self.new()

        _, out, _ = self.run_cli("chore", "show", str(path))

        self.assertIn("# Review PR 17", out)

    def test_issue_transfer_rewrites_chore_parent_and_blockers(self):
        self.run_cli("project", "add", "web", "Web")
        path = self.new("Review", "--parent", str(self.epic), "--blocked-by", str(self.epic))

        self.run_cli("issue", "transfer", str(self.epic), "web")

        meta = self.meta(path)
        self.assertEqual(
            (meta["parent"], meta["blocked_by"]), ("../../web/issues/the-epic.md", ["../../web/issues/the-epic.md"])
        )

    def test_check_summary_counts_chores(self):
        self.new()

        _, out, _ = self.run_cli("check")

        self.assertEqual(out.splitlines()[-1], "1 issues, 1 chores, 0 errors, 1 warnings")


if __name__ == "__main__":
    unittest.main()
