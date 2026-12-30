"""`muspel realm init` gives the realm a git repo, and `snapshot.commit` commits through a private index."""

import shutil
import threading
from unittest import mock

import pytest

from muspel import snapshot
from muspel.errors import MuspelError
from tests.system.conftest import Realm, git

IDENTITY = {"user.name": "Ada Example", "user.email": "ada@example.com"}
# Enough rounds that the two writers' commits interleave, and more sessions committing first than the five
# attempts a commit once had.
COMMITS_PER_WRITER = 5
SESSIONS_FIRST = 6


def make_repo(path):
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q")
    for key, value in IDENTITY.items():
        git(path, "config", key, value)
    return path


@pytest.fixture
def bare(tmp_path):
    """A folder with no realm yet."""
    return Realm(tmp_path)


def init(realm, *flags):
    return realm.run("realm", "init", *flags, str(realm.root))


# realm init


@pytest.mark.parametrize("make_folder", [False, True], ids=["new folder", "empty folder"])
def test_realm_init_commits_the_realm_as_its_first_snapshot_and_leaves_it_clean(bare, make_folder):
    if make_folder:
        bare.root.mkdir()

    code, out, _ = init(bare)

    assert (code, bare.subjects(), bare.status()) == (0, ["realm init"], "")
    assert "muspel.toml" in bare.git("ls-files").splitlines()
    assert "Snapshots: started, first snapshot" in out


def test_realm_init_without_git_identity_commits_as_muspel(bare):
    init(bare)

    assert bare.git("log", "--format=%an <%ae>") == "muspel <muspel@localhost>"


def test_realm_init_with_git_identity_commits_as_the_user(bare, monkeypatch):
    config = bare.tmp / "gitconfig"
    config.write_text("[user]\n\tname = Ada Example\n\temail = ada@example.com\n")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))

    init(bare)

    assert bare.git("log", "--format=%an <%ae>") == "Ada Example <ada@example.com>"


def test_realm_init_realm_with_history_changes_nothing(bare):
    init(bare)

    code, out, _ = init(bare)

    assert (code, bare.subjects()) == (0, ["realm init"])
    assert "already a realm with snapshots" in out


@pytest.mark.parametrize("without", ["repo", "snapshots"])
def test_realm_init_realm_without_snapshots_starts_them(bare, without):
    if without == "repo":
        init(bare)
        shutil.rmtree(bare.root / ".git")
    else:
        init(bare, "--no-snapshots")

    code, out, _ = init(bare)

    assert (code, bare.subjects()) == (0, ["realm init"])
    assert "Snapshots: started, first snapshot" in out


def test_realm_init_no_snapshots_writes_the_realm_without_a_repo(bare):
    code, out, _ = init(bare, "--no-snapshots")

    assert code == 0
    assert (bare.root / "muspel.toml").is_file()
    assert not (bare.root / ".git").exists()
    assert "Snapshots" not in out


@pytest.fixture
def adoptable(bare):
    """A realm in a repo of its own that muspel did not make, with one commit."""
    init(bare, "--no-snapshots")
    make_repo(bare.root)
    (bare.root / "notes.md").write_text("old notes\n")
    bare.git("add", "notes.md")
    bare.git("commit", "-q", "-m", "old notes")
    return bare


def test_realm_init_realm_in_a_repo_is_refused_without_adopt(adoptable):
    code, _, err = init(adoptable)

    assert (code, adoptable.subjects()) == (2, ["old notes"])
    assert "--adopt" in err


def test_realm_init_adopt_prints_the_repo_and_takes_the_first_snapshot(adoptable):
    code, out, _ = init(adoptable, "--adopt")

    assert (code, adoptable.subjects()) == (0, ["realm init", "old notes"])
    assert "1 commit" in out
    assert "remotes: none" in out


def test_realm_init_adopt_refuses_uncommitted_changes_to_tracked_files(adoptable):
    (adoptable.root / "notes.md").write_text("half an edit\n")

    code, _, err = init(adoptable, "--adopt")

    assert (code, adoptable.subjects()) == (2, ["old notes"])
    assert "uncommitted" in err


def test_realm_init_folder_with_other_files_is_refused_and_left_alone(bare):
    bare.root.mkdir()
    (bare.root / "main.c").write_text("int main(void) { return 0; }\n")

    code, _, err = init(bare)

    assert code == 2
    assert "not empty" in err
    assert [p.name for p in bare.root.iterdir()] == ["main.c"]


