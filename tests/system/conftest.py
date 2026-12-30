"""System tests: muspel run in-process on a real realm with real git, in a temporary folder.

A realm with snapshots takes many git calls to build, so each module builds the realms it needs once and gives each
test that writes a copy of its own. Tests that only read share the realm they were built on.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from muspel.cli import main
from tests.test_cli import TODAY
from tests.test_epics import TASK_SCORE


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture(scope="session", autouse=True)
def git_without_user_config():
    """Keep the user's git config (identity, signing) and a git identity from the environment out of the tests."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
        patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
            patch.delenv(name, raising=False)
        yield


class Realm:
    """A folder for one test: the realm at `root`, a user config, and muspel and git run against them."""

    def __init__(self, tmp):
        self.tmp = Path(tmp).resolve()
        self.root = self.tmp / "notes"
        self.env = {"XDG_CONFIG_HOME": str(self.tmp / "config"), "MUSPEL_REALM": str(self.root)}

    def run(self, *args, session=None):
        """(exit code, stdout, stderr) of `muspel args`, as session if given."""
        env = {**self.env, **({"CLAUDE_CODE_SESSION_ID": session} if session else {})}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args), env=env, cwd=self.tmp, today=TODAY)
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args, session=None):
        code, out, err = self.run(*args, session=session)
        assert code == 0, err
        assert "warning" not in err, err
        return out.strip()

    def json(self, *args):
        return json.loads(self.ok(*args, "--json"))

    def refused(self, *args):
        code, _, err = self.run(*args)
        assert code == 2, err
        return err

    def hook(self, event, payload):
        err = io.StringIO()
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            code = main(
                ["hook", event], env=self.env, cwd=self.tmp, today=TODAY, stdin=io.StringIO(json.dumps(payload))
            )
        return code, err.getvalue()

    def issue(self, title, project="api"):
        return self.ok("issue", "new", title, "--type", "task", "-p", project, *TASK_SCORE)

    def note(self, ref):
        """The path of the note with reference ref, such as `api:1`."""
        project, number = ref.split(":")
        (path,) = (self.root / "projects" / project / "issues").glob(f"{number}-*.md")
        return path

    def append(self, ref, text):
        path = self.note(ref)
        path.write_text(path.read_text() + text)
        return path

    def git(self, *args):
        return git(self.root, *args)

    def head(self):
        return self.git("rev-parse", "HEAD")

    def subjects(self):
        return self.git("log", "--format=%s").splitlines()

    def last(self, fmt="%s"):
        return self.git("log", "-1", f"--format={fmt}")

    def status(self):
        return self.git("status", "--porcelain", "--untracked-files=all")

    def copy(self, tmp):
        """A copy of this realm and its user config in tmp, for a test that writes."""
        shutil.copytree(self.tmp, tmp, dirs_exist_ok=True)
        return Realm(tmp)


def snapshot_realm(tmp, *issues):
    """A realm with snapshots, project api with a task per title in issues, and project web."""
    realm = Realm(tmp)
    assert realm.run("realm", "init", str(realm.root))[0] == 0
    realm.ok("project", "add", "api", "Backend API")
    realm.ok("project", "add", "web", "Web app")
    for title in issues:
        realm.issue(title)
    return realm


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """The module's realm: snapshots, project api with tasks api:1 First and api:2 Second, and project web."""
    return snapshot_realm(tmp_path_factory.mktemp("template"), "First", "Second")


@pytest.fixture
def realm(template, tmp_path):
    """A copy of the module's realm for one test."""
    return template.copy(tmp_path)


def pytest_collection_modifyitems(items):
    """Run each system test module on one worker, so that its realms are built once (with `--dist loadgroup`)."""
    for item in items:
        if "tests/system/" in item.nodeid:
            item.add_marker(pytest.mark.xdist_group(item.module.__name__))
