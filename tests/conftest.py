"""The realm the pytest-style tests share: a temporary folder with a realm, a user config, and muspel run in-process.

`bare` is the folder with no realm yet, `realm` one without snapshots and with project `api`. tests/system builds
realms with snapshots on top of the same `Realm`.
"""

import contextlib
import io
import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from muspel.check import check_tree
from muspel.cli import main
from muspel.model import parse_note
from muspel.repo import REPO_VARS
from muspel.tree import Tree
from tests.helpers import EPIC_SCORE, TASK_SCORE, TODAY, write_issue

API_REPO = "github.com/acme/api"
END_USERS = "projects/shared/participants/end-users.md"
UI = "projects/shared/boundaries/ui.md"


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=True).stdout.strip()


@pytest.fixture(scope="session", autouse=True)
def git_without_user_config():
    """Keep the user's git config out of the tests: their config files (identity, signing), an identity or `git -c`
    config in the environment, and the variables that point git at another repo. Under a git hook, or `git rebase -x`
    in a worktree, git sets GIT_DIR, and the tests' own git calls would change the repo the suite runs in."""
    with pytest.MonkeyPatch.context() as patch:
        patch.setenv("GIT_CONFIG_GLOBAL", os.devnull)
        patch.setenv("GIT_CONFIG_NOSYSTEM", "1")
        identity = ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL")
        config = ("GIT_CONFIG_PARAMETERS", "GIT_CONFIG_COUNT")  # what `git -c` passes to the commands it runs
        for name in (*identity, *config, *REPO_VARS):
            patch.delenv(name, raising=False)
        yield


def section(text, title):
    """The `## title` section of a markdown text, up to the next section."""
    start = text.index(f"## {title}\n")
    end = text.find("\n## ", start + 1)
    return text[start : end if end != -1 else len(text)]


