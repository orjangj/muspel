"""A reader that closes the pipe early, such as `head`, gets no traceback from muspel."""

import os
import subprocess
import sys
from pathlib import Path

import pytest

SRC = str(Path(__file__).resolve().parent.parent / "src")
CLOSED_PIPE = 1


def run_closed(realm, *args):
    """Run muspel with a stdout pipe that is closed before muspel writes to it; return (status, stderr)."""
    env = {**os.environ, **realm.env, "PYTHONPATH": SRC}
    proc = subprocess.Popen(
        [sys.executable, "-m", "muspel", "--realm", str(realm.root), *args],
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
    )
    proc.stdout.close()
    err = proc.stderr.read().decode()
    proc.stderr.close()
    return proc.wait(), err


@pytest.mark.parametrize("args", [("list", "--json"), ("issue", "list")], ids=["json", "text table"])
def test_closed_stdout_exits_one_without_traceback(realm, args):
    for n in range(3):
        realm.issue(f"Task {n}")

    status, err = run_closed(realm, *args)

    assert (status, err) == (CLOSED_PIPE, "")
