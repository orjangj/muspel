import datetime
import unittest

from muspel.model import Issue, dump_frontmatter, parse_note

NOTE = """---
type: bug
projects: [api, web]   # comment is ignored
status: open
since: 2026-12-12
created: 2026-12-10
evidence: [static, observed]
plan: now
score:
  business_value: 5
  time_criticality: 3
  risk_reduction: 8
  job_size: 2
---

# Password reset link never expires

Body text.

## Outcome

Reset links expire after one hour since 2.4.0.

## Verification

Run it.
"""


def issue_with(**meta):
    return Issue(path=None, project="api", title="t", meta=meta, body="")


class ParseNoteTest(unittest.TestCase):
    def test_parse_note_full_frontmatter_returns_typed_values(self):
        meta, title, body = parse_note(NOTE)

        self.assertEqual(meta["projects"], ["api", "web"])
        self.assertEqual(meta["score"]["job_size"], 2)
        self.assertEqual(meta["since"], "2026-12-12")
        self.assertEqual(title, "Password reset link never expires")
        self.assertIn("Body text.", body)

    def test_parse_note_score_block_returns_a_mapping(self):
        meta, _, _ = parse_note("---\nplan: now\nscore:\n  business_value: 3\n  job_size: 2\n---\n# T\n")

        self.assertEqual(meta["score"], {"business_value": 3, "job_size": 2})

    def test_dump_frontmatter_mapping_writes_block_that_parses_back(self):
        meta = {"plan": "now", "score": {"business_value": 3, "job_size": 2}}

        text = dump_frontmatter(meta)

        self.assertEqual(text, "---\nplan: now\nscore:\n  business_value: 3\n  job_size: 2\n---\n")
        self.assertEqual(parse_note(text + "# T\n")[0], meta)

    def test_parse_note_without_frontmatter_returns_none(self):
        meta, title, _ = parse_note("# Just a note\n")

        self.assertIsNone(meta)
        self.assertEqual(title, "Just a note")

    def test_parse_note_unclosed_frontmatter_reports_error(self):
        meta, _, _ = parse_note("---\ntype: bug\n# Title\n")

        self.assertIn("__error__", meta)

    def test_parse_note_empty_list_returns_empty_list(self):
        meta, _, _ = parse_note("---\nprojects: []\n---\n# T\n")

        self.assertEqual(meta["projects"], [])

    def test_parse_note_block_list_of_mappings_returns_dicts(self):
        text = "---\nrepos:\n  - url: github.com/acme/api\n    tracker: self\n  - url: gitlab.com/acme/web\n---\n# T\n"

        meta, _, _ = parse_note(text)

        self.assertEqual(
            meta["repos"], [{"url": "github.com/acme/api", "tracker": "self"}, {"url": "gitlab.com/acme/web"}]
        )

    def test_parse_note_block_list_of_scalars_returns_list(self):
        meta, _, _ = parse_note("---\nprojects:\n  - api\n  - web\n---\n# T\n")

        self.assertEqual(meta["projects"], ["api", "web"])

    def test_parse_note_block_value_with_url_keeps_colon(self):
        text = (
            "---\nrepos:\n  - url: github.com/acme/api\n    tracker: https://acme.atlassian.net/browse/API\n---\n# T\n"
        )

        meta, _, _ = parse_note(text)

        self.assertEqual(meta["repos"][0]["tracker"], "https://acme.atlassian.net/browse/API")

    def test_parse_note_indented_line_under_key_with_value_reports_error(self):
        meta, _, _ = parse_note("---\ntype: bug\n  - stray\n---\n# T\n")

        self.assertIn("__error__", meta)

    def test_parse_note_mapping_line_before_first_item_reports_error(self):
        meta, _, _ = parse_note("---\nrepos:\n    tracker: self\n---\n# T\n")

        self.assertIn("__error__", meta)


class DumpFrontmatterTest(unittest.TestCase):
    def test_dump_frontmatter_round_trips_through_parse(self):
        meta = {"type": "task", "projects": ["a", "b"], "job_size": 3, "upstream": ""}

        parsed, _, _ = parse_note(dump_frontmatter(meta) + "\n# T\n")

        self.assertEqual(parsed, meta)

    def test_dump_frontmatter_list_of_mappings_round_trips_through_parse(self):
        meta = {"repos": [{"url": "github.com/acme/api", "tracker": "self"}, {"url": "gitlab.com/acme/web"}]}

        parsed, _, _ = parse_note(dump_frontmatter(meta) + "\n# T\n")

        self.assertEqual(parsed, meta)

    def test_dump_frontmatter_list_of_mappings_writes_block(self):
        text = dump_frontmatter({"repos": [{"url": "github.com/acme/api", "tracker": "self"}]})

        self.assertEqual(text, "---\nrepos:\n  - url: github.com/acme/api\n    tracker: self\n---\n")


class PriorityTest(unittest.TestCase):
    def test_priority_missing_input_returns_none(self):
        self.assertIsNone(issue_with(score={"business_value": 2, "job_size": 3}).priority)

    def test_sort_key_unscored_sorts_after_lowest_priority(self):
        lowest = issue_with(score={"business_value": 1, "time_criticality": 1, "risk_reduction": 1, "job_size": 20})
        unscored = issue_with()

        self.assertLess(lowest.sort_key(), unscored.sort_key())


class IssueFieldsTest(unittest.TestCase):
    def test_since_valid_date_returns_date(self):
        self.assertEqual(issue_with(since="2026-12-12").since, datetime.date(2026, 12, 12))

    def test_since_invalid_date_returns_none(self):
        self.assertIsNone(issue_with(since="soon").since)

    def test_outcome_returns_section_text(self):
        meta, title, body = parse_note(NOTE)

        issue = Issue(path=None, project="api", title=title, meta=meta, body=body)

        self.assertEqual(issue.outcome, "Reset links expire after one hour since 2.4.0.")

    def test_outcome_missing_section_returns_empty(self):
        self.assertEqual(issue_with().outcome, "")

    def test_evidence_ready_static_and_observed_bug_is_ready(self):
        self.assertTrue(issue_with(type="bug", evidence=["static", "observed"]).evidence_ready)

    def test_evidence_ready_static_only_bug_is_not_ready(self):
        self.assertFalse(issue_with(type="bug", evidence=["static"]).evidence_ready)

    def test_evidence_ready_filed_bug_is_not_ready(self):
        self.assertFalse(issue_with(type="bug", evidence=["reproduced"], upstream="https://x").evidence_ready)


if __name__ == "__main__":
    unittest.main()
