"""`muspel realm init` gives the realm a git repo, and `snapshot.commit` commits through a private index."""

import os
import shutil
import subprocess
import threading
import unittest
from unittest import mock

from muspel import snapshot
from muspel.errors import MuspelError
from tests.test_cli import CliTestCase

IDENTITY = {"user.name": "Ada Example", "user.email": "ada@example.com"}


def git(path, *args):
    return subprocess.run(["git", "-C", str(path), *args], capture_output=True, text=True, check=True).stdout.strip()


def make_repo(path, identity=True):
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    if identity:
        for key, value in IDENTITY.items():
            git(path, "config", key, value)
    return path


class GitTestCase(CliTestCase):
    def setUp(self):
        super().setUp()  # also keeps the user's global git config out
        for name in ("GIT_AUTHOR_NAME", "GIT_AUTHOR_EMAIL", "GIT_COMMITTER_NAME", "GIT_COMMITTER_EMAIL"):
            os.environ.pop(name, None)

    def commits(self, path):
        return git(path, "log", "--format=%s").splitlines()


class RealmInitCreatesRepoTest(GitTestCase):
    def test_realm_init_new_folder_commits_the_realm_as_its_first_snapshot(self):
        code, out, _ = self.run_cli("realm", "init", str(self.root))

        self.assertEqual(code, 0)
        self.assertEqual(self.commits(self.root), ["realm init"])
        self.assertIn("muspel.toml", git(self.root, "ls-files").splitlines())
        self.assertIn("Snapshots: started, first snapshot", out)

    def test_realm_init_empty_folder_commits_the_realm(self):
        self.root.mkdir()

        code, _, _ = self.run_cli("realm", "init", str(self.root))

        self.assertEqual((code, self.commits(self.root)), (0, ["realm init"]))

    def test_realm_init_leaves_the_working_tree_and_index_clean(self):
        self.run_cli("realm", "init", str(self.root))

        self.assertEqual(git(self.root, "status", "--porcelain"), "")

    def test_realm_init_without_git_identity_commits_as_muspel(self):
        self.run_cli("realm", "init", str(self.root))

        self.assertEqual(git(self.root, "log", "--format=%an <%ae>"), "muspel <muspel@localhost>")

    def test_realm_init_with_git_identity_commits_as_the_user(self):
        with mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(self.write_global_identity())}):
            self.run_cli("realm", "init", str(self.root))

        self.assertEqual(git(self.root, "log", "--format=%an <%ae>"), "Ada Example <ada@example.com>")

    def write_global_identity(self):
        path = self.tmp / "gitconfig"
        path.write_text("[user]\n\tname = Ada Example\n\temail = ada@example.com\n")
        return path


class RealmInitExistingRealmTest(GitTestCase):
    def setUp(self):
        super().setUp()
        self.run_cli("realm", "init", str(self.root))

    def test_realm_init_realm_with_history_changes_nothing_and_exits_zero(self):
        code, out, _ = self.run_cli("realm", "init", str(self.root))

        self.assertEqual((code, self.commits(self.root)), (0, ["realm init"]))
        self.assertIn("already a realm with snapshots", out)

    def test_realm_init_realm_without_repo_creates_one(self):
        shutil.rmtree(self.root / ".git")

        code, out, _ = self.run_cli("realm", "init", str(self.root))

        self.assertEqual((code, self.commits(self.root)), (0, ["realm init"]))
        self.assertIn("Snapshots: started, first snapshot", out)


