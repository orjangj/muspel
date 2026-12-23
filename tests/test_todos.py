import datetime
import json
import unittest
from pathlib import Path

from muspel.check import check_tree
from muspel.model import dump_frontmatter, parse_note
from muspel.render import generate, resolve_ref
from tests.helpers import DONE_WHEN, TreeTestCase
from tests.test_cli import CliTestCase

TODAY = datetime.date(2026, 12, 17)
TODO_META = {"status": "open", "since": "2026-12-01", "created": "2026-12-01"}


class TodoTestCase(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def write_todo(self, project, slug, title=None, body="", **meta):
        first = {"id": meta.pop("id") if "id" in meta else self.next_test_id(project)}
        merged = {k: v for k, v in {**first, **TODO_META, **meta}.items() if v is not None}
        path = self.root / "projects" / project / "todos" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        if "## Done when" not in body:
            body += DONE_WHEN
        path.write_text(dump_frontmatter(merged) + f"\n# {title or slug}\n\n{body}")
        return path


class TreeTodosTest(TodoTestCase):
    def test_todos_none_written_returns_empty(self):
        self.assertEqual(self.tree.todos(), [])

    def test_todos_one_written_returns_it_with_fields(self):
        self.write_todo(
            "api", "review", title="Review PR 17", due="2026-12-20", parent="../issues/epic.md", blocked_by=["a.md"]
        )

        (todo,) = self.tree.todos()

        self.assertEqual(
            (todo.project, todo.title, todo.due, todo.parent, todo.blocked_by),
            ("api", "Review PR 17", datetime.date(2026, 12, 20), "../issues/epic.md", ["a.md"]),
        )

    def test_todos_are_not_issues(self):
        self.write_todo("api", "review")

        self.assertEqual(self.tree.issues(), [])


class CheckTodosTest(TodoTestCase):
    def messages(self, level=None):
        return [f.message for f in check_tree(self.tree, today=TODAY) if level is None or f.level == level]

    def assertError(self, fragment):
        errors = self.messages("error")
        self.assertTrue(any(fragment in m for m in errors), f"no error with {fragment!r} in {errors}")

    def test_check_minimal_todo_reports_nothing(self):
        self.write_todo("api", "review")

        self.assertEqual(self.messages(), [])

    def test_check_todo_with_due_parent_and_blockers_reports_nothing(self):
        self.write_issue("api", "epic")
        self.write_todo("api", "other")
        self.write_todo(
            "api",
            "review",
            due="2026-12-20",
            parent="../issues/epic.md",
            blocked_by=["other.md", "https://github.com/acme/api/pull/1"],
        )

        self.assertEqual(self.messages(), [])

    def test_check_todo_unknown_key_is_error(self):
        self.write_todo("api", "review", plan="now")

        self.assertError("unknown key 'plan'")

    def test_check_todo_scores_are_errors(self):
        self.write_todo("api", "review", complexity=2)

        self.assertError("unknown key 'complexity'")

    def test_check_todo_bad_status_is_error(self):
        self.write_todo("api", "review", status="blocked")

        self.assertError("status 'blocked'")

    def test_check_todo_bad_due_is_error(self):
        self.write_todo("api", "review", due="friday")

        self.assertError("due 'friday'")

    def test_check_todo_missing_since_is_error(self):
        self.write_todo("api", "review", since=None)

        self.assertError("since")

    def test_check_todo_parent_missing_is_error(self):
        self.write_todo("api", "review", parent="../issues/gone.md")

        self.assertError("parent")

    def test_check_todo_parent_that_is_a_todo_is_error(self):
        self.write_todo("api", "other")
        self.write_todo("api", "review", parent="other.md")

        self.assertError("parent")

    def test_check_todo_blocker_missing_is_error(self):
        self.write_todo("api", "review", blocked_by=["gone.md"])

        self.assertError("gone.md")

    def test_check_todo_blocked_by_itself_is_error(self):
        self.write_todo("api", "review", blocked_by=["review.md"])

        self.assertError("itself")

    def test_check_todo_blocked_by_not_a_list_is_error(self):
        self.write_todo("api", "review", blocked_by="other.md")

        self.assertError("blocked_by")

    def test_check_todo_without_frontmatter_is_warning(self):
        path = self.root / "projects" / "api" / "todos" / "old.md"
        path.parent.mkdir(parents=True)
        path.write_text("# Old\n")

        self.assertIn("no frontmatter; not a todo yet", self.messages("warning"))


class RenderTodosTest(TodoTestCase):
    def roadmap(self, project="api"):
        generate(self.tree, today=TODAY)
        path = self.root / "ROADMAP.md" if project is None else self.root / "projects" / project / "ROADMAP.md"
        return path.read_text()

    def todo_rows(self, project="api"):
        section = self.roadmap(project).split("## Todos", 1)[1].split("\n## ", 1)[0]
        return [line for line in section.splitlines() if line.startswith("| ") and not line.startswith("| #")]

    def test_roadmap_without_open_todos_has_no_todos_section(self):
        self.write_todo("api", "old", status="done")

        self.assertNotIn("## Todos", self.roadmap())

    def test_roadmap_open_todo_is_listed_with_due(self):
        self.write_todo("api", "review", title="Review PR 17", due="2026-12-20")

        self.assertEqual(self.todo_rows(), ["| 1 | api:1 | [Review PR 17](todos/review.md) | 2026-12-20 |  |  |"])

    def test_roadmap_todos_sorted_by_due_then_undated_then_blocked(self):
        self.write_todo("api", "blocked", due="2026-12-18", blocked_by=["https://github.com/acme/api/pull/1"])
        self.write_todo("api", "undated")
        self.write_todo("api", "late", due="2026-12-30")
        self.write_todo("api", "soon", due="2026-12-19")

        titles = [row.split("[", 1)[1].split("]", 1)[0] for row in self.todo_rows()]

        self.assertEqual(titles, ["soon", "late", "undated", "blocked"])

    def test_roadmap_todo_shows_parent_and_open_blockers(self):
        self.write_issue("api", "epic", title="The epic")
        self.write_issue("api", "gate", title="The gate")
        self.write_issue("api", "closed", title="Closed one", status="done", since="2026-12-10")
        self.write_todo(
            "api",
            "review",
            parent="../issues/epic.md",
            blocked_by=["../issues/gate.md", "../issues/closed.md", "https://github.com/acme/api/pull/1"],
        )

        self.assertEqual(
            self.todo_rows(),
            [
                "| 1 | api:4 | [review](todos/review.md) |  | [The epic](issues/epic.md) | "
                "[The gate](issues/gate.md), [#1](https://github.com/acme/api/pull/1) |"
            ],
        )

    def test_roadmap_todo_with_only_closed_blockers_is_not_blocked(self):
        self.write_todo("api", "first", status="done", since="2026-12-10")
        self.write_todo("api", "second", blocked_by=["first.md"])

        self.assertEqual(self.todo_rows(), ["| 1 | api:2 | [second](todos/second.md) |  |  |  |"])

    def test_global_roadmap_lists_todos_with_project(self):
        self.write_todo("api", "review", due="2026-12-20")

        self.assertEqual(
            self.todo_rows(project=None),
            ["| 1 | api:1 | [review](projects/api/todos/review.md) | api | 2026-12-20 |  |  |"],
        )

    def test_resolve_ref_project_todos_rank_returns_todo_path(self):
        path = self.write_todo("api", "review")
        generate(self.tree, today=TODAY)

        self.assertEqual(resolve_ref(self.tree, "api:todos:1"), path.resolve())

    def test_resolve_ref_global_todos_rank_returns_todo_path(self):
        path = self.write_todo("api", "review")
        generate(self.tree, today=TODAY)

        self.assertEqual(resolve_ref(self.tree, "todos:1"), path.resolve())


class TodoCliTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.epic = Path(self.run_cli("issue", "new", "task", "The epic", "-p", "api")[1].strip())

    def new(self, title="Review PR 17", *extra):
        code, out, err = self.run_cli("todo", "new", title, "-p", "api", *extra)
        self.assertEqual(code, 0, err)
        return Path(out.strip())

    def meta(self, path):
        return parse_note(path.read_text())[0]

    def test_todo_new_writes_open_todo_in_todos_folder(self):
        path = self.new()

        self.assertEqual(path, self.root / "projects" / "api" / "todos" / "2-review-pr-17.md")
        self.assertEqual(
            self.meta(path),
            {
                "id": 2,
                "status": "open",
                "since": "2026-12-17",
                "created": "2026-12-17",
                "due": "",
                "parent": "",
                "blocked_by": [],
            },
        )

    def test_todo_new_with_due_parent_and_blockers_stores_relative_paths(self):
        other = self.new("Other")

        path = self.new(
            "Review", "--due", "2026-12-20", "--parent", str(self.epic), "--blocked-by", str(other),
            "--blocked-by", "https://github.com/acme/api/pull/1",
        )  # fmt: skip

        meta = self.meta(path)
        self.assertEqual(
            (meta["due"], meta["parent"], meta["blocked_by"]),
            ("2026-12-20", "../issues/1-the-epic.md", ["2-other.md", "https://github.com/acme/api/pull/1"]),
        )

    def test_todo_new_bad_due_fails_and_writes_nothing(self):
        code, _, err = self.run_cli("todo", "new", "Review", "-p", "api", "--due", "friday")

        self.assertEqual((code, list((self.root / "projects" / "api").glob("todos/*.md"))), (2, []))
        self.assertIn("friday", err)

    def test_todo_new_parent_that_is_a_todo_fails(self):
        other = self.new("Other")

        code, _, err = self.run_cli("todo", "new", "Review", "-p", "api", "--parent", str(other))

        self.assertEqual(code, 2)
        self.assertIn("not an epic or issue note", err)

    def test_todo_list_json_marks_blocked_todos(self):
        self.new("Free")
        self.new("Waiting", "--blocked-by", str(self.epic))

        _, out, _ = self.run_cli("todo", "list", "--json")

        rows = {c["title"]: (c["blocked"], c["open_blockers"]) for c in json.loads(out)["todos"]}
        self.assertEqual(rows, {"Free": (False, []), "Waiting": (True, ["../issues/1-the-epic.md"])})

    def test_todo_list_by_default_hides_closed_todos(self):
        self.new("Open one")
        self.run_cli("todo", "close", str(self.new("Closed one")))

        _, out, _ = self.run_cli("todo", "list", "--json")

        self.assertEqual([c["title"] for c in json.loads(out)["todos"]], ["Open one"])

    def test_todo_list_all_shows_closed_todos(self):
        self.new("Open one")
        self.run_cli("todo", "close", str(self.new("Closed one")))

        _, out, _ = self.run_cli("todo", "list", "--all", "--json")

        self.assertEqual(sorted(c["title"] for c in json.loads(out)["todos"]), ["Closed one", "Open one"])

    def test_todo_list_text_shows_due_and_title(self):
        self.new("Review", "--due", "2026-12-20")

        _, out, _ = self.run_cli("todo", "list")

        self.assertEqual(out.splitlines()[1].split(), ["api:2", "open", "+3d", "Review"])

    def test_todo_close_sets_done_and_since(self):
        path = self.new()

        code, _, _ = self.run_cli("todo", "close", str(path))

        self.assertEqual((code, self.meta(path)["status"], self.meta(path)["since"]), (0, "done", "2026-12-17"))

    def test_todo_close_twice_fails(self):
        path = self.new()
        self.run_cli("todo", "close", str(path))

        self.assertEqual(self.run_cli("todo", "close", str(path))[0], 2)

    def test_todo_reopen_sets_open(self):
        path = self.new()
        self.run_cli("todo", "close", str(path), "--wontfix")

        self.run_cli("todo", "reopen", str(path))

        self.assertEqual(self.meta(path)["status"], "open")

    def test_todo_close_by_reference(self):
        path = self.new()
        self.run_cli("forge")

        self.run_cli("todo", "close", "api:todos:1")

        self.assertEqual(self.meta(path)["status"], "done")

    def test_todo_edit_clears_due_and_adds_blocker(self):
        path = self.new("Review", "--due", "2026-12-20")

        code, _, err = self.run_cli("todo", "edit", str(path), "--due", "", "--add-blocked-by", str(self.epic))

        self.assertEqual(code, 0, err)
        self.assertEqual((self.meta(path)["due"], self.meta(path)["blocked_by"]), ("", ["../issues/1-the-epic.md"]))

    def test_todo_edit_to_invalid_value_writes_nothing(self):
        path = self.new()
        before = path.read_text()

        code, _, _ = self.run_cli("todo", "edit", str(path), "--due", "soon")

        self.assertEqual((code, path.read_text()), (2, before))

    def test_todo_show_prints_note(self):
        path = self.new()

        _, out, _ = self.run_cli("todo", "show", str(path))

        self.assertIn("# Review PR 17", out)

    def test_issue_transfer_rewrites_todo_parent_and_blockers(self):
        self.run_cli("project", "add", "web", "Web")
        path = self.new("Review", "--parent", str(self.epic), "--blocked-by", str(self.epic))

        self.run_cli("issue", "transfer", str(self.epic), "web")

        meta = self.meta(path)
        self.assertEqual(
            (meta["parent"], meta["blocked_by"]), ("../../web/issues/1-the-epic.md", ["../../web/issues/1-the-epic.md"])
        )

    def test_check_summary_counts_todos(self):
        self.new()

        _, out, _ = self.run_cli("forge", "--check")

        self.assertEqual(out.splitlines()[-1], "1 issues, 1 todos, 0 errors, 2 warnings")


if __name__ == "__main__":
    unittest.main()
