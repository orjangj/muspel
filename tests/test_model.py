import datetime
import unittest

from milepost.model import Issue, dump_frontmatter, parse_note

NOTE = """---
type: bug
projects: [api, web]   # comment is ignored
status: open
since: 2026-12-12
created: 2026-12-10
evidence: [static, observed]
complexity: 2
risk: 5
impact: 4
plan: now
score: confident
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
        self.assertEqual(meta["complexity"], 2)
        self.assertEqual(meta["since"], "2026-12-12")
        self.assertEqual(title, "Password reset link never expires")
        self.assertIn("Body text.", body)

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
        meta = {"type": "task", "projects": ["a", "b"], "complexity": 3, "upstream": ""}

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
    def test_priority_examples_from_rules_table(self):
        cases = [((1, 5, 5), 10), ((1, 1, 3), 4), ((2, 2, 4), 3), ((4, 3, 3), 2), ((5, 1, 1), 0)]
        for (c, r, i), expected in cases:
            with self.subTest(c=c, r=r, i=i):
                self.assertEqual(issue_with(complexity=c, risk=r, impact=i).priority, expected)

    def test_priority_half_rounds_up(self):
        self.assertEqual(issue_with(complexity=2, risk=3, impact=4).priority, 4)  # 3.5

    def test_priority_missing_score_returns_none(self):
        self.assertIsNone(issue_with(complexity=2, risk=3).priority)

    def test_sort_key_equal_priority_orders_higher_risk_first(self):
        low_risk = issue_with(complexity=1, risk=1, impact=2)
        high_risk = issue_with(complexity=1, risk=2, impact=1)

        self.assertLess(high_risk.sort_key(), low_risk.sort_key())

    def test_sort_key_unscored_sorts_after_priority_zero(self):
        zero = issue_with(complexity=5, risk=1, impact=1)
        unscored = issue_with()

        self.assertLess(zero.sort_key(), unscored.sort_key())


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