class RealmInitAdoptTest(GitTestCase):
    def setUp(self):
        super().setUp()
        self.run_cli("realm", "init", str(self.root))
        shutil.rmtree(self.root / ".git")
        make_repo(self.root)
        (self.root / "notes.md").write_text("old notes\n")
        git(self.root, "add", "notes.md")
        git(self.root, "commit", "-q", "-m", "old notes")

    def test_realm_init_untracked_realm_in_a_repo_is_refused_without_adopt(self):
        code, _, err = self.run_cli("realm", "init", str(self.root))

        self.assertEqual((code, self.commits(self.root)), (2, ["old notes"]))
        self.assertIn("--adopt", err)

    def test_realm_init_adopt_prints_the_repo_and_takes_the_first_snapshot(self):
        code, out, _ = self.run_cli("realm", "init", "--adopt", str(self.root))

        self.assertEqual((code, self.commits(self.root)), (0, ["realm init", "old notes"]))
        self.assertIn("1 commit", out)
        self.assertIn("remotes: none", out)

    def test_realm_init_adopt_refuses_uncommitted_changes_to_tracked_files(self):
        (self.root / "notes.md").write_text("half an edit\n")

        code, _, err = self.run_cli("realm", "init", "--adopt", str(self.root))

        self.assertEqual((code, self.commits(self.root)), (2, ["old notes"]))
        self.assertIn("uncommitted", err)


class RealmInitNoSnapshotsTest(GitTestCase):
    def test_realm_init_no_snapshots_writes_the_realm_without_a_repo(self):
        code, out, _ = self.run_cli("realm", "init", "--no-snapshots", str(self.root))

        self.assertEqual(code, 0)
        self.assertTrue((self.root / "muspel.toml").is_file())
        self.assertFalse((self.root / ".git").exists())
        self.assertNotIn("Snapshots", out)

    def test_realm_init_on_a_realm_without_snapshots_starts_snapshots(self):
        self.run_cli("realm", "init", "--no-snapshots", str(self.root))

        code, _, _ = self.run_cli("realm", "init", str(self.root))

        self.assertEqual((code, self.commits(self.root)), (0, ["realm init"]))


class RealmInitRefusesTest(GitTestCase):
    def test_realm_init_folder_with_other_files_is_refused_and_left_alone(self):
        self.root.mkdir()
        (self.root / "main.c").write_text("int main(void) { return 0; }\n")

        code, _, err = self.run_cli("realm", "init", str(self.root))

        self.assertEqual(code, 2)
        self.assertIn("not empty", err)
        self.assertEqual(sorted(p.name for p in self.root.iterdir()), ["main.c"])

    def test_realm_init_code_repo_is_refused_even_with_adopt(self):
        make_repo(self.root)
        (self.root / "main.c").write_text("int main(void) { return 0; }\n")

        code, _, _ = self.run_cli("realm", "init", "--adopt", str(self.root))

        self.assertEqual(code, 2)
        self.assertFalse((self.root / "muspel.toml").exists())

    def test_realm_init_inside_another_repo_is_refused(self):
        make_repo(self.tmp / "code")

        code, _, err = self.run_cli("realm", "init", str(self.tmp / "code" / "notes"))

        self.assertEqual(code, 2)
        self.assertIn("inside the repo at", err)
        self.assertFalse((self.tmp / "code" / "notes").exists())


