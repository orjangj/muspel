import datetime
import json
import unittest
from pathlib import Path

from muspel.check import check_tree
from muspel.model import parse_note
from muspel.render import generate
from tests.helpers import TreeTestCase
from tests.test_cli import CliTestCase

TODAY = datetime.date(2026, 12, 17)


class CheckIssueBlockersTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def messages(self, level):
        return [f.message for f in check_tree(self.tree, today=TODAY) if f.level == level]

    def test_check_issue_blocked_by_note_and_url_reports_nothing(self):
        self.write_issue("api", "gate")
        self.write_issue("api", "x", blocked_by=["gate.md", "https://github.com/acme/api/pull/1"])

        self.assertEqual(self.messages("error") + self.messages("warning"), [])

    def test_check_issue_blocker_missing_is_error(self):
        self.write_issue("api", "x", blocked_by=["gone.md"])

        self.assertTrue(any("gone.md" in m for m in self.messages("error")))

    def test_check_issue_blocked_by_itself_is_error(self):
        self.write_issue("api", "x", blocked_by=["x.md"])

        self.assertTrue(any("itself" in m for m in self.messages("error")))

    def test_check_issue_blocked_by_not_a_list_is_error(self):
        self.write_issue("api", "x", blocked_by="gate.md")

        self.assertTrue(any("blocked_by" in m for m in self.messages("error")))

    def test_check_now_issue_blocked_by_backlog_issue_is_warning(self):
        self.write_issue("api", "gate", plan="backlog")
        self.write_issue("api", "x", plan="now", blocked_by=["gate.md"])

        self.assertTrue(any("gate.md" in m and "backlog" in m for m in self.messages("warning")))

    def test_check_now_issue_blocked_by_now_issue_reports_nothing(self):
        self.write_issue("api", "gate", plan="now")
        self.write_issue("api", "x", plan="now", blocked_by=["gate.md"])

        self.assertEqual(self.messages("warning"), [])

    def test_check_now_issue_blocked_by_closed_backlog_issue_reports_nothing(self):
        self.write_issue("api", "gate", plan="backlog", status="done", since="2026-12-10", body="## Outcome\n\nDone.\n")
        self.write_issue("api", "x", plan="now", blocked_by=["gate.md"])

        self.assertEqual(self.messages("warning"), [])


class RenderIssueBlockersTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def now_rows(self):
        generate(self.tree, today=TODAY)
        text = (self.root / "projects" / "api" / "ROADMAP.md").read_text()
        section = text.split("## Now", 1)[1].split("\n## ", 1)[0]
        return [line for line in section.splitlines() if line.startswith("| ")]

    def test_roadmap_table_has_blocked_by_column_last(self):
        self.write_issue("api", "x")

        self.assertTrue(self.now_rows()[0].endswith("| Upstream | Blocked by |"))

    def test_roadmap_blocked_issue_ranks_after_unblocked_despite_priority(self):
        self.write_issue("api", "gate", title="Gate", job_size=8, risk_reduction=1, business_value=1)
        self.write_issue(
            "api", "top", title="Top", job_size=1, risk_reduction=8, business_value=8, blocked_by=["gate.md"]
        )

        rows = self.now_rows()[1:]

        self.assertTrue(rows[0].startswith("| 1 | api:1 | [Gate](issues/gate.md) |"))
        self.assertTrue(rows[1].startswith("| 2 | api:2 | [Top](issues/top.md) |"))
        self.assertTrue(rows[1].endswith("| [Gate](issues/gate.md) |"))

    def test_roadmap_issue_with_closed_blocker_ranks_normally(self):
        self.write_issue("api", "gate", title="Gate", status="done", since="2026-12-10")
        self.write_issue("api", "low", title="Low", job_size=8, risk_reduction=1, business_value=1)
        self.write_issue(
            "api", "top", title="Top", job_size=1, risk_reduction=8, business_value=8, blocked_by=["gate.md"]
        )

        rows = self.now_rows()[1:]

        self.assertTrue(rows[0].startswith("| 1 | api:3 | [Top](issues/top.md) |"))
        self.assertTrue(rows[0].endswith("|  |"))


class IssueBlockersCliTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.gate = self.new("Gate")

    def new(self, title, *extra, project="api"):
        code, out, err = self.run_cli("issue", "new", title, "--type", "task", "-p", project, *extra)
        self.assertEqual(code, 0, err)
        return Path(out.strip())

    def meta(self, path):
        return parse_note(path.read_text())[0]

    def test_issue_new_blocked_by_stores_relative_paths_and_urls(self):
        path = self.new("Top", "--blocked-by", str(self.gate), "--blocked-by", "https://github.com/acme/api/pull/1")

        self.assertEqual(self.meta(path)["blocked_by"], ["1-gate.md", "https://github.com/acme/api/pull/1"])

    def test_issue_new_without_blocked_by_writes_an_empty_list(self):
        self.assertEqual(self.meta(self.gate)["blocked_by"], [])

    def test_issue_edit_append_blocked_by_appends(self):
        path = self.new("Top")

        code, _, err = self.run_cli("issue", "edit", str(path), "--append", "--blocked-by", str(self.gate))

        self.assertEqual((code, self.meta(path)["blocked_by"]), (0, ["1-gate.md"]), err)

    def test_issue_edit_blocked_by_empty_clears(self):
        path = self.new("Top", "--blocked-by", str(self.gate))

        self.run_cli("issue", "edit", str(path), "--blocked-by", "")

        self.assertEqual(self.meta(path)["blocked_by"], [])

    def test_issue_edit_blocked_by_itself_writes_nothing(self):
        path = self.new("Top")
        before = path.read_text()

        code, _, _ = self.run_cli("issue", "edit", str(path), "--append", "--blocked-by", str(path))

        self.assertEqual((code, path.read_text()), (2, before))

    def test_issue_transfer_rewrites_blockers_to_and_from_moved_issue(self):
        self.run_cli("project", "add", "web", "Web")
        waiting = self.new("Waiting", "--blocked-by", str(self.gate))
        other = self.new("Other")
        moved = self.new("Moved", "--blocked-by", str(other))

        self.run_cli("issue", "transfer", str(self.gate), "web")
        self.run_cli("issue", "transfer", str(moved), "web")

        new = self.root / "projects" / "web" / "issues" / "2-moved.md"
        self.assertEqual(
            (self.meta(waiting)["blocked_by"], self.meta(new)["blocked_by"]),
            (["../../web/issues/1-gate.md"], ["../../api/issues/3-other.md"]),
        )

    def test_issue_list_json_reports_open_blockers(self):
        self.new("Top", "--blocked-by", str(self.gate))

        _, out, _ = self.run_cli("issue", "list", "--json")

        rows = {i["title"]: (i["blocked"], i["open_blockers"]) for i in json.loads(out)["issues"]}
        self.assertEqual(rows, {"Gate": (False, []), "Top": (True, ["1-gate.md"])})


if __name__ == "__main__":
    unittest.main()
