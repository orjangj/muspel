"""Every change muspel makes to a file goes through here, so a command knows each path it wrote and removed. The
snapshot of a command commits exactly those paths, and nothing a person or another session changed meanwhile."""

import contextlib
import contextvars
import shutil
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class Touched:
    """The files a command wrote and removed, as absolute paths in the order first touched."""

    written: list = field(default_factory=list)
    removed: list = field(default_factory=list)
    trailers: list = field(default_factory=list)  # for the command's snapshot, such as `Merged-into: api:1`

    def write(self, path):
        path = Path(path).resolve()
        if path in self.removed:
            self.removed.remove(path)
        if path not in self.written:
            self.written.append(path)

    def remove(self, path):
        path = Path(path).resolve()
        if path in self.written:
            self.written.remove(path)
        if path not in self.removed:
            self.removed.append(path)

    def to_json(self):
        return {"written": [str(p) for p in self.written], "removed": [str(p) for p in self.removed]}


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


def write_text(path, text):
    path = Path(path)
    path.write_text(text)
    _record("write", path)


def remove(path):
    """Delete a file, or a folder with everything in it."""
    path = Path(path)
    if path.is_dir():
        shutil.rmtree(path)
    else:
        path.unlink()
    _record("remove", path)


def write_bytes(path, data):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    _record("write", path)


def add_trailer(text):
    """Add a trailer, `Key: value`, to the snapshot of the running command."""
    for touched in _recorders.get():
        touched.trailers.append(text)


def rename(old, new):
    """Move a file or a folder, making the folders above new as needed."""
    old, new = Path(old), Path(new)
    new.parent.mkdir(parents=True, exist_ok=True)
    old.rename(new)
    _record("remove", old)
    _record("write", new)
