"""`files.write_text` and `files.write_bytes` replace a file in one step, so a reader sees the old file or the new
one, never a part of the new one."""

import os
import stat

import pytest

from muspel import files

OLD = "old text\n"
NEW = "new text\n"


def mode(path):
    return stat.S_IMODE(path.stat().st_mode)


def test_write_text_to_a_missing_folder_creates_the_folder(tmp_path):
    path = tmp_path / "issues" / "1-first.md"

    files.write_text(path, NEW)

    assert path.read_text() == NEW


def test_write_text_writes_utf_8(tmp_path):
    path = tmp_path / "note.md"

    files.write_text(path, "Blåbær\n")

    assert path.read_bytes() == "Blåbær\n".encode()


def test_write_bytes_over_a_file_leaves_only_the_new_file(tmp_path):
    path = tmp_path / "note.md"
    path.write_text(OLD)

    files.write_bytes(path, NEW.encode())

    assert (path.read_text(), sorted(p.name for p in tmp_path.iterdir())) == (NEW, ["note.md"])


def test_write_bytes_over_a_file_keeps_its_mode(tmp_path):
    path = tmp_path / "note.md"
    path.write_text(OLD)
    path.chmod(0o640)

    files.write_bytes(path, NEW.encode())

    assert mode(path) == 0o640


def test_write_bytes_of_a_new_file_gives_it_the_umask_mode(tmp_path):
    path = tmp_path / "note.md"
    old_umask = os.umask(0o022)
    try:
        files.write_bytes(path, NEW.encode())
    finally:
        os.umask(old_umask)

    assert mode(path) == 0o644


def test_write_bytes_that_fails_keeps_the_old_file_and_leaves_no_temp_file(tmp_path, monkeypatch):
    path = tmp_path / "note.md"
    path.write_text(OLD)

    def fail(fd):
        raise OSError("disk full")

    monkeypatch.setattr(os, "fsync", fail)
    with pytest.raises(OSError, match="disk full"):
        files.write_bytes(path, NEW.encode())

    assert (path.read_text(), sorted(p.name for p in tmp_path.iterdir())) == (OLD, ["note.md"])


def test_write_bytes_records_only_the_target(tmp_path):
    path = tmp_path / "note.md"

    with files.recording() as touched:
        files.write_bytes(path, NEW.encode())

    assert (touched.written, touched.removed) == ([path.resolve()], [])


@pytest.mark.parametrize(
    ("name", "expected"),
    [
        (".1-first.md.muspel-a1b2c3.tmp", True),
        ("1-first.md", False),
        (".gitignore", False),
        (".1-first.md.tmp", False),
    ],
)
def test_is_temp_file_matches_only_muspels_temp_names(name, expected):
    assert files.is_temp_file(f"projects/api/issues/{name}") is expected


def make_folder(root):
    (root / "sub").mkdir(parents=True)
    (root / "a.txt").write_text(OLD)
    (root / "sub" / "b.txt").write_text(OLD)
    return root


def test_remove_of_a_folder_records_each_file_inside(tmp_path):
    folder = make_folder(tmp_path / "evidence")

    with files.recording() as touched:
        files.remove(folder)

    assert touched.removed == [folder.resolve() / "a.txt", folder.resolve() / "sub" / "b.txt"]


def test_rename_of_a_folder_records_each_file_inside_at_both_places(tmp_path):
    old = make_folder(tmp_path / "old")
    new = tmp_path / "moved" / "new"

    with files.recording() as touched:
        files.rename(old, new)

    inside = ["a.txt", "sub/b.txt"]
    assert (touched.removed, touched.written) == (
        [old.resolve() / name for name in inside],
        [new.resolve() / name for name in inside],
    )