def test_realm_init_code_repo_is_refused_even_with_adopt(bare):
    make_repo(bare.root)
    (bare.root / "main.c").write_text("int main(void) { return 0; }\n")

    code, _, _ = init(bare, "--adopt")

    assert code == 2
    assert not (bare.root / "muspel.toml").exists()


def test_realm_init_inside_another_repo_is_refused(bare):
    make_repo(bare.tmp / "code")
    notes = bare.tmp / "code" / "notes"

    code, _, err = bare.run("realm", "init", str(notes))

    assert code == 2
    assert "inside the repo at" in err
    assert not notes.exists()


# snapshot.commit


def write(realm, *names):
    for name in names:
        (realm.root / name).write_text(f"{name}\n")


def changed(realm, sha="HEAD"):
    return realm.git("show", "--name-status", "--format=", sha)


def test_commit_takes_only_the_given_paths_that_exist_and_are_not_ignored(realm):
    write(realm, ".gitignore", "a.md", "b.md", "trace.png")
    (realm.root / ".gitignore").write_text("*.png\n")

    snapshot.commit(realm.root, [".gitignore", "a.md", "trace.png", "gone.md"], "add a")

    assert changed(realm) == "A\t.gitignore\nA\ta.md"


def test_commit_of_a_removed_file_records_the_removal(realm):
    write(realm, "a.md")
    snapshot.commit(realm.root, ["a.md"], "add a")
    (realm.root / "a.md").unlink()

    snapshot.commit(realm.root, ["a.md"], "remove a")

    assert changed(realm) == "D\ta.md"


def test_commit_leaves_another_sessions_staged_file_staged(realm):
    write(realm, "a.md", "b.md")
    realm.git("add", "b.md")

    snapshot.commit(realm.root, ["a.md"], "add a")

    assert realm.status() == "A  b.md"


def test_commit_with_nothing_changed_makes_no_commit(realm):
    before = realm.head()

    assert (snapshot.commit(realm.root, ["muspel.toml"], "nothing"), realm.head()) == (None, before)


def test_advance_refuses_when_head_moved_since_it_started(realm):
    start = realm.head()
    write(realm, "a.md")
    realm.git("add", "a.md")
    realm.git("-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "-q", "-m", "other session")
    moved = realm.head()

    with pytest.raises(MuspelError):
        snapshot.advance(realm.root, realm.git("rev-parse", "HEAD^{tree}"), start, "late")

    assert realm.head() == moved


def sessions_first(times):
    """A stand-in for `snapshot._head`: after each of our first `times` reads of HEAD, another session commits
    before ours can."""
    real_head = snapshot._head
    others, inside = [], []

    def head(root):
        parent = real_head(root)
        if len(others) < times and not inside:
            others.append(root)
            inside.append(root)
            (root / f"other{len(others)}.md").write_text("other\n")
            snapshot.commit(root, [f"other{len(others)}.md"], "other session")
            inside.pop()
        return parent

    return head


@pytest.mark.parametrize("times", [1, SESSIONS_FIRST])
def test_commit_after_other_sessions_committed_first_keeps_every_change_apart(realm, times):
    write(realm, "a.md")

    with mock.patch.object(snapshot, "_head", sessions_first(times)), mock.patch.object(snapshot.time, "sleep"):
        sha = snapshot.commit(realm.root, ["a.md"], "add a")

    assert changed(realm, sha) == "A\ta.md"
    assert realm.subjects()[: times + 1] == ["add a", *["other session"] * times]


def test_commit_from_two_writers_at_once_keeps_each_writers_files_in_its_own_snapshots(realm):
    writers = {"a": [], "b": []}
    names = {name: [f"{name}{n}.md" for n in range(COMMITS_PER_WRITER)] for name in writers}
    write(realm, *names["a"], *names["b"])

    def commit_each(name):
        for file in names[name]:
            writers[name].append(snapshot.commit(realm.root, [file], file))

    threads = [threading.Thread(target=commit_each, args=(name,)) for name in writers]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    for name, shas in writers.items():
        assert [changed(realm, sha) for sha in shas] == [f"A\t{file}" for file in names[name]]
    assert realm.status() == ""
