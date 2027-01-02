"""Links in the text of notes and other markdown files of the realm. No other muspel module, so the rules are
tested with plain strings.

muspel supports two kinds of link target: a URL (`https://…`), which it leaves as written, and a path, absolute
or relative to the file, with an optional `#anchor`. It reads and rewrites only a path whose target is inside the
realm. Any other link, such as a mail link, a path that leaves the realm, or any link in code, is text muspel
never touches."""

import os
import re
from pathlib import Path

LINK = re.compile(r"\[([^\]]*)\]\(([^)\s]+)\)")  # [label](target)
CODE = re.compile(r"^```.*?^```|`[^`\n]*`", re.M | re.S)  # a link written in code is an example, not a link
SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]+:")  # `https:`, `mailto:`: a URL or another scheme, not a path


def relative(path, base):
    """path written as a link from the folder base."""
    return Path(os.path.relpath(path, base)).as_posix()


def is_url(target):
    return str(target).startswith(("https://", "http://"))


def _path(target, folder, root):
    """The resolved path a link target in folder names inside root, or None when it is no such path."""
    path = target.partition("#")[0]
    if not path or SCHEME.match(path):
        return None
    resolved = (Path(folder) / path).resolve()
    return resolved if resolved.is_relative_to(Path(root).resolve()) else None


def _outside_code(text, change):
    """text with change applied to each part outside code."""
    parts, last = [], 0
    for code in CODE.finditer(text):
        parts += [change(text[last : code.start()]), code.group(0)]
        last = code.end()
    return "".join([*parts, change(text[last:])])


def targets(text, folder, root):
    """(target as written, less its anchor; resolved path) of each path link in text, written in folder, to a
    target inside root, in order, outside code."""
    found = []

    def collect(part):
        for match in LINK.finditer(part):
            path = _path(match.group(2), folder, root)
            if path is not None:
                found.append((match.group(2).partition("#")[0], path))
        return part

    _outside_code(text, collect)
    return found


def rewrite(text, folder, root, swap, base=None):
    """text, written in folder, with each path link to a target inside root passed through swap(path, label),
    which returns (path, label), or (text, label) to write text as the target as it is. The link is written back
    from base, the folder the text will be read from (folder by default): an absolute link stays absolute, a
    relative one is relative to base, and its anchor stays. A link that swap and base leave as they were keeps
    its text exactly."""
    base = Path(base or folder)

    def change(match):
        label, target = match.groups()
        path = _path(target, folder, root)
        if path is None:
            return match.group(0)
        new_path, new_label = swap(path, label)
        if new_path == path and new_label == label and base == Path(folder):
            return match.group(0)
        if isinstance(new_path, str):
            return f"[{new_label}]({new_path})"
        _, hash_, anchor = target.partition("#")
        written = new_path.as_posix() if target.startswith("/") else relative(new_path, base)
        return f"[{new_label}]({written}{hash_}{anchor})"

    return _outside_code(text, lambda part: LINK.sub(change, part))


def markdown_files(root, skip=()):
    """The markdown files under root, sorted, less those in `.git` and those whose name is in skip."""
    root = Path(root)
    return [
        path
        for path in sorted(root.rglob("*.md"))
        if ".git" not in path.relative_to(root).parts and path.name not in skip
    ]
