import datetime
import json

from muspel.check import check_tree
from muspel.render import generate
from muspel.scoring import time_criticality
from muspel.tree import Tree
from tests.helpers import TreeTestCase
from tests.test_epics import EpicTestCase

TODAY = datetime.date(2026, 12, 17)


def days(n):
    return (TODAY + datetime.timedelta(days=n)).isoformat()


class TimeCriticalityTest(TreeTestCase):
    """time_criticality follows from the days left to the effective due date."""

    def test_no_due_date_gives_1(self):
        self.assertEqual(time_criticality(None, TODAY), 1)

    def test_more_than_90_days_gives_1(self):
        self.assertEqual(time_criticality(TODAY + datetime.timedelta(days=91), TODAY), 1)

    def test_90_days_gives_3(self):
        self.assertEqual(time_criticality(TODAY + datetime.timedelta(days=90), TODAY), 3)

    def test_30_days_gives_3(self):
        self.assertEqual(time_criticality(TODAY + datetime.timedelta(days=30), TODAY), 3)

    def test_29_days_gives_5(self):
        self.assertEqual(time_criticality(TODAY + datetime.timedelta(days=29), TODAY), 5)

    def test_7_days_gives_5(self):
        self.assertEqual(time_criticality(TODAY + datetime.timedelta(days=7), TODAY), 5)

    def test_6_days_gives_8(self):
        self.assertEqual(time_criticality(TODAY + datetime.timedelta(days=6), TODAY), 8)

    def test_overdue_gives_8(self):
        self.assertEqual(time_criticality(TODAY - datetime.timedelta(days=3), TODAY), 8)


class DueRankingTest(TreeTestCase):
    """An issue's priority uses the time_criticality of its effective due date: its own, or its epic's, or the
    earlier of both."""

    def setUp(self):
        super().setUp()
        self.add("api")
        self.tree.today = TODAY

    def issue(self, slug, **meta):
        self.write_issue("api", slug, business_value=2, risk_reduction=2, job_size=1, **meta)
        return next(i for i in self.load().issues() if i.path.stem == slug)

    def load(self):
        tree = Tree(self.root)
        tree.today = TODAY
        return tree

    def epic(self, slug, due):
        path = self.root / "projects/api/epics" / f"{slug}.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(
            f"---\nid: {self.next_test_id('api')}\nstatus: open\nsince: 2026-12-01\ncreated: 2026-12-01\n"
            f"due: {due}\n---\n\n# {slug}\n"
        )
        return f"../epics/{slug}.md"

    def test_issue_without_due_ranks_with_time_criticality_1(self):
        self.assertEqual(self.issue("a").priority, 5)

    def test_issue_due_in_5_days_ranks_with_time_criticality_8(self):
        self.assertEqual(self.issue("a", due=days(5)).priority, 12)

    def test_stored_time_criticality_does_not_count(self):
        self.assertEqual(self.issue("a", time_criticality=8).priority, 5)

    def test_issue_without_due_inherits_its_epics(self):
        parent = self.epic("e", days(5))
        issue = self.issue("a", parent=parent)

        self.assertEqual((issue.effective_due.isoformat(), issue.priority), (days(5), 12))

    def test_issue_due_before_its_epics_keeps_its_own(self):
        parent = self.epic("e", days(60))

        self.assertEqual(self.issue("a", parent=parent, due=days(5)).effective_due.isoformat(), days(5))

    def test_issue_due_after_its_epics_takes_the_epics(self):
        parent = self.epic("e", days(5))

        self.assertEqual(self.issue("a", parent=parent, due=days(60)).effective_due.isoformat(), days(5))

    def messages(self, level):
        return [f.message for f in check_tree(self.load(), today=TODAY) if f.level == level]

    def test_check_due_after_the_epics_warns(self):
        parent = self.epic("e", days(5))
        self.issue("a", parent=parent, due=days(60))

        self.assertTrue(any("after its epic's" in m for m in self.messages("warning")))

    def test_check_bad_due_is_error(self):
        self.issue("a", due="soon")

        self.assertIn("due 'soon' must be a date, YYYY-MM-DD", self.messages("error"))

    def test_check_stored_time_criticality_that_differs_warns(self):
        self.issue("a", time_criticality=8)

        self.assertTrue(any("time_criticality" in m and "due" in m for m in self.messages("warning")))

    def test_check_stored_time_criticality_on_a_closed_issue_reports_nothing(self):
        self.issue("a", status="done", since=days(-1), time_criticality=8)

        self.assertEqual([m for m in self.messages("warning") if "time_criticality" in m], [])

    def test_check_stored_time_criticality_that_matches_reports_nothing(self):
        self.issue("a", time_criticality=1)

        self.assertEqual([m for m in self.messages("warning") if "time_criticality" in m], [])

    def test_roadmap_ranks_by_derived_time_criticality(self):
        self.issue("later", title="Later")
        self.issue("soon", title="Soon", due=days(5))
        generate(self.load(), today=TODAY)
        text = (self.root / "projects/api/ROADMAP.md").read_text()

        self.assertLess(text.index("Soon"), text.index("Later"))


class DueCliTest(EpicTestCase):
    def test_issue_new_due_sets_the_date(self):
        path = self.issue("Ship", "--due", days(5))

        self.assertEqual(str(self.meta(path)["due"]), days(5))

    def test_issue_edit_due_sets_and_clears(self):
        path = self.issue("Ship")
        self.cli_ok("issue", "edit", str(path), "--due", days(5))
        self.cli_ok("issue", "edit", str(path), "--due", "")

        self.assertEqual(self.meta(path)["due"], "")

    def test_issue_edit_score_time_criticality_is_refused_with_due_hint(self):
        path = self.issue("Ship")

        code, _, err = self.run_cli("issue", "edit", str(path), "--score", "time_criticality=5")

        self.assertEqual(code, 2)
        self.assertIn("--due", err)

    def test_issue_list_shows_signed_days(self):
        self.issue("Soon", "--due", days(5))
        self.issue("Late", "--due", days(-3))

        out = self.cli_ok("issue", "list")

        self.assertIn("+5d", next(line for line in out.splitlines() if "Soon" in line))
        self.assertIn("-3d", next(line for line in out.splitlines() if "Late" in line))

    def test_issue_list_without_due_dates_has_no_due_column(self):
        self.issue("Ship")

        self.assertNotIn("DUE", self.cli_ok("issue", "list").splitlines()[0])

    def test_todo_list_shows_signed_days(self):
        self.todo("Renew", "--due", days(0))

        self.assertIn("0d", self.cli_ok("todo", "list"))

    def test_issue_list_json_keeps_the_date_and_gives_effective_due(self):
        self.epic("Release", "--due", days(5))
        self.issue("Child", "--parent", "api:1")

        row = json.loads(self.cli_ok("issue", "list", "--json"))["issues"][0]

        self.assertEqual((row["due"], row["effective_due"], row["time_criticality"]), (None, days(5), 8))
