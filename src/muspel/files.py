"""Every change muspel makes to a file goes through here, so a command knows each path it wrote and removed. The
snapshot of a command commits exactly those paths, and nothing a person or another session changed meanwhile."""

import contextlib
import contextvars
import os
import re
import secrets
import shutil
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Touched:
    """The files a command wrote and removed, as absolute paths in the order first touched."""

    written: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    trailers: list = field(default_factory=list)  # for the command's snapshot, such as `Merged-into: api:1`
    dropped: list = field(default_factory=list)  # (path, key) of each frontmatter key a write left out

    def write(self, path):
        path = Path(path).resolve()
        if path in self.removed:
            self.removed.remove(path)
        if path not in self.written:
            self.written.append(path)

    def drop(self, item):
        self.dropped.append(item)

    def remove(self, path):
        path = Path(path).resolve()
        if path in self.written:
            self.written.remove(path)
        if path not in self.removed:
            self.removed.append(path)


_recorders = contextvars.ContextVar("recorders", default=())


@contextlib.contextmanager
def recording():
    """Record every file written and removed inside the block, also by code that records into a Touched of its
    own."""
    touched = Touched()
    token = _recorders.set((*_recorders.get(), touched))
    try:
        yield touched
    finally:
        _recorders.reset(token)


def _record(method, path):
    for touched in _recorders.get():
        getattr(touched, method)(path)


TEMP_SUFFIX = ".muspel-{}.tmp"
TEMP_NAME = re.compile(r"\..+\.muspel-[0-9a-f]+\.tmp")


def is_temp_file(path):
    """Whether path is a temp file of a write in progress, or of one that was cut off."""
    return bool(TEMP_NAME.fullmatch(Path(path).name))


def dropped(path, key):
    """Record that a write of the note at path left out its frontmatter key."""
    _record("drop", (Path(path).resolve(), key))


def write_text(path, text):
    write_bytes(path, text.encode("utf-8"))


def remove(path):
    """Delete a file, or a folder with everything in it; each file inside is recorded as removed."""
    path = Path(path)
    inside = _files_in(path)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    for item in inside:
        _record("remove", item)


def _files_in(path):
    """path itself when it is a file; every file below it, in sorted order, when it is a folder."""
    path = Path(path).resolve()
    return sorted(p for p in path.rglob("*") if not p.is_dir()) if path.is_dir() else [path]


def write_bytes(path, data):
    """Write data to path, making the folders above it as needed."""
    path = Path(path)
    replace(path, data)
    _record("write", path)


def replace(path, data):
    """Replace path with data in one step, without recording it: a reader sees the old file or the new one, never
    a part of the new one. The data goes to a temp file next to path, which then takes its place."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = path.with_name(f".{path.name}" + TEMP_SUFFIX.format(secrets.token_hex(4)))
    try:
        with open(temp, "xb") as out:  # a new file gets the mode the umask gives it
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if (mode := _mode(path)) is not None:
            os.chmod(temp, mode)
        os.replace(temp, path)
    except BaseException:
        temp.unlink(missing_ok=True)
        raise


def _mode(path):
    """The permission bits of path, or None when it does not exist."""
    try:
        return path.stat().st_mode & 0o7777
    except FileNotFoundError:
        return None


def add_trailer(text):
    """Add a trailer, `Key: value`, to the snapshot of the running command."""
    for touched in _recorders.get():
        touched.trailers.append(text)


def rename(old, new):
    """Move a file or a folder, making the folders above new as needed; each file inside is recorded at both
    places."""
    old, new = Path(old).resolve(), Path(new).resolve()
    inside = _files_in(old)
    new.parent.mkdir(parents=True, exist_ok=True)
    old.rename(new)
    for item in inside:
        _record("remove", item)
        _record("write", new / item.relative_to(old) if item != old else new)
