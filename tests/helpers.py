import contextlib
import datetime
import io
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from muspel.cli import main
from muspel.model import dump_frontmatter, parse_note
from muspel.tree import Tree, add_project, init_tree

DEFAULT_META = {
    "type": "task",
    "subtype": "maintenance",
    "status": "open",
    "since": "2026-12-01",
    "created": "2026-12-01",
    "plan": "now",
    "score": {"business_value": 2, "risk_reduction": 3, "job_size": 2},  # priority 3: time_criticality 1, no due date
}
EPIC_META = {
    "type": "epic",
    "status": "open",
    "since": "2026-12-01",
    "created": "2026-12-01",
    "score": {"business_value": 2, "risk_reduction": 3},  # a scored epic: an unscored one is a draft
}
TODAY = datetime.date(2026, 12, 17)
# A full score, so a new issue is ranked: one without a type or a full score is a draft. An epic takes no job size.
EPIC_SCORE = ("--score", "business_value=2", "--score", "risk_reduction=3")
TASK_SCORE = (*EPIC_SCORE, "--score", "job_size=2")
SCORE_INPUTS = ("business_value", "time_criticality", "risk_reduction", "job_size")
# What an open note says is true when it is done, so check does not warn; a test of that warning writes its own.
DONE_WHEN = "\n## Done when\n\nIt works.\n"
BUG_OUTCOME = "\n## Symptom\n\n- Observed: it fails.\n- Expected: it works.\n\n## Trigger\n\n1. Run it.\n"


def write_issue(root, next_id, project, slug, title=None, body="", outcome=True, **meta):
    """Write an issue note by hand, without muspel, and return its path; next_id(project) gives its id unless meta
    has one. Score inputs given as keywords go into the score block; None leaves a field or an input out. With
    type="epic", the note starts from an open epic instead: no subtype, plan or score.

    With outcome, a body that has no Done when (or, for a bug, no Symptom) gets one at its end.
    """
    merged = {"id": meta.pop("id") if "id" in meta else next_id(project)}
    if meta.get("type") == "epic":
        merged |= {**EPIC_META, **meta}
    else:
        score = dict(DEFAULT_META["score"])
        score.update({k: meta.pop(k) for k in SCORE_INPUTS if k in meta})
        merged |= {**DEFAULT_META, "score": {k: v for k, v in score.items() if v is not None} or "", **meta}
    merged = {k: v for k, v in merged.items() if v is not None}
    path = root / "projects" / project / "issues" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    if outcome:
        bug = merged.get("type") == "bug"
        if (bug and "## Symptom" not in body) or (not bug and "## Done when" not in body):
            body += BUG_OUTCOME if bug else DONE_WHEN
    path.write_text(dump_frontmatter(merged) + f"\n# {title or slug}\n\n{body}")
    return path


class TreeTestCase(unittest.TestCase):
    """A fresh tree in a temporary folder, with the user config in another one."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.config_home = self.tmp / "config"
        self.root = self.tmp / "notes"
        init_tree(self.root, config_home=self.config_home)
        self.tree = Tree(self.root)

    def next_test_id(self, project):
        """A fresh id for a note written by hand in project, so check finds no missing or duplicate id."""
        self._ids = getattr(self, "_ids", {})
        self._ids[project] = self._ids.get(project, 0) + 1
        return self._ids[project]

    def add(self, name, description="A project"):
        add_project(self.tree, name, description)

    def write_issue(self, project, slug, title=None, body="", outcome=True, **meta):
        """See the module function write_issue."""
        return write_issue(self.root, self.next_test_id, project, slug, title, body, outcome, **meta)


class CliTestCase(unittest.TestCase):
    """unittest style: muspel run in-process against a realm in a temporary folder. New tests use the `realm`
    fixture of tests/conftest.py."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name).resolve()
        self.root = self.tmp / "notes"
        self.env = {"XDG_CONFIG_HOME": str(self.tmp / "config")}
        # `realm init` runs git; keep the user's own git config (identity, signing) out of the tests.
        patcher = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_NOSYSTEM": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)

    def run_cli(self, *args, cwd=None):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args), env=self.env, cwd=cwd or self.tmp, today=TODAY)
        return code, out.getvalue(), err.getvalue()

    def hook(self, event, payload):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(
                ["hook", event], env=self.env, cwd=self.tmp, today=TODAY, stdin=io.StringIO(json.dumps(payload))
            )
        return code, err.getvalue()

    def setup_tree(self):
        # No git repo: tests that need no snapshots do not pay for `git init` and a commit.
        self.assertEqual(self.run_cli("realm", "init", "--no-snapshots", str(self.root))[0], 0)
        self.assertEqual(self.run_cli("project", "add", "api", "Backend API")[0], 0)


class EpicTestCase(CliTestCase):
    """unittest style: a realm with project api, and helpers that write epics and issues through muspel."""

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