class Realm:
    """A folder for one test: the realm at `root` and the user config, with muspel and git run against them.

    muspel finds the realm through the user config, as it does for a user; a pinned realm, such as a copy, through
    MUSPEL_REALM."""

    def __init__(self, tmp, pinned=False):
        self.tmp = Path(tmp).resolve()
        self.root = self.tmp / "notes"
        self.env = {"XDG_CONFIG_HOME": str(self.tmp / "config")}
        if pinned:
            self.env["MUSPEL_REALM"] = str(self.root)

    # Running muspel.

    def run(self, *args, cwd=None, session=None):
        """(exit code, stdout, stderr) of `muspel args`, run in cwd (default: outside the realm), as session."""
        env = {**self.env, **({"CLAUDE_CODE_SESSION_ID": session} if session else {})}
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(list(args), env=env, cwd=cwd or self.tmp, today=TODAY)
        return code, out.getvalue(), err.getvalue()

    def ok(self, *args, cwd=None, session=None):
        """The stripped output of a command that has to succeed without warnings."""
        code, out, err = self.run(*args, cwd=cwd, session=session)
        assert code == 0, err
        assert "warning" not in err, err
        return out.strip()

    def json(self, *args, **kwargs):
        return json.loads(self.ok(*args, "--json", **kwargs))

    def refused(self, *args, **kwargs):
        """The error of a command that has to fail with a usage error."""
        code, _, err = self.run(*args, **kwargs)
        assert code == 2, err
        return err

    def _hook(self, event, payload):
        stdin = io.StringIO(payload if isinstance(payload, str) else json.dumps(payload))
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = main(["hook", event], env=self.env, cwd=self.tmp, today=TODAY, stdin=stdin)
        return code, out.getvalue(), err.getvalue()

    def hook(self, event, payload):
        """(exit code, stderr) of a hook given payload: a dict sent as JSON, or raw text."""
        code, _, err = self._hook(event, payload)
        return code, err

    def session_start(self, cwd):
        """(exit code, stdout) of the session-start hook in cwd."""
        code, out, _ = self._hook("session-start", {"cwd": str(cwd), "source": "startup"})
        return code, out

    # Writing notes through muspel.

    def init(self, *flags):
        """`realm init` here, with flags such as `--no-snapshots`, and project api."""
        self.ok("realm", "init", *flags, str(self.root))
        self.ok("project", "add", "api", "Backend API")
        return self

    def issue(self, title, *extra, project="api", type="task", scored=True):
        """A new issue, scored unless extra holds a score or scored=False: an issue without a full score is a draft."""
        score = TASK_SCORE if scored and "--score" not in extra else ()
        return Path(self.ok("issue", "new", title, "--type", type, "-p", project, *score, *extra))

    def epic(self, title, *extra, project="api", scored=True):
        """A new epic, scored unless extra holds a score or scored=False."""
        score = EPIC_SCORE if scored and "--score" not in extra else ()
        return Path(self.ok("issue", "new", title, "--type", "epic", "-p", project, *score, *extra))

    def checkout(self, name):
        """A git checkout with the remote github.com/acme/name, linked to no project."""
        checkout = self.tmp / f"{name}-checkout"
        git(self.tmp, "init", "-q", str(checkout))
        git(checkout, "remote", "add", "origin", f"git@github.com:acme/{name}.git")
        return checkout

    def linked_checkout(self, project="api"):
        """A git checkout with a GitHub remote, linked to project."""
        checkout = self.checkout(project)
        self.ok("project", "link", project, str(checkout))
        return checkout

    def write_issue(self, project, slug, title=None, body="", outcome=True, **meta):
        """An issue note written by hand, without muspel; see helpers.write_issue. Ids count up per project."""
        self._ids = getattr(self, "_ids", {})

        def next_id(name):
            self._ids[name] = self._ids.get(name, 0) + 1
            return self._ids[name]

        return write_issue(self.root, next_id, project, slug, title, body, outcome, **meta)

    # Boundaries and participants, written by hand.

    def write(self, path, text):
        """The file at path in the realm, written by hand with text."""
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def project(self, name, *repos, uses=()):
        """Project name, added if new, its PROJECT.md listing repos and, under `uses`, the repos it uses."""
        if not (self.root / "projects" / name).is_dir():
            self.ok("project", "add", name, f"The {name}")
        repo_lines = "".join(f"  - url: {repo}\n" for repo in repos)
        uses_line = f"uses: [{', '.join(uses)}]\n" if uses else ""
        self.write(f"projects/{name}/PROJECT.md", f"---\ndescription: The {name}\nrepos:\n{repo_lines}{uses_line}---\n")

    def boundary(self, path, **fields):
        """A boundary file at path with fields as its frontmatter: class service unless given, a None field left
        out, a list written as `[a, b]`."""
        fields = {"class": "service", **fields}
        lines = [
            f"{key}: {'[' + ', '.join(value) + ']' if isinstance(value, list) else value}"
            for key, value in fields.items()
            if value is not None
        ]
        self.write(path, "---\n" + "\n".join(lines) + "\n---\n\n# A boundary\n")

    # Reading the realm.

    @property
    def tree(self):
        """The realm as muspel reads it, for tests that call its functions directly."""
        return Tree(self.root)

    def note(self, ref):
        """The path of the note with reference ref, such as `api:1`."""
        project, number = ref.split(":")
        (path,) = (self.root / "projects" / project / "issues").glob(f"{number}-*.md")
        return path

    def meta(self, path):
        return parse_note(Path(path).read_text())[0]

    def edit_text(self, path, old, new):
        """Replace old in the note at path with new, as a hand edit."""
        text = Path(path).read_text()
        assert old in text, path
        Path(path).write_text(text.replace(old, new, 1))

    def roadmap(self, project="api"):
        """A project's ROADMAP.md, or the realm's with project=None."""
        return ((self.root / "projects" / project) if project else self.root).joinpath("ROADMAP.md").read_text()

    def findings(self, level):
        """The messages of check's findings at level, from check run in-process, without a forge first."""
        return [f.message for f in check_tree(self.tree, today=TODAY) if f.level == level]

    def check(self):
        """(exit code, JSON) of `forge --check` after a forge."""
        self.ok("forge")
        code, out, _ = self.run("forge", "--check", "--json")
        return code, json.loads(out)

    # Git, for realms with snapshots.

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
        """A copy of this realm and its user config in tmp, for a test that writes; it finds its realm through
        MUSPEL_REALM, since the user config names the original."""
        shutil.copytree(self.tmp, tmp, dirs_exist_ok=True)
        return Realm(tmp, pinned=True)


@pytest.fixture
def bare(tmp_path):
    """A folder with no realm yet."""
    return Realm(tmp_path)


@pytest.fixture
def realm(bare):
    """A realm without snapshots, with project api."""
    return bare.init("--no-snapshots")


@pytest.fixture
def participants(realm):
    """A realm whose projects api and web list their repos, with the shared participant end-users."""
    realm.project("api", API_REPO)
    realm.project("web", "github.com/acme/web")
    realm.write(END_USERS, "# End users\n\nPeople who use the shop.\n")
    return realm


@pytest.fixture
def graph(participants):
    """participants, plus project shop: web and shop use api's repo, and web provides the ui boundary to end-users."""
    participants.project("web", "github.com/acme/web", uses=[API_REPO])
    participants.project("shop", "github.com/acme/shop", uses=[API_REPO])
    participants.boundary(UI, **{"class": "ui", "providers": ["web"], "consumers": ["end-users"]})
    return participants
