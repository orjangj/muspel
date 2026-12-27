"""Session start in a provider names the boundaries it provides and their direct consumers."""

import contextlib
import io
import json
import subprocess
import unittest

from muspel.cli import main
from tests.test_cli import TODAY
from tests.test_graph import GraphTestCase

API_LIB = "github.com/acme/lib"
HEADING = "Boundaries: a change here reaches"
RULE = "Before you choose a fix direction for a change here, follow Change impact analysis in the muspel skill."


class SessionBoundariesTest(GraphTestCase):
    def checkout(self, name, remote):
        folder = self.tmp / name
        subprocess.run(["git", "init", "-q", str(folder)], check=True)
        subprocess.run(["git", "-C", str(folder), "remote", "add", "origin", remote], check=True)
        return folder

    def session_start(self, cwd):
        out, err = io.StringIO(), io.StringIO()
        payload = io.StringIO(json.dumps({"cwd": str(cwd), "source": "startup"}))
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            main(["hook", "session-start"], env=self.env, cwd=self.tmp, today=TODAY, stdin=payload)
        return out.getvalue().splitlines()

    def boundary_lines(self, cwd):
        lines = self.session_start(cwd)
        if HEADING not in lines:
            return []
        return lines[lines.index(HEADING) : lines.index(RULE) + 1]

    def test_session_in_a_used_repo_names_its_code_boundary_and_users(self):
        lines = self.boundary_lines(self.checkout("api", "git@github.com:acme/api.git"))

        self.assertEqual(lines, ["Boundaries: a change here reaches", "- api (code): shop, web", RULE])

    def test_session_in_a_provider_project_names_its_declared_boundary(self):
        lines = self.boundary_lines(self.checkout("web", "https://github.com/acme/web.git"))

        self.assertEqual(lines, ["Boundaries: a change here reaches", "- ui (ui): end-users", RULE])

    def test_session_in_a_repo_on_no_boundary_says_nothing_about_boundaries(self):
        lines = self.session_start(self.checkout("shop", "git@github.com:acme/shop.git"))

        self.assertNotIn("Boundaries: a change here reaches", lines)
        self.assertNotIn(RULE, lines)

    def test_session_in_a_repo_only_uses_names_lists_its_users(self):
        self.project("web", "github.com/acme/web", uses=[API_LIB, "github.com/acme/api"])

        lines = self.boundary_lines(self.checkout("lib", "git@github.com:acme/lib.git"))

        self.assertEqual(lines, ["Boundaries: a change here reaches", "- lib (code): web", RULE])


if __name__ == "__main__":
    unittest.main()
