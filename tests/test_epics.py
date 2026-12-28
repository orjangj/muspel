import json
import unittest
from pathlib import Path

from muspel.model import parse_note
from tests.test_cli import CliTestCase

EPIC_SCORE = ("--score", "business_value=2", "--score", "risk_reduction=3")
TASK_SCORE = (*EPIC_SCORE, "--score", "job_size=2")


class EpicTestCase(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()

    def cli_ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def epic(self, title, *extra, scored=True):
        """A new epic, scored unless the test gives its own score or scored=False: an unscored epic is a draft."""
        score = EPIC_SCORE if scored and "--score" not in extra else ()
        return Path(self.cli_ok("issue", "new", title, "--type", "epic", "-p", "api", *score, *extra).strip())

    def issue(self, title, *extra, scored=True):
        """A new task, scored unless the test gives its own score or scored=False: an unscored issue is a draft."""
        score = TASK_SCORE if scored and "--score" not in extra else ()
        return Path(self.cli_ok("issue", "new", title, "--type", "task", "-p", "api", *score, *extra).strip())

    def meta(self, path):
        return parse_note(Path(path).read_text())[0]

    def roadmap(self):
        return (self.root / "projects" / "api" / "ROADMAP.md").read_text()

    def section(self, text, title):
        start = text.index(f"## {title}\n")
        end = text.find("\n## ", start + 1)
        return text[start : end if end != -1 else len(text)]

    def check(self):
        self.run_cli("forge")
        code, out, _ = self.run_cli("forge", "--check", "--json")
        return code, json.loads(out)


class EpicNewTest(EpicTestCase):
    def test_epic_new_writes_note_in_issues_folder(self):
        path = self.epic("Login rework", "--due", "2027-01-31")

        self.assertEqual(path.parent, self.root / "projects" / "api" / "issues")
        meta = self.meta(path)
        self.assertEqual((meta["status"], str(meta["due"])), ("open", "2027-01-31"))

    def test_epic_new_writes_goal_and_done_when_sections(self):
        path = self.epic("Login rework")

        text = path.read_text()
        self.assertLess(text.index("## Goal\n"), text.index("## Done when\n"))

    def test_epic_new_bad_due_fails_and_writes_nothing(self):
        code, _, err = self.run_cli("issue", "new", "Login rework", "--type", "epic", "-p", "api", "--due", "soon")

        self.assertEqual(code, 2)
        self.assertIn("due", err)
        self.assertEqual(list((self.root / "projects" / "api" / "issues").glob("*.md")), [])

    def test_check_counts_epics_without_errors(self):
        self.epic("Login rework")

        code, result = self.check()

        self.assertEqual((code, result["errors"]), (0, 0))

    def test_check_epic_with_unknown_key_is_a_warning(self):
        path = self.epic("Login rework")
        path.write_text(path.read_text().replace("status: open", "status: open\ncolour: red"))

        code, result = self.check()

        self.assertEqual(code, 0)
        self.assertIn("unknown key 'colour'", json.dumps(result))


class EpicParentTest(EpicTestCase):
    def test_issue_edit_parent_epic_ref_is_accepted(self):
        epic = self.epic("Login rework")
        self.cli_ok("forge")
        issue = self.issue("Hash passwords")

        self.cli_ok("issue", "edit", str(issue), "--parent", "api:epics:1")

        self.assertEqual((self.meta(issue)["parent"], epic.name), ("api:1", "1-login-rework.md"))

    def test_issue_new_parent_sets_epic(self):
        epic = self.epic("Login rework")

        issue = self.issue("Hash passwords", "--parent", str(epic))

        self.assertEqual((self.meta(issue)["parent"], epic.name), ("api:1", "1-login-rework.md"))

    def test_issue_parent_issue_is_warning_naming_from_issue(self):
        parent = self.issue("Old epic")
        child = self.issue("Child")
        self.cli_ok("issue", "edit", str(child), "--parent", str(parent))

        code, result = self.check()

        self.assertEqual(code, 0)
        warnings = [f["message"] for f in result["findings"] if f["level"] == "warning"]
        self.assertTrue(any("--type epic" in w for w in warnings), warnings)


class EpicRoadmapTest(EpicTestCase):
    def test_roadmap_without_epics_has_no_epics_section(self):
        self.issue("Plain")

        self.cli_ok("forge")

        self.assertNotIn("## Epics", self.roadmap())

    def test_roadmap_epics_section_shows_due_and_done_count(self):
        epic = self.epic("Login rework", "--due", "2027-01-31")
        done = self.issue("Hash passwords", "--parent", str(epic))
        self.issue("Rate limit", "--parent", str(epic))
        self.issue("Review", "--parent", str(epic))
        self.cli_ok("issue", "close", str(done))

        self.cli_ok("forge")

        section = self.section(self.roadmap(), "Epics")
        self.assertIn("| # | ID | Epic | P | Due | Done |", section)
        self.assertIn(
            f"| 1 | api:1 | [Login rework](issues/{epic.name}) | 8 | 2027-01-31 | 1/3 |", section
        )  # 2 + 3 + 3

    def test_roadmap_epics_come_after_backlog(self):
        self.epic("Login rework")

        self.cli_ok("forge")

        text = self.roadmap()
        self.assertLess(text.index("## Backlog"), text.index("## Epics"))

    def test_roadmap_epics_dated_first_then_by_title(self):
        self.epic("Zeta")
        self.epic("Beta", "--due", "2027-03-01")
        self.epic("Alpha")
        self.epic("Gamma", "--due", "2027-02-01")

        self.cli_ok("forge")

        section = self.section(self.roadmap(), "Epics")
        order = [
            line.split("[")[1].split("]")[0] for line in section.splitlines() if line.startswith("| ") and "[" in line
        ]
        self.assertEqual(order, ["Gamma", "Beta", "Alpha", "Zeta"])

    def test_roadmap_closed_epic_is_not_listed(self):
        epic = self.epic("Login rework")
        self.cli_ok("issue", "close", str(epic))

        self.cli_ok("forge")

        self.assertNotIn("## Epics", self.roadmap())

    def test_roadmap_parent_cell_names_epic(self):
        epic = self.epic("Login rework")
        self.issue("Hash passwords", "--parent", str(epic))

        self.cli_ok("forge")

        self.assertIn(f"[Login rework](issues/{epic.name})", self.section(self.roadmap(), "Backlog"))

    def test_global_roadmap_lists_epics_with_project(self):
        self.epic("Login rework")

        self.cli_ok("forge")

        text = (self.root / "ROADMAP.md").read_text()
        self.assertIn("| # | ID | Epic | Project | P | Due | Done |", self.section(text, "Epics"))

    def test_generate_adding_epic_reports_no_rank_move(self):
        self.issue("Plain")
        self.cli_ok("forge")
        self.epic("Login rework")

        out = self.cli_ok("forge")

        self.assertNotIn("->", out)

    def test_history_groups_closed_issue_under_epic(self):
        epic = self.epic("Login rework")
        issue = self.issue("Hash passwords", "--parent", str(epic))
        self.cli_ok("issue", "close", str(issue))

        out = self.cli_ok("history", "--json")

        self.assertEqual(json.loads(out)["issues"][0]["epic"], "Login rework")


class EpicCommandTest(EpicTestCase):
    def test_epic_show_by_reference_prints_note(self):
        self.epic("Login rework")
        self.cli_ok("forge")

        out = self.cli_ok("issue", "show", "api:epics:1")

        self.assertIn("# Login rework", out)

    def test_epic_list_json_reports_children_counts(self):
        epic = self.epic("Login rework")
        self.issue("Hash passwords", "--parent", str(epic))

        out = self.cli_ok("issue", "list", "--type", "epic", "--json")

        row = json.loads(out)["issues"][0]
        self.assertEqual((row["title"], row["done"], row["total"]), ("Login rework", 0, 1))

    def test_epic_list_by_default_hides_closed_epics(self):
        self.epic("Open one")
        self.cli_ok("issue", "close", str(self.epic("Closed one")))

        out = self.cli_ok("issue", "list", "--type", "epic", "--json")

        self.assertEqual([e["title"] for e in json.loads(out)["issues"]], ["Open one"])

    def test_epic_list_all_shows_closed_epics(self):
        self.epic("Open one")
        self.cli_ok("issue", "close", str(self.epic("Closed one")))

        out = self.cli_ok("issue", "list", "--type", "epic", "--all", "--json")

        self.assertEqual(sorted(e["title"] for e in json.loads(out)["issues"]), ["Closed one", "Open one"])

    def test_epic_edit_due_changes_due(self):
        epic = self.epic("Login rework")

        self.cli_ok("issue", "edit", str(epic), "--due", "2027-02-01")

        self.assertEqual(str(self.meta(epic)["due"]), "2027-02-01")

    def test_epic_close_with_open_child_closes_and_warns(self):
        epic = self.epic("Login rework")
        self.issue("Hash passwords", "--parent", str(epic))

        out = self.cli_ok("issue", "close", str(epic))

        self.assertEqual(self.meta(epic)["status"], "done")
        self.assertIn('api: "Hash passwords" is still open', out)

    def test_epic_close_adds_an_outcome_section(self):
        epic = self.epic("Login rework")

        self.cli_ok("issue", "close", str(epic))

        self.assertIn("\n## Outcome\n", epic.read_text())

    def test_epic_close_wontfix_adds_no_outcome_section(self):
        epic = self.epic("Login rework")

        self.cli_ok("issue", "close", str(epic), "--wontfix")

        self.assertNotIn("## Outcome", epic.read_text())

    def test_check_warns_on_a_done_epic_without_outcome(self):
        epic = self.epic("Login rework")
        epic.write_text(epic.read_text().replace("status: open", "status: done"))

        _, out, err = self.run_cli("forge", "--check")

        self.assertIn("done but no ## Outcome section", out + err)

    def test_epic_reopen_sets_open(self):
        epic = self.epic("Login rework")
        self.cli_ok("issue", "close", str(epic))

        self.cli_ok("issue", "reopen", str(epic))

        self.assertEqual(self.meta(epic)["status"], "open")


class EpicFromIssueTest(EpicTestCase):
    def setUp(self):
        super().setUp()
        self.old = self.issue("Sensor bugs")
        self.child = self.issue("CO2 drift")
        self.cli_ok("issue", "edit", str(self.child), "--parent", str(self.old))
        self.helper = self.issue("Triage", "--parent", str(self.old))
        self.linker = self.issue("Links to it")
        self.linker.write_text(self.linker.read_text() + f"\nSee [the bugs]({self.old.name}).\n")

    def test_from_issue_turns_the_issue_into_an_epic_in_place(self):
        out = self.cli_ok("issue", "edit", str(self.old), "--type", "epic")

        epic = Path(out.strip())
        self.assertEqual(epic, self.old)
        self.assertIn("# Sensor bugs", epic.read_text())
        self.assertEqual((self.meta(epic)["type"], self.meta(epic)["status"]), ("epic", "open"))

    def test_from_issue_leaves_children_unchanged(self):
        before = (self.meta(self.child)["parent"], self.meta(self.helper)["parent"])

        self.cli_ok("issue", "edit", str(self.old), "--type", "epic")

        self.assertEqual((self.meta(self.child)["parent"], self.meta(self.helper)["parent"]), before)

    def test_from_issue_leaves_links_unchanged(self):
        self.cli_ok("issue", "edit", str(self.old), "--type", "epic")

        self.assertIn(f"]({self.old.name})", self.linker.read_text())

    def test_from_issue_leaves_tree_without_errors_or_parent_warnings(self):
        self.cli_ok("issue", "edit", str(self.old), "--type", "epic")

        code, result = self.check()

        self.assertEqual(code, 0)
        self.assertNotIn("from-issue", json.dumps(result))

    def test_from_issue_closed_issue_gives_closed_epic(self):
        self.cli_ok("issue", "close", str(self.old))

        epic = Path(self.cli_ok("issue", "edit", str(self.old), "--type", "epic").strip())

        self.assertEqual(self.meta(epic)["status"], "done")

    def test_from_issue_with_own_parent_fails(self):
        top = self.epic("Top")
        self.cli_ok("issue", "edit", str(self.old), "--parent", str(top))

        code, _, err = self.run_cli("issue", "edit", str(self.old), "--type", "epic")

        self.assertEqual(code, 2)
        self.assertIn("parent", err)
        self.assertEqual(self.meta(self.old)["type"], "task")


class EpicTransferTest(EpicTestCase):
    def test_transfer_keeps_epic_parent(self):
        self.assertEqual(self.run_cli("project", "add", "web", "Frontend")[0], 0)
        epic = self.epic("Login rework")
        issue = self.issue("Hash passwords", "--parent", str(epic))

        new = Path(self.cli_ok("issue", "transfer", str(issue), "web").strip())

        self.assertEqual(self.meta(new)["parent"], "api:1")

    def transfer_epic(self, *extra):
        self.assertEqual(self.run_cli("project", "add", "web", "Frontend")[0], 0)
        self.epic_path = self.epic("Login rework")
        self.child = self.issue("Hash passwords", "--parent", str(self.epic_path))
        out = self.cli_ok("issue", "transfer", str(self.epic_path), *extra, "--json")
        return json.loads(out)

    def test_transfer_epic_moves_it_with_its_text(self):
        result = self.transfer_epic("web")
        new = self.root / result["path"]

        self.assertEqual((new.parent.parent.name, self.meta(new)["type"]), ("web", "epic"))
        self.assertIn("# Login rework", new.read_text())

    def test_transfer_epic_repoints_its_children(self):
        result = self.transfer_epic("web")

        new = str(self.root / "projects" / "web" / "issues" / "1-login-rework.md")
        self.assertEqual((self.meta(self.child)["parent"], result["path"]), ("web:1", new))

    def test_transfer_epic_lists_the_old_path_as_removed(self):
        result = self.transfer_epic("web")

        self.assertEqual(result["removed"], [str(self.epic_path)])

    def test_transfer_epic_into_shared_sets_projects(self):
        result = self.transfer_epic("shared", "--projects", "api,web")

        self.assertEqual(self.meta(self.root / result["path"])["projects"], ["api", "web"])


if __name__ == "__main__":
    unittest.main()


class EpicChildrenTest(EpicTestCase):
    """`issue list --parent` filters by epic; `epic list --children` nests the children."""

    def setUp(self):
        super().setUp()
        self.login = self.epic("Login rework")
        self.issue("Hash passwords", "--parent", str(self.login))
        self.issue("Unrelated")
        self.cli_ok("issue", "close", str(self.issue("Old step", "--parent", str(self.login))))
        self.cli_ok("forge")

    def titles(self, *args, key):
        return [row["title"] for row in json.loads(self.cli_ok(*args, "--json"))[key]]

    def test_issue_list_parent_lists_only_open_children_of_the_epic(self):
        self.assertEqual(self.titles("issue", "list", "--parent", "api:epics:1", key="issues"), ["Hash passwords"])

    def test_issue_list_parent_all_adds_closed_children(self):
        titles = self.titles("issue", "list", "--parent", str(self.login), "--all", key="issues")
        self.assertEqual(sorted(titles), ["Hash passwords", "Old step"])

    def test_issue_list_parent_that_is_not_an_epic_is_an_error(self):
        code, _, err = self.run_cli("issue", "list", "--parent", "api:backlog:1")
        self.assertNotEqual(code, 0)
        self.assertIn("not an epic note", err)

    def test_epic_list_children_json_lists_open_issues(self):
        row = json.loads(self.cli_ok("issue", "list", "--type", "epic", "--children", "--json"))["issues"][0]
        self.assertEqual([(c["kind"], c["title"]) for c in row["children"]], [("issue", "Hash passwords")])

    def test_epic_list_children_lists_issues_by_section_then_priority(self):
        self.cli_ok("issue", "edit", str(self.issue("Later step", "--parent", str(self.login))), "--plan", "now")

        row = json.loads(self.cli_ok("issue", "list", "--type", "epic", "--children", "--json"))["issues"][0]

        self.assertEqual([c["title"] for c in row["children"]][:2], ["Later step", "Hash passwords"])

    def test_epic_list_children_all_adds_closed_children(self):
        row = json.loads(self.cli_ok("issue", "list", "--type", "epic", "--children", "--all", "--json"))["issues"][0]
        self.assertIn("Old step", [c["title"] for c in row["children"]])

    def test_epic_list_without_children_has_no_children_key(self):
        row = json.loads(self.cli_ok("issue", "list", "--type", "epic", "--json"))["issues"][0]
        self.assertNotIn("children", row)

    def test_epic_list_children_text_indents_children_under_the_epic(self):
        lines = self.cli_ok("issue", "list", "--type", "epic", "--children").splitlines()
        self.assertEqual([line.split()[0] for line in lines[1:]], ["api:1", "api:2"])
        self.assertIn("  Login rework", lines[1])
        self.assertIn("    Hash passwords", lines[2])


class BlockedStatusTest(EpicTestCase):
    """An open note with an open blocker shows `blocked` as its status in the tables; JSON keeps `open`."""

    def setUp(self):
        super().setUp()
        self.gate = self.issue("Gate")
        self.issue("Waiting", "--blocked-by", str(self.gate))

    def status_of(self, *args):
        header, *lines = self.cli_ok(*args).splitlines()

        def cell(line, name):
            start = header.index(name)
            rest = header[start + len(name) :]
            end = start + len(name) + len(rest) - len(rest.lstrip()) if rest.strip() else None
            return line[start:end].strip()

        return {cell(line, "TITLE"): cell(line, "STATUS") for line in lines}

    def test_issue_list_shows_blocked_status(self):
        self.assertEqual(self.status_of("issue", "list"), {"Gate": "open", "Waiting": "blocked"})

    def test_issue_list_status_blocked_lists_only_blocked_issues(self):
        self.assertEqual(list(self.status_of("issue", "list", "--status", "blocked")), ["Waiting"])

    def test_issue_list_status_open_includes_blocked_issues(self):
        self.assertEqual(sorted(self.status_of("issue", "list", "--status", "open")), ["Gate", "Waiting"])

    def test_issue_list_json_keeps_open_status_and_blocked_flag(self):
        rows = json.loads(self.cli_ok("issue", "list", "--json"))["issues"]
        self.assertEqual({r["title"]: (r["status"], r["blocked"]) for r in rows}["Waiting"], ("open", True))

    def test_issue_is_open_again_once_its_blocker_closes(self):
        self.cli_ok("issue", "close", str(self.gate))
        self.assertEqual(self.status_of("issue", "list"), {"Waiting": "open"})

    def test_epic_list_children_shows_blocked_child(self):
        epic = self.epic("Rework")
        self.issue("Child", "--parent", str(epic), "--blocked-by", str(self.gate))
        row = json.loads(self.cli_ok("issue", "list", "--type", "epic", "--children", "--json"))["issues"][0]
        self.assertEqual([(c["status"], c["blocked"]) for c in row["children"]], [("open", True)])
        self.assertIn("blocked", self.cli_ok("issue", "list", "--type", "epic", "--children").splitlines()[2].split())
