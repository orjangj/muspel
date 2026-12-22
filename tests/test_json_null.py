"""Every `--json` output marks an unset value with null, an empty list with [], and gives each row of a kind the
same keys."""

import json
import unittest

from muspel.render import JSON_VERSION
from tests.test_cli import CliTestCase

COMMANDS = [
    ("list", "--all"),
    ("issue", "list", "--all"),
    ("todo", "list", "--all"),
    ("epic", "list", "--all", "--children"),
    ("draft", "list"),
    ("project", "list"),
    ("history",),
    ("forge", "--check"),
]


def empty_strings(value, path=""):
    """The paths in value that hold an empty string."""
    if isinstance(value, dict):
        return [p for k, v in value.items() for p in empty_strings(v, f"{path}.{k}")]
    if isinstance(value, list):
        return [p for v in value for p in empty_strings(v, f"{path}[]")]
    return [path] if value == "" else []


class JsonNullTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.ok("epic", "new", "-p", "api", "Checkout")
        self.ok("issue", "new", "-p", "api", "task", "Bare task")
        self.ok(
            "issue",
            "new",
            "-p",
            "api",
            "bug",
            "Scored bug",
            "--score",
            "business_value=3",
            "--score",
            "risk_reduction=2",
            "--score",
            "job_size=1",
        )
        self.ok("issue", "new", "-p", "api", "feature", "Shipped feature")
        self.ok("issue", "close", "api:4")
        self.ok("todo", "new", "Renew cert", "-p", "api")
        self.ok("draft", "new", "-p", "api", "An idea")

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def data(self, *args):
        code, out, err = self.run_cli(*args, "--json")
        self.assertIn(code, (0, 1), err)
        return json.loads(out)

    def rows(self, kind, *args):
        return {row["ref"]: row for row in self.data(*args)[kind]}

    def test_no_output_holds_an_empty_string(self):
        for command in COMMANDS:
            with self.subTest(command=command):
                self.assertEqual(empty_strings(self.data(*command)), [])

    def test_every_output_has_version_5(self):
        self.assertEqual(JSON_VERSION, 5)
        for command in COMMANDS:
            with self.subTest(command=command):
                self.assertEqual(self.data(*command)["version"], 5)

    def test_unset_issue_fields_are_null(self):
        row = self.rows("issues", "issue", "list")["api:2"]

        for key in ("subtype", "due", "effective_due", "parent", "upstream", "score", "outcome"):
            with self.subTest(key=key):
                self.assertIsNone(row[key])

    def test_empty_issue_lists_are_empty_lists(self):
        row = self.rows("issues", "issue", "list")["api:2"]

        for key in ("projects", "evidence", "blocked_by", "open_blockers", "open_blocker_refs", "file_to"):
            with self.subTest(key=key):
                self.assertEqual(row[key], [])

    def test_a_score_keeps_the_inputs_given(self):
        row = self.rows("issues", "issue", "list")["api:3"]

        self.assertEqual(row["score"], {"business_value": 3, "risk_reduction": 2, "job_size": 1})

    def test_every_issue_row_has_the_same_keys(self):
        rows = self.data("issue", "list", "--all")["issues"]

        self.assertEqual(len({tuple(sorted(r)) for r in rows}), 1)

    def test_every_row_of_a_kind_in_list_has_the_same_keys(self):
        data = self.data("list", "--all")
        for kind in ("epics", "issues", "todos", "drafts"):
            with self.subTest(kind=kind):
                self.assertEqual(len({tuple(sorted(r)) for r in data[kind]}), 1)

    def test_unset_todo_and_epic_fields_are_null(self):
        todo = self.rows("todos", "todo", "list")["api:5"]
        epic = self.rows("epics", "epic", "list")["api:1"]

        self.assertEqual(
            (todo["due"], todo["effective_due"], todo["parent"], todo["blocked_by"]), (None, None, None, [])
        )
        self.assertIsNone(epic["due"])

    def test_a_closed_issue_in_history_has_a_null_outcome_without_one(self):
        row = self.rows("issues", "history")["api:4"]

        self.assertIsNone(row["outcome"])

    def test_a_project_without_description_has_a_null_description(self):
        self.ok("project", "add", "web", "Web shop")
        project = self.root / "projects" / "web" / "PROJECT.md"
        project.write_text(
            "".join(line for line in project.read_text().splitlines(True) if not line.startswith("description:"))
        )

        rows = {p["name"]: p for p in self.data("project", "list")["projects"]}

        self.assertIsNone(rows["web"]["description"])


if __name__ == "__main__":
    unittest.main()
