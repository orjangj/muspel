import datetime
import json
import unittest

from muspel.render import generate, history, history_markdown, resolve_ref, text_table, write_block
from muspel.tree import BEGIN, END, MuspelError
from tests.helpers import TreeTestCase

TODAY = datetime.date(2026, 12, 17)


def block(text):
    return text[text.index(BEGIN) : text.index(END)]


class WriteBlockTest(TreeTestCase):
    def test_write_block_replaces_only_generated_part(self):
        path = self.root / "ROADMAP.md"
        path.write_text(f"# Mine\n\nHand text.\n\n{BEGIN}\nold\n{END}\n\nFooter.\n")

        write_block(path, "new")

        self.assertEqual(path.read_text(), f"# Mine\n\nHand text.\n\n{BEGIN}\nnew\n{END}\n\nFooter.\n")

    def test_write_block_without_markers_appends_block(self):
        path = self.root / "ROADMAP.md"
        path.write_text("# Mine\n")

        write_block(path, "new")

        self.assertEqual(path.read_text(), f"# Mine\n\n{BEGIN}\nnew\n{END}\n")


class ProjectRoadmapTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")

    def roadmap(self, project):
        generate(self.tree, today=TODAY)
        return block((self.root / "projects" / project / "ROADMAP.md").read_text())

    def test_roadmap_ranks_by_priority_within_section(self):
        self.write_issue("api", "low", title="Low", job_size=8, risk_reduction=1, business_value=1)
        self.write_issue("api", "high", title="High", job_size=1, risk_reduction=8, business_value=8)

        text = self.roadmap("api")

        self.assertIn("| 1 | [High](issues/high.md) |", text)
        self.assertIn("| 2 | [Low](issues/low.md) |", text)

    def test_roadmap_puts_issue_in_its_plan_section(self):
        self.write_issue("api", "later", title="Later", plan="backlog")

        text = self.roadmap("api")

        now, backlog = text.index("## Now"), text.index("## Backlog")
        self.assertGreater(text.index("[Later]"), backlog)
        self.assertIn("_None._", text[now:backlog])

    def test_roadmap_leaves_out_closed_issues(self):
        self.write_issue("api", "gone", title="Gone", status="done")

        self.assertNotIn("Gone", self.roadmap("api"))

    def test_roadmap_fractional_priority_shows_one_decimal(self):
        self.write_issue("api", "x", business_value=5, time_criticality=3, risk_reduction=2, job_size=3)

        self.assertIn("| 3.3 |", self.roadmap("api"))

    def test_roadmap_unscored_issue_shows_question_mark(self):
        self.write_issue("api", "x", job_size=None, risk_reduction=None, business_value=None)

        self.assertIn("| ? |", self.roadmap("api"))

    def test_roadmap_shows_evidence_parent_and_github(self):
        self.write_issue("api", "epic", title="Security findings")
        self.write_issue(
            "api",
            "x",
            type="bug",
            subtype=None,
            evidence=["static", "observed"],
            parent="epic.md",
            upstream="https://github.com/acme/api/issues/7",
        )

        text = self.roadmap("api")

        self.assertIn("| bug | static, observed |", text)
        self.assertIn("[Security findings](issues/epic.md)", text)
        self.assertIn("[#7](https://github.com/acme/api/issues/7)", text)

    def test_roadmap_includes_shared_issues_naming_the_project(self):
        self.write_issue("shared", "both", title="Both", projects=["api", "web"])
        self.write_issue("shared", "none", title="Nobody", projects=[])

        text = self.roadmap("api")

        self.assertIn("[Both](../shared/issues/both.md)", text)
        self.assertNotIn("Nobody", text)

    def test_roadmap_keeps_project_frontmatter_and_header(self):
        self.roadmap("api")

        text = (self.root / "projects" / "api" / "ROADMAP.md").read_text()

        self.assertTrue(text.startswith("---\ndescription: A project\n"))


class GlobalRoadmapTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")

    def roadmap(self):
        generate(self.tree, today=TODAY)
        return block((self.root / "ROADMAP.md").read_text())

    def test_global_ranks_now_across_projects_with_projects_column(self):
        self.write_issue("api", "a", title="A", job_size=3)
        self.write_issue("shared", "s", title="S", projects=["api", "web"], job_size=1)
        self.write_issue("shared", "n", title="N", projects=[], job_size=2)

        text = self.roadmap()

        self.assertIn("| 1 | [S](projects/shared/issues/s.md) | api, web |", text)
        self.assertIn("| 2 | [N](projects/shared/issues/n.md) | - |", text)
        self.assertIn("| 3 | [A](projects/api/issues/a.md) | api |", text)

    def test_global_leaves_backlog_out_and_counts_it(self):
        self.write_issue("api", "a", title="Waiting", plan="backlog")
        self.write_issue("api", "b", plan="now")

        text = self.roadmap()

        self.assertNotIn("Waiting", text)
        self.assertIn("| [api](projects/api/ROADMAP.md) | 1 | 0 | 1 | A project |", text)


class GenerateCheckTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.write_issue("api", "a")

    def test_generate_check_stale_tree_lists_files_without_writing(self):
        before = (self.root / "ROADMAP.md").read_text()

        changed = generate(self.tree, today=TODAY, check=True).changed

        self.assertIn(self.root / "ROADMAP.md", changed)
        self.assertEqual((self.root / "ROADMAP.md").read_text(), before)

    def test_generate_check_after_generate_lists_nothing(self):
        generate(self.tree, today=TODAY)

        self.assertEqual(generate(self.tree, today=TODAY, check=True).changed, [])

    def test_generate_check_does_not_delete_expired_notes(self):
        (self.root / "muspel.toml").write_text('[history]\non_expiry = "delete"\n')
        self.tree._config = None
        path = self.write_issue("api", "old", status="done", since="2024-01-01")

        result = generate(self.tree, today=TODAY, check=True)

        self.assertTrue(path.exists())
        self.assertEqual(result.deleted, [path])


class ResolveRefTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.high = self.write_issue("api", "high", job_size=1)
        self.low = self.write_issue("api", "low", job_size=5)
        generate(self.tree, today=TODAY)

    def test_resolve_ref_project_rank_returns_note(self):
        self.assertEqual(resolve_ref(self.tree, "api:now:2"), self.low)

    def test_resolve_ref_global_rank_returns_note(self):
        self.assertEqual(resolve_ref(self.tree, "now:1"), self.high)

    def test_resolve_ref_reads_table_as_last_generated(self):
        # now ranks first, but the roadmap is not regenerated
        self.write_issue("api", "low", job_size=1, risk_reduction=8, business_value=8)

        self.assertEqual(resolve_ref(self.tree, "api:now:1"), self.high)

    def test_resolve_ref_rank_past_end_raises(self):
        with self.assertRaises(MuspelError):
            resolve_ref(self.tree, "api:now:3")

    def test_resolve_ref_bad_forms_raise(self):
        for ref in ["api", "api:later:1", "api:now:x", "ghost:now:1", "backlog:1"]:
            with self.subTest(ref=ref), self.assertRaises(MuspelError):
                resolve_ref(self.tree, ref)


class HistoryTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")

    def done(self, project, slug, since, **meta):
        return self.write_issue(
            project, slug, title=slug, status="done", since=since, body=f"## Outcome\n\n{slug} shipped.\n", **meta
        )

    def titles(self, **kwargs):
        return [e.issue.title for g in history(self.tree, **kwargs).groups for sub in g.epics for e in sub.entries]

    def test_history_lists_done_newest_first(self):
        self.done("api", "old", "2026-10-01")
        self.done("api", "new", "2026-12-01")

        self.assertEqual(self.titles(), ["new", "old"])

    def test_history_leaves_out_open_and_wontfix_by_default(self):
        self.write_issue("api", "open")
        self.write_issue("api", "nope", status="wontfix")

        self.assertEqual(self.titles(), [])

    def test_history_all_includes_wontfix(self):
        self.write_issue("api", "nope", status="wontfix")

        self.assertEqual(self.titles(include_wontfix=True), ["nope"])

    def test_history_dates_are_inclusive(self):
        self.done("api", "before", "2026-09-30")
        self.done("api", "first", "2026-10-01")
        self.done("api", "last", "2026-12-31")

        titles = self.titles(since=datetime.date(2026, 10, 1), until=datetime.date(2026, 12, 31))

        self.assertEqual(titles, ["last", "first"])

    def test_history_one_project_includes_shared_issues_naming_it(self):
        self.done("api", "mine", "2026-12-01")
        self.done("web", "theirs", "2026-12-01")
        self.done("shared", "both", "2026-12-01", projects=["api", "web"])

        self.assertEqual(sorted(self.titles(project="api")), ["both", "mine"])

    def test_history_all_projects_lists_shared_issue_once(self):
        self.done("shared", "both", "2026-12-01", projects=["api", "web"])

        self.assertEqual(self.titles(), ["both"])

    def test_history_groups_by_epic_with_done_count(self):
        self.write_issue("api", "epic", title="Security")
        self.done("api", "a", "2026-12-01", parent="epic.md")
        self.write_issue("api", "b", parent="epic.md")
        self.done("api", "loose", "2026-12-02")

        text = history_markdown(history(self.tree), self.root)

        self.assertIn("### Security (1 of 2 done)", text)
        self.assertLess(text.index("### Security"), text.index("### No epic"))

    def test_history_project_without_epics_has_no_epic_heading(self):
        self.done("api", "a", "2026-12-01")

        text = history_markdown(history(self.tree), self.root)

        self.assertNotIn("###", text)

    def test_history_markdown_shows_summary_outcome_and_link(self):
        self.done(
            "api",
            "a",
            "2026-12-01",
            type="bug",
            subtype=None,
            evidence=["reproduced"],
            upstream="https://github.com/acme/api/issues/9",
        )
        self.done("api", "b", "2026-12-02")

        text = history_markdown(history(self.tree), self.root)

        self.assertIn("2 done: 1 bug, 1 task.", text)
        self.assertIn("- 2026-12-01 [a](projects/api/issues/a.md) ([#9](https://github.com/acme/api/issues/9))", text)
        self.assertIn("  a shipped.", text)

    def test_history_markdown_rebases_outcome_link_to_sibling_note(self):
        body = "## Outcome\n\nSee [b](b.md).\n"
        self.write_issue("api", "a", title="a", status="done", since="2026-12-01", body=body)

        text = history_markdown(history(self.tree), self.root / "projects" / "api")

        self.assertIn("  See [b](issues/b.md).", text)

    def test_history_markdown_keeps_url_and_anchor_links(self):
        body = "## Outcome\n\n[pr](https://github.com/acme/api/pull/1), [top](#top), [b](b.md#fix).\n"
        self.write_issue("api", "a", title="a", status="done", since="2026-12-01", body=body)

        text = history_markdown(history(self.tree), self.root)

        expected = "  [pr](https://github.com/acme/api/pull/1), [top](#top), [b](projects/api/issues/b.md#fix)."
        self.assertIn(expected, text)

    def test_history_json_is_versioned(self):
        self.done("api", "a", "2026-12-01")

        data = json.loads(history(self.tree).to_json(self.root))

        self.assertEqual(data["version"], 2)
        self.assertEqual(data["issues"][0]["title"], "a")

    def test_generate_writes_history_for_retention_window(self):
        self.done("api", "recent", "2026-06-01")
        self.done("api", "ancient", "2025-06-01")

        generate(self.tree, today=TODAY)

        text = (self.root / "projects" / "api" / "HISTORY.md").read_text()
        self.assertIn("recent", text)
        self.assertNotIn("ancient", text)
        self.assertTrue(self.root.joinpath("projects", "api", "issues", "ancient.md").exists())

    def test_generate_on_expiry_delete_removes_expired_notes(self):
        (self.root / "muspel.toml").write_text('[history]\non_expiry = "delete"\n')
        self.tree._config = None
        path = self.done("api", "ancient", "2025-06-01")

        generate(self.tree, today=TODAY)

        self.assertFalse(path.exists())


if __name__ == "__main__":
    unittest.main()


class TextTableTest(unittest.TestCase):
    HEADERS = ("P", "TITLE")

    def test_text_table_no_rows_prints_header_only(self):
        self.assertEqual(text_table(self.HEADERS, []), "P  TITLE")

    def test_text_table_pads_columns_to_widest_cell(self):
        text = text_table(self.HEADERS, [["10", "Long"], ["2", "Short"]])

        self.assertEqual(text.splitlines(), ["P   TITLE", "10  Long", "2   Short"])

    def test_text_table_cuts_last_column_to_width(self):
        text = text_table(self.HEADERS, [["1", "A title that is too long"]], width=12)

        self.assertEqual(text.splitlines()[1], "1  A title \u2026")

    def test_text_table_without_width_keeps_long_cells(self):
        text = text_table(self.HEADERS, [["1", "A title that is too long"]])

        self.assertEqual(text.splitlines()[1], "1  A title that is too long")
