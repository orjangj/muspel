import datetime
import json

from muspel.check import check_tree
from muspel.render import generate
from muspel.tree import BEGIN, END
from tests.helpers import TreeTestCase
from tests.test_epics import EpicTestCase

TODAY = datetime.date(2026, 12, 17)
HIGH = {"business_value": 8, "risk_reduction": 8, "job_size": 1}  # priority 17
LOW = {"business_value": 1, "risk_reduction": 1, "job_size": 8}  # priority 0.4


class InheritanceFixture(TreeTestCase):
    """Projects api and web; the issue `peer` (priority 3) sits in Now of api."""

    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")
        self.write_issue("api", "peer", title="Peer")

    def rows(self, project="api"):
        generate(self.tree, today=TODAY)
        text = (self.root / "projects" / project / "ROADMAP.md").read_text()
        now = text[text.index(BEGIN) : text.index(END)].split("## Next")[0]
        return [line.split(" | ") for line in now.splitlines() if line.startswith("| ") and line[2].isdigit()]

    def titles(self, project="api"):
        return [row[2].split("]")[0].lstrip("[") for row in self.rows(project)]


class InheritanceTest(InheritanceFixture):
    """A blocker ranks at the priority of the most urgent open issue that waits for it, directly or through a
    chain."""

    def test_roadmap_blocker_of_higher_issue_ranks_above_its_peers(self):
        self.write_issue("api", "gate", title="Gate", **LOW)
        self.write_issue("api", "x", title="X", blocked_by=["gate.md"], **HIGH)

        self.assertEqual(self.titles(), ["Gate", "X", "Peer"])

    def test_roadmap_raised_blocker_shows_both_priorities_and_the_source(self):
        self.write_issue("api", "gate", title="Gate", **LOW)
        self.write_issue("api", "x", title="X", id=9, blocked_by=["gate.md"], **HIGH)

        gate = next(row for row in self.rows() if "Gate" in row[2])

        self.assertIn("0.4 (17 from api:9)", gate)

    def test_roadmap_blocker_without_raise_shows_its_own_priority(self):
        self.write_issue("api", "gate", title="Gate", **HIGH)
        self.write_issue("api", "x", title="X", blocked_by=["gate.md"], **LOW)

        gate = next(row for row in self.rows() if "Gate" in row[2])

        self.assertIn("17", gate)

    def test_roadmap_blocker_of_a_blocker_is_raised_through_the_chain(self):
        self.write_issue("api", "root", title="Root", **LOW)
        self.write_issue("api", "gate", title="Gate", blocked_by=["root.md"], **LOW)
        self.write_issue("api", "x", title="X", id=9, blocked_by=["gate.md"], **HIGH)

        self.assertEqual(self.titles()[0], "Root")
        self.assertIn("0.4 (17 from api:9)", self.rows()[0])

    def test_roadmap_waiter_planned_later_does_not_raise_its_blocker(self):
        self.write_issue("api", "gate", title="Gate", **LOW)
        self.write_issue("api", "x", title="X", plan="backlog", blocked_by=["gate.md"], **HIGH)

        self.assertEqual(self.titles(), ["Peer", "Gate"])

    def test_roadmap_closed_waiter_does_not_raise_its_blocker(self):
        self.write_issue("api", "gate", title="Gate", **LOW)
        self.write_issue(
            "api", "x", title="X", status="done", since="2026-12-10", blocked_by=["gate.md"], body="## Outcome\n\nOk.\n"
        )

        self.assertEqual(self.titles(), ["Peer", "Gate"])

    def test_roadmap_blocker_in_another_project_is_raised_in_its_own_roadmap(self):
        self.write_issue("web", "gate", title="Gate", **LOW)
        self.write_issue("web", "other", title="Other")
        self.write_issue("api", "x", title="X", blocked_by=["../../web/issues/gate.md"], **HIGH)

        self.assertEqual(self.titles("web"), ["Gate", "Other"])

    def test_generate_blocked_by_cycle_ends(self):
        self.write_issue("api", "a", title="A", blocked_by=["b.md"], **LOW)
        self.write_issue("api", "b", title="B", blocked_by=["a.md"], **HIGH)

        self.assertEqual(sorted(self.titles()), ["A", "B", "Peer"])


class CycleCheckTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def messages(self, level):
        return [f.message for f in check_tree(self.tree, today=TODAY) if f.level == level]

    def test_check_blocked_by_cycle_is_error_on_each_note_in_it(self):
        self.write_issue("api", "a", blocked_by=["b.md"])
        self.write_issue("api", "b", blocked_by=["c.md"])
        self.write_issue("api", "c", blocked_by=["a.md"])

        errors = [m for m in self.messages("error") if "cycle" in m]

        self.assertEqual(len(errors), 3)

    def test_check_blocked_by_chain_without_cycle_reports_nothing(self):
        self.write_issue("api", "a", blocked_by=["b.md"])
        self.write_issue("api", "b", blocked_by=["c.md"])
        self.write_issue("api", "c")

        self.assertEqual(self.messages("error"), [])

    def test_check_next_issue_blocked_by_backlog_issue_is_warning(self):
        self.write_issue("api", "gate", plan="backlog")
        self.write_issue("api", "x", plan="next", blocked_by=["gate.md"])

        self.assertTrue(any("gate.md" in m and "backlog" in m for m in self.messages("warning")))


class InheritanceListTest(EpicTestCase):
    def test_issue_list_json_gives_effective_priority_and_its_source(self):
        gate = self.issue("Gate", *self.score(LOW))
        self.issue("X", "--blocked-by", str(gate), *self.score(HIGH))

        rows = {r["title"]: r for r in json.loads(self.cli_ok("issue", "list", "--json"))["issues"]}

        self.assertEqual(rows["Gate"]["effective_priority"], 17)
        self.assertEqual(rows["Gate"]["raised_by"], rows["X"]["ref"])
        self.assertIsNone(rows["X"]["raised_by"])

    @staticmethod
    def score(values):
        return [arg for name, value in values.items() for arg in ("--score", f"{name}={value}")]


class PurePriorityOrderTest(InheritanceFixture):
    """muspel:68: the roadmap and `issue list` rank by effective priority alone; a blocker comes before what waits
    for it on a tie, and a blocked issue keeps its place."""

    def list_titles(self, project="api"):
        from muspel.ops import list_json

        rows = json.loads(list_json(self.tree, project=project))["issues"]
        return [r["title"] for r in rows if r["plan"] == "now"]

    def test_roadmap_blocked_issue_keeps_its_place_by_priority(self):
        self.write_issue("api", "gate", title="Gate", **HIGH)
        self.write_issue("api", "x", title="X", blocked_by=["gate.md"], business_value=8, risk_reduction=8)

        self.assertEqual(self.titles(), ["Gate", "X", "Peer"])

    def test_roadmap_blocker_ranks_before_its_waiter_on_a_tie(self):
        self.write_issue("api", "x", title="X", blocked_by=["gate.md"], **HIGH)
        self.write_issue("api", "gate", title="Gate", **HIGH)

        self.assertEqual(self.titles(), ["Gate", "X", "Peer"])

    def test_roadmap_chain_ranks_each_blocker_before_its_waiter(self):
        self.write_issue("api", "c", title="C", blocked_by=["b.md"], **LOW)
        self.write_issue("api", "b", title="B", blocked_by=["a.md"], **LOW)
        self.write_issue("api", "a", title="A", **LOW)
        self.write_issue("api", "top", title="Top", blocked_by=["c.md"], **HIGH)

        self.assertEqual(self.titles(), ["A", "B", "C", "Top", "Peer"])

    def test_issue_list_ranks_as_the_roadmap(self):
        self.write_issue("api", "gate", title="Gate", **LOW)
        self.write_issue("api", "x", title="X", blocked_by=["gate.md"], **HIGH)

        self.assertEqual(self.list_titles(), self.titles())

    def test_issue_list_ranks_sections_in_plan_order(self):
        self.write_issue("api", "later", title="Later", plan="backlog", **HIGH)
        self.write_issue("api", "soon", title="Soon", plan="next", **HIGH)

        from muspel.ops import list_json

        rows = json.loads(list_json(self.tree, project="api"))["issues"]
        self.assertEqual([r["title"] for r in rows], ["Peer", "Soon", "Later"])


class PriorityCellTest(EpicTestCase):
    def test_issue_list_text_marks_a_raised_priority_with_a_caret(self):
        gate = self.issue("Gate", *InheritanceListTest.score(LOW))
        self.issue("X", "--blocked-by", str(gate), *InheritanceListTest.score(HIGH))

        line = next(line for line in self.cli_ok("issue", "list").splitlines() if "Gate" in line)

        self.assertIn(" 17^ ", line)
        self.assertNotIn("from", line)

    def test_issue_list_text_names_the_issue_a_raised_blocker_blocks(self):
        gate = self.issue("Gate", *InheritanceListTest.score(LOW))
        x = self.issue("X", "--blocked-by", str(gate), *InheritanceListTest.score(HIGH))
        ref = self.meta(x)["id"]

        line = next(line for line in self.cli_ok("issue", "list").splitlines() if "Gate" in line)

        self.assertTrue(line.endswith(f"blocks api:{ref}"), line)
