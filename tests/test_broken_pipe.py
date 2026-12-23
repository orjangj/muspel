"""A reader that closes the pipe early, such as `head`, gets no traceback from muspel."""

import os
import subprocess
import sys
import unittest
from pathlib import Path

from tests.test_cli import CliTestCase

SRC = str(Path(__file__).resolve().parent.parent / "src")


class BrokenPipeTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        for n in range(3):
            self.assertEqual(self.run_cli("issue", "new", "-p", "api", f"Task {n}", "--type", "task")[0], 0)

    def run_closed(self, *args):
        """Run muspel with a stdout pipe that is closed before muspel writes to it; return (status, stderr)."""
        env = {**os.environ, **self.env, "PYTHONPATH": SRC}
        proc = subprocess.Popen(
            [sys.executable, "-m", "muspel", "--realm", str(self.root), *args],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
        proc.stdout.close()
        err = proc.stderr.read().decode()
        proc.stderr.close()
        return proc.wait(), err

    def test_closed_stdout_prints_no_traceback(self):
        status, err = self.run_closed("list", "--json")

        self.assertEqual(err, "")
        self.assertEqual(status, 1)

    def test_closed_stdout_on_a_text_table_prints_no_traceback(self):
        status, err = self.run_closed("issue", "list")

        self.assertEqual(err, "")
        self.assertEqual(status, 1)


if __name__ == "__main__":
    unittest.main()