class CommitTest(GitTestCase):
    def setUp(self):
        super().setUp()
        self.run_cli("realm", "init", str(self.root))

    def test_commit_takes_only_the_paths_given(self):
        (self.root / "a.md").write_text("a\n")
        (self.root / "b.md").write_text("b\n")

        snapshot.commit(self.root, ["a.md"], "add a")

        self.assertEqual(git(self.root, "show", "--name-only", "--format=", "HEAD"), "a.md")

    def test_commit_leaves_another_sessions_staged_file_staged(self):
        (self.root / "a.md").write_text("a\n")
        (self.root / "b.md").write_text("b\n")
        git(self.root, "add", "b.md")

        snapshot.commit(self.root, ["a.md"], "add a")

        self.assertEqual(git(self.root, "status", "--porcelain"), "A  b.md")

    def test_commit_with_nothing_changed_makes_no_commit(self):
        sha = snapshot.commit(self.root, ["muspel.toml"], "nothing")

        self.assertEqual((sha, self.commits(self.root)), (None, ["realm init"]))

    def test_commit_refuses_when_head_moved_since_it_started(self):
        start = git(self.root, "rev-parse", "HEAD")
        (self.root / "a.md").write_text("a\n")
        git(self.root, "add", "a.md")
        git(self.root, "-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "-q", "-m", "other session")

        with self.assertRaises(MuspelError):
            snapshot.advance(self.root, git(self.root, "rev-parse", "HEAD~0^{tree}"), start, "late")

        self.assertEqual(self.commits(self.root), ["other session", "realm init"])

    def test_commit_after_another_session_committed_keeps_both_changes(self):
        (self.root / "a.md").write_text("a\n")
        (self.root / "b.md").write_text("b\n")
        real_head = snapshot._head
        moved = []

        def head_then_other_session(root):
            parent = real_head(root)
            if not moved:
                moved.append(root)
                snapshot.commit(root, ["b.md"], "other session")
            return parent

        with mock.patch.object(snapshot, "_head", head_then_other_session):
            snapshot.commit(self.root, ["a.md"], "add a")

        self.assertEqual(self.commits(self.root), ["add a", "other session", "realm init"])
        self.assertEqual(git(self.root, "ls-tree", "--name-only", "HEAD", "a.md", "b.md"), "a.md\nb.md")

    def test_commit_while_other_sessions_commit_first_ten_times_still_commits(self):
        (self.root / "a.md").write_text("a\n")
        real_head = snapshot._head
        others, inside = [], []

        def head_then_other_session(root):
            """Each attempt of ours reads HEAD, then another session commits before ours can."""
            parent = real_head(root)
            if len(others) < SESSIONS_FIRST and not inside:
                others.append(root)
                inside.append(root)
                (root / f"other{len(others)}.md").write_text("other\n")
                snapshot.commit(root, [f"other{len(others)}.md"], "other session")
                inside.pop()
            return parent

        with mock.patch.object(snapshot, "_head", head_then_other_session), mock.patch.object(snapshot.time, "sleep"):
            sha = snapshot.commit(self.root, ["a.md"], "add a")

        self.assertEqual(git(self.root, "show", "--name-only", "--format=", sha), "a.md")

    def test_commit_skips_an_ignored_path(self):
        (self.root / ".gitignore").write_text("*.png\n")
        (self.root / "a.md").write_text("a\n")
        (self.root / "trace.png").write_text("png\n")

        snapshot.commit(self.root, [".gitignore", "a.md", "trace.png"], "add a")

        self.assertEqual(git(self.root, "show", "--name-only", "--format=", "HEAD"), ".gitignore\na.md")

    def test_commit_skips_a_path_that_neither_exists_nor_was_committed(self):
        (self.root / "a.md").write_text("a\n")

        snapshot.commit(self.root, ["a.md", "gone.md"], "add a")

        self.assertEqual(git(self.root, "show", "--name-only", "--format=", "HEAD"), "a.md")

    def test_commit_of_a_removed_file_records_the_removal(self):
        (self.root / "a.md").write_text("a\n")
        snapshot.commit(self.root, ["a.md"], "add a")
        (self.root / "a.md").unlink()

        snapshot.commit(self.root, ["a.md"], "remove a")

        self.assertEqual(git(self.root, "show", "--name-status", "--format=", "HEAD"), "D\ta.md")

    def test_commit_from_two_writers_at_once_keeps_each_writers_files_in_its_own_snapshots(self):
        writers = {"a": [], "b": []}
        for name in writers:
            for n in range(COMMITS_PER_WRITER):
                (self.root / f"{name}{n}.md").write_text(f"{name}{n}\n")

        def write(name):
            for n in range(COMMITS_PER_WRITER):
                writers[name].append(snapshot.commit(self.root, [f"{name}{n}.md"], f"{name}{n}"))

        threads = [threading.Thread(target=write, args=(name,)) for name in writers]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()

        for name, shas in writers.items():
            files = [git(self.root, "show", "--name-only", "--format=", sha) for sha in shas]
            self.assertEqual(files, [f"{name}{n}.md" for n in range(COMMITS_PER_WRITER)])
        self.assertEqual(git(self.root, "status", "--porcelain"), "")


COMMITS_PER_WRITER = 10
SESSIONS_FIRST = 10


if __name__ == "__main__":
    unittest.main()
