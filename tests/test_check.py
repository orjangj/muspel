import datetime
import unittest

from muspel.check import check_tree
from tests.helpers import TreeTestCase

TODAY = datetime.date(2026, 12, 17)


class CheckTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")

    def messages(self, level=None):
        return [f.message for f in check_tree(self.tree, today=TODAY) if level is None or f.level == level]

    def assertError(self, fragment):
        errors = self.messages("error")
        self.assertTrue(any(fragment in m for m in errors), f"no error with {fragment!r} in {errors}")

    def assertWarning(self, fragment):
        warnings = self.messages("warning")
        self.assertTrue(any(fragment in m for m in warnings), f"no warning with {fragment!r} in {warnings}")

    def test_check_valid_issue_reports_nothing(self):
        self.write_issue("api", "ok")

        self.assertEqual(self.messages(), [])

    def test_check_link_to_missing_note_is_warning(self):
        self.write_issue("api", "x", body="See [gone](gone.md).\n")

        self.assertWarning("links to gone.md, which does not exist")

    def test_check_link_to_existing_note_with_anchor_reports_nothing(self):
        self.write_issue("api", "other")
        self.write_issue("api", "x", body="See [other](other.md#symptom) and [web](../../web/PROJECT.md).\n")

        self.assertEqual(self.messages(), [])

    def test_check_links_in_code_are_not_checked(self):
        self.write_issue("api", "x", body="Write `[x](gone.md)`.\n\n```md\n[y](gone-too.md)\n```\n")

        self.assertEqual(self.messages(), [])

    def test_check_urls_and_links_outside_the_tree_are_not_checked(self):
        body = "See [a](https://example.com/gone.md) and [b](../../../../elsewhere/gone.md).\n"
        self.write_issue("api", "x", body=body)

        self.assertEqual(self.messages(), [])

    def test_check_link_to_missing_evidence_file_is_warning(self):
        self.write_issue("api", "x", id=4, body="Log: [run](../evidence/4-retry/run.log).\n")

        self.assertWarning("links to ../evidence/4-retry/run.log, which does not exist")

    def test_check_link_to_existing_reference_reports_nothing(self):
        datasheet = self.root / "projects" / "shared" / "references" / "sensor-rev2.pdf"
        datasheet.parent.mkdir(parents=True)
        datasheet.write_bytes(b"%PDF")
        self.write_issue("api", "x", body="See [datasheet](../../shared/references/sensor-rev2.pdf), p. 4.\n")

        self.assertEqual(self.messages(), [])

    def test_check_evidence_folder_named_after_no_note_is_warning(self):
        self.write_issue("api", "x", id=4)
        (self.root / "projects" / "api" / "evidence" / "4-retry").mkdir(parents=True)
        (self.root / "projects" / "api" / "evidence" / "9-gone").mkdir(parents=True)

        warnings = self.messages("warning")

        self.assertEqual(len(warnings), 1, warnings)
        self.assertIn("names note 9, which api does not have", warnings[0])

    def test_check_evidence_folder_without_an_id_reports_nothing(self):
        self.write_issue("api", "x", id=4)
        (self.root / "projects" / "api" / "evidence" / "sensor-drift").mkdir(parents=True)

        self.assertEqual(self.messages(), [])

    def test_check_epic_links_to_missing_notes_are_warnings(self):
        self.write_issue("api", "e", title="E", body="[a](a.md)\n", type="epic")

        self.assertWarning("links to a.md, which does not exist")

    def test_check_title_with_control_character_is_error(self):
        self.write_issue("api", "x", title="Red \x1b[31mtitle")
        self.assertError("title must be one line without control characters")

    def test_check_unknown_key_is_warning(self):
        self.write_issue("api", "x", colour="red")

        self.assertWarning("unknown key 'colour'")

    def test_check_bad_type_is_error(self):
        self.write_issue("api", "x", type="story")

        self.assertError("type 'story'")

    def test_check_subtype_not_allowed_for_type_is_error(self):
        self.write_issue("api", "x", type="feature", subtype="maintenance")

        self.assertError("subtype 'maintenance'")

    def test_check_feature_and_task_without_subtype_pass(self):
        self.write_issue("api", "task", subtype="")
        self.write_issue("api", "feature", type="feature", subtype=None)

        self.assertEqual(self.messages(), [])

    def test_check_bug_with_subtype_is_error(self):
        self.write_issue("api", "x", type="bug", subtype="new", evidence=["static"])

        self.assertError("subtype 'new'")

    def test_check_bad_dates_are_errors(self):
        self.write_issue("api", "x", since="soon", created="")

        self.assertError("since 'soon'")
        self.assertError("created ''")

    def test_check_bug_without_evidence_is_error(self):
        self.write_issue("api", "x", type="bug", subtype=None)

        self.assertError("a bug needs evidence")

    def test_check_task_with_evidence_is_error(self):
        self.write_issue("api", "x", evidence=["static"])

        self.assertError("evidence is for bugs only")

    def test_check_unknown_evidence_is_error(self):
        self.write_issue("api", "x", type="bug", subtype=None, evidence=["hunch"])

        self.assertError("evidence")

    def test_check_score_out_of_range_is_error(self):
        for value in [0, 6, "high"]:
            with self.subTest(value=value):
                path = self.write_issue("api", "x", risk_reduction=value)
                self.assertError("risk")
                path.unlink()

    def test_check_open_unscored_in_the_backlog_is_a_draft_without_findings(self):
        self.write_issue("api", "x", plan="backlog", job_size=None, risk_reduction=None, business_value=None)

        self.assertEqual(self.messages("error"), [])
        self.assertEqual(self.messages("warning"), [])

    def test_check_open_unscored_planned_now_is_an_error(self):
        self.write_issue("api", "x", job_size=None, risk_reduction=None, business_value=None)

        self.assertError("a draft stays in the backlog")

    def test_check_open_without_plan_is_error(self):
        self.write_issue("api", "x", plan=None)

        self.assertError("plan")

    def test_check_project_issue_listing_other_project_is_error(self):
        self.write_issue("api", "x", projects=["web"])

        self.assertError("lists only its own project")

    def test_check_project_issue_listing_own_project_passes(self):
        self.write_issue("api", "x", projects=["api"])

        self.assertEqual(self.messages(), [])

    def test_check_shared_issue_with_one_project_is_error(self):
        self.write_issue("shared", "x", projects=["api"])

        self.assertError("belongs in projects/api")

    def test_check_shared_issue_with_none_or_two_projects_passes(self):
        self.write_issue("shared", "none", projects=[])
        self.write_issue("shared", "two", projects=["api", "web"])

        self.assertEqual(self.messages(), [])

    def test_check_shared_issue_naming_unknown_project_is_error(self):
        self.write_issue("shared", "x", projects=["api", "ghost"])

        self.assertError("unknown project 'ghost'")

    def test_check_missing_parent_is_error(self):
        self.write_issue("api", "x", parent="epic.md")

        self.assertError("parent 'epic.md'")

    def test_check_parent_issue_is_warning_naming_type_epic(self):
        self.write_issue("api", "epic")
        self.write_issue("api", "x", parent="epic.md")

        self.assertWarning("muspel issue edit projects/api/issues/epic.md --type epic")

    def test_check_parent_epic_passes(self):
        self.write_issue("api", "login", title="Login", type="epic", id=1)
        self.write_issue("api", "x", parent="api:1", id=2)

        self.assertEqual(self.messages(), [])

    def test_check_done_without_outcome_is_warning(self):
        self.write_issue("api", "x", status="done")

        self.assertWarning("no ## Outcome")

    def test_check_done_with_outcome_passes(self):
        self.write_issue("api", "x", status="done", body="## Outcome\n\nShipped.\n")

        self.assertEqual(self.messages(), [])

    def test_check_closed_past_retention_is_warning(self):
        self.write_issue("api", "x", status="wontfix", since="2025-12-01")

        self.assertWarning("expired")

    def test_check_closed_on_retention_boundary_is_not_expired(self):
        self.write_issue("api", "x", status="wontfix", since="2025-12-17")  # exactly 365 days

        self.assertEqual(self.messages(), [])

    def test_check_project_folder_without_project_file_is_warning(self):
        folder = self.root / "projects" / "old"
        (folder / "issues").mkdir(parents=True)
        (folder / "ROADMAP.md").write_text("---\ndescription: Old\n---\n")

        self.assertWarning("no PROJECT.md; not a project")

    def test_check_github_link_to_unowned_repo_is_warning(self):
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        project_file.write_text(project_file.read_text().replace("repos: []", "repos: [github.com/acme/api]"))
        self.write_issue("api", "x", upstream="https://github.com/acme/web/issues/3")

        self.assertWarning("github.com/acme/web")

    def test_check_github_link_to_owned_repo_passes(self):
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        project_file.write_text(project_file.read_text().replace("repos: []", "repos: [github.com/acme/api]"))
        self.write_issue("api", "x", upstream="https://github.com/acme/api/issues/3")

        self.assertEqual(self.messages(), [])

    def use_repos(self, repos="[github.com/acme/api]", uses="[github.com/acme/lib]"):
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        project_file.write_text(project_file.read_text().replace("repos: []", f"repos: {repos}\nuses: {uses}"))

    def test_check_upstream_link_to_used_repo_passes(self):
        self.use_repos()
        self.write_issue("api", "x", upstream="https://github.com/acme/lib/pull/7")

        self.assertEqual(self.messages(), [])

    def test_check_upstream_link_to_repo_neither_owned_nor_used_is_warning(self):
        self.use_repos()
        self.write_issue("api", "x", upstream="https://github.com/acme/web/issues/3")

        self.assertWarning("upstream link to github.com/acme/web, not a repo this project has or uses")

    def test_check_uses_not_a_list_is_error_on_project_file(self):
        self.use_repos(uses="github.com/acme/lib")

        self.assertError("uses 'github.com/acme/lib' must be a list")

    def test_check_uses_entry_without_host_is_error_on_project_file(self):
        self.use_repos(uses="[acme/lib]")

        self.assertError("uses entry 'acme/lib' must be host/path")

    def test_check_repo_without_host_is_warning_on_project_file(self):
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        project_file.write_text(project_file.read_text().replace("repos: []", "repos: [acme/api]"))

        findings = check_tree(self.tree, today=TODAY)

        self.assertEqual([(f.path, f.level) for f in findings if "acme/api" in f.message], [(project_file, "warning")])

    def set_repos(self, block):
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        project_file.write_text(project_file.read_text().replace("repos: []", block))
        return project_file

    def project_errors(self, project_file, level="error"):
        return [f.message for f in check_tree(self.tree, today=TODAY) if f.path == project_file and f.level == level]

    def test_check_repos_not_a_list_is_error_on_project_file(self):
        project_file = self.set_repos("repos: github.com/acme/api")

        self.assertEqual(len(self.project_errors(project_file)), 1)

    def test_check_repos_items_with_url_pass(self):
        self.set_repos("repos:\n  - url: github.com/acme/api\n  - url: gitlab.com/acme/tools")

        self.assertEqual(self.messages(), [])

    def test_check_repos_item_without_url_is_error(self):
        project_file = self.set_repos("repos:\n  - name: api")

        self.assertEqual(len(self.project_errors(project_file)), 1)

    def test_check_repos_item_unknown_key_is_warning_naming_the_near_key(self):
        project_file = self.set_repos("repos:\n  - urll: github.com/acme/api\n    url: github.com/acme/api")

        warnings = self.project_errors(project_file, level="warning")
        self.assertIn("repos item: unknown key 'urll'; did you mean url?", warnings)

    def test_check_unknown_project_key_is_warning_naming_the_near_key(self):
        project_file = self.set_repos("repos: []\nrepo: github.com/acme/api")

        warnings = self.project_errors(project_file, level="warning")
        self.assertIn("unknown key 'repo'; did you mean repos?", warnings)

    def test_check_project_frontmatter_bad_line_is_error(self):
        project_file = self.set_repos("repos:\n    tracker: self")

        self.assertEqual(len(self.project_errors(project_file)), 1)

    def test_check_note_without_frontmatter_is_warning(self):
        (self.root / "projects" / "api" / "issues" / "old.md").write_text("# Old\n")

        self.assertWarning("no frontmatter")


if __name__ == "__main__":
    unittest.main()
