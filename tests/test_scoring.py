import datetime
import json
import subprocess
import sys
import unittest
from pathlib import Path

from muspel.check import validate_issue
from muspel.errors import MuspelError
from muspel.model import Issue
from muspel.ops import edit_issue, new_issue
from muspel.scoring import MANUAL, WSJF, model_named
from muspel.tree import CONFIG_FILE, Tree
from tests.helpers import TreeTestCase

TODAY = datetime.date(2026, 12, 18)
UNSCORED = {"score": ""}


def wsjf_issue(created="2026-12-01", **inputs):
    meta = {"status": "open", "created": created, "score": inputs}
    return Issue(path=None, project="api", title="t", meta=meta, body="", model=WSJF)


class WsjfPriorityTest(unittest.TestCase):
    def test_priority_without_inputs_is_none(self):
        self.assertIsNone(wsjf_issue().priority)

    def test_priority_with_some_inputs_is_none(self):
        self.assertIsNone(wsjf_issue(business_value=5, job_size=2).priority)

    def test_priority_is_cost_of_delay_over_job_size(self):
        issue = wsjf_issue(business_value=5, time_criticality=3, risk_reduction=8, job_size=2)
        self.assertEqual(issue.priority, 8.0)

    def test_priority_is_rounded_to_one_decimal(self):
        issue = wsjf_issue(business_value=5, time_criticality=3, risk_reduction=2, job_size=3)
        self.assertEqual(issue.priority, 3.3)

    def test_priority_rounds_half_up(self):
        issue = wsjf_issue(business_value=1, time_criticality=1, risk_reduction=1, job_size=20)
        self.assertEqual(issue.priority, 0.2)  # 0.15

    def test_priority_highest_is_sixty(self):
        issue = wsjf_issue(business_value=20, time_criticality=20, risk_reduction=20, job_size=1)
        self.assertEqual(issue.priority, 60.0)

    def test_equal_priority_ranks_higher_time_criticality_first(self):
        urgent = wsjf_issue(business_value=1, time_criticality=5, risk_reduction=2, job_size=2)
        valuable = wsjf_issue(business_value=5, time_criticality=1, risk_reduction=2, job_size=2)
        self.assertLess(urgent.sort_key(), valuable.sort_key())

    def test_equal_priority_and_time_criticality_ranks_older_note_first(self):
        inputs = {"business_value": 3, "time_criticality": 3, "risk_reduction": 3, "job_size": 3}
        older = wsjf_issue(created="2026-11-01", **inputs)
        newer = wsjf_issue(created="2026-12-01", **inputs)
        self.assertLess(older.sort_key(), newer.sort_key())


class ManualPriorityTest(unittest.TestCase):
    def test_manual_priority_is_the_stored_number(self):
        issue = Issue(path=None, project="api", title="t", meta={"score": {"priority": 7}}, body="", model=MANUAL)
        self.assertEqual(issue.priority, 7)


class ModelNamedTest(unittest.TestCase):
    def test_model_named_unknown_raises_with_the_known_names(self):
        with self.assertRaisesRegex(MuspelError, "manual, wsjf"):
            model_named("rice")


class ScoringConfigTest(TreeTestCase):
    def test_tree_without_scoring_section_uses_wsjf(self):
        self.assertIs(self.tree.config.model, WSJF)

    def test_tree_set_to_manual_uses_manual(self):
        config = self.root / CONFIG_FILE
        config.write_text(config.read_text().replace('model = "wsjf"', 'model = "manual"'))
        self.assertIs(Tree(self.root).config.model, MANUAL)

    def test_tree_set_to_unknown_model_is_an_error(self):
        config = self.root / CONFIG_FILE
        config.write_text(config.read_text().replace('model = "wsjf"', 'model = "rice"'))
        with self.assertRaisesRegex(MuspelError, "scoring.model"):
            Tree(self.root).config  # noqa: B018

    def test_issues_carry_the_tree_model(self):
        self.add("api")
        self.write_issue("api", "a")
        self.assertIs(self.tree.issues()[0].model, WSJF)


class ScoringCheckTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def check(self, **meta):
        self.write_issue("api", "a", **meta)
        issue = Tree(self.root).issues()[0]
        return validate_issue(issue, Tree(self.root), TODAY)

    def test_check_input_off_the_scale_is_an_error(self):
        errors, _ = self.check(score={"business_value": 1, "time_criticality": 1, "risk_reduction": 1, "job_size": 4})
        self.assertIn("job_size '4' must be one of 1, 2, 3, 5, 8, 13, 20", errors)

    def test_check_some_inputs_set_is_an_error(self):
        errors, _ = self.check(score={"business_value": 5})
        self.assertIn("business_value, time_criticality, risk_reduction and job_size are set together", errors)

    def test_check_open_issue_without_inputs_warns_not_scored(self):
        _, warnings = self.check(**UNSCORED)
        self.assertIn("not scored", warnings)

    def test_check_score_of_another_model_warns(self):
        errors, warnings = self.check(score={"priority": 7})
        self.assertIn("score has the inputs of the manual model; this realm scores with wsjf", warnings)
        self.assertEqual(errors, [])

    def test_check_unknown_input_is_an_error(self):
        errors, _ = self.check(score={"reach": 7})
        self.assertIn(
            "score has an unknown input 'reach'; wsjf takes business_value, time_criticality, risk_reduction "
            "and job_size",
            errors,
        )

    def test_check_old_confident_score_is_an_error(self):
        errors, _ = self.check(score="confident")
        self.assertIn("`score: confident` is from the old scoring; this realm scores with wsjf", errors)

    def test_check_old_score_fields_are_an_error_that_names_the_model(self):
        errors, _ = self.check(complexity=2)
        self.assertIn("`complexity` is from the old scoring; this realm scores with wsjf", errors)


class ScoreEditTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.path = self.write_issue("api", "a", **UNSCORED)

    def edit(self, scores, **kwargs):
        issue = Tree(self.root).issues()[0]
        edit_issue(Tree(self.root), issue, TODAY, scores=scores, **kwargs)
        return Tree(self.root).issues()[0]

    def test_edit_scores_sets_every_input(self):
        issue = self.edit({"business_value": 5, "time_criticality": 3, "risk_reduction": 8, "job_size": 2})
        self.assertEqual(issue.priority, 8.0)

    def test_edit_score_of_another_model_is_refused(self):
        with self.assertRaisesRegex(MuspelError, "wsjf has no input 'priority'; its inputs are business_value"):
            self.edit({"priority": 7})

    def test_edit_score_off_the_scale_is_refused_and_writes_nothing(self):
        before = self.path.read_text()
        with self.assertRaisesRegex(MuspelError, "job_size '4' must be one of"):
            self.edit({"business_value": 5, "time_criticality": 3, "risk_reduction": 8, "job_size": 4})
        self.assertEqual(self.path.read_text(), before)

    def test_edit_writes_the_inputs_as_a_score_block(self):
        self.edit({"business_value": 5, "time_criticality": 3, "risk_reduction": 8, "job_size": 2})
        self.assertIn(
            "score:\n  business_value: 5\n  time_criticality: 3\n  risk_reduction: 8\n  job_size: 2\n---",
            self.path.read_text(),
        )

    def test_edit_one_input_keeps_the_others(self):
        self.edit({"business_value": 5, "time_criticality": 3, "risk_reduction": 8, "job_size": 2})
        issue = self.edit({"job_size": 1})
        self.assertEqual(issue.priority, 16.0)

    def test_edit_empty_score_clears_the_input(self):
        self.edit({"business_value": 5, "time_criticality": 3, "risk_reduction": 8, "job_size": 2})
        issue = self.edit({"business_value": "", "time_criticality": "", "risk_reduction": "", "job_size": ""})
        self.assertEqual((issue.priority, issue.meta["score"]), (None, ""))


INPUTS = {"business_value": 5, "time_criticality": 3, "risk_reduction": 8, "job_size": 2}


class ScoreNewTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def new(self, scores):
        return new_issue(Tree(self.root), "api", "task", "Clean up", TODAY, scores=scores)

    def test_new_with_scores_writes_the_score_block(self):
        self.new(INPUTS)
        self.assertEqual(Tree(self.root).issues()[0].priority, 8.0)

    def test_new_without_scores_writes_an_empty_score(self):
        self.new(None)
        self.assertEqual(Tree(self.root).issues()[0].meta["score"], "")

    def test_new_score_of_another_model_is_refused_and_writes_no_note(self):
        with self.assertRaisesRegex(MuspelError, "wsjf has no input 'priority'"):
            self.new({"priority": 7})
        self.assertEqual(Tree(self.root).issues(), [])

    def test_new_score_off_the_scale_is_refused_and_writes_no_note(self):
        with self.assertRaisesRegex(MuspelError, "job_size '4' must be one of"):
            self.new({**INPUTS, "job_size": 4})
        self.assertEqual(Tree(self.root).issues(), [])

    def test_new_with_some_inputs_is_refused_and_writes_no_note(self):
        with self.assertRaisesRegex(MuspelError, "set together"):
            self.new({"job_size": 2})
        self.assertEqual(Tree(self.root).issues(), [])


class ScoreCliTest(TreeTestCase):
    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, "-m", "muspel", "--realm", str(self.root), *args],
            capture_output=True,
            text=True,
            env={"PYTHONPATH": "src", "XDG_CONFIG_HOME": str(self.config_home)},
        )

    def setUp(self):
        super().setUp()
        self.add("api")
        self.path = self.write_issue("api", "a", **UNSCORED)

    def test_cli_score_options_set_the_score_block(self):
        result = self.run_cli(
            "issue", "edit", str(self.path),
            "--score", "business_value=5", "--score", "time_criticality=3",
            "--score", "risk_reduction=8", "--score", "job_size=2",
        )  # fmt: skip
        self.assertEqual(result.returncode, 0, result.stderr)
        item = json.loads(self.run_cli("issue", "list", "--json").stdout)["issues"][0]
        self.assertEqual(
            (item["priority"], item["score"]),
            (8.0, {"business_value": 5, "time_criticality": 3, "risk_reduction": 8, "job_size": 2}),
        )

    def test_cli_new_with_score_options_sets_the_score_block(self):
        result = self.run_cli(
            "issue", "new", "task", "Clean up", "-p", "api",
            "--score", "business_value=1", "--score", "time_criticality=1",
            "--score", "risk_reduction=2", "--score", "job_size=1",
        )  # fmt: skip
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("score:\n  business_value: 1", Path(result.stdout.strip()).read_text())

    def test_cli_score_without_equals_sign_is_an_error(self):
        result = self.run_cli("issue", "edit", str(self.path), "--score", "job_size")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("NAME=VALUE", result.stderr)

    def test_cli_score_with_a_non_number_is_an_error(self):
        result = self.run_cli("issue", "edit", str(self.path), "--score", "job_size=big")
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("a whole number", result.stderr)
