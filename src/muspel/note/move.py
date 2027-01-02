"""Move or remove a note's file: delete, merge, retitle and transfer, each repointing the links and the fields
that name the note."""

import re
from pathlib import Path

from muspel import files, frontmatter, links
from muspel.errors import MuspelError
from muspel.model import (
    SHARED,
    Issue,
    as_list,
    is_one_line,
    link_target,
    parse_note,
)
from muspel.note.create import free_path, next_id, set_id, slugify, take_ids
from muspel.note.edit import set_note_fields
from muspel.note.refs import ref_of
from muspel.tree import (
    EVIDENCE_DIR,
)


def _moved(mapping, old_ref=None, ref=None):
    """A links.rewrite swap: a target that is a key of mapping {old path: new path} names the new path, and a
    label that reads old_ref, the note's reference before a transfer, reads ref."""

    def swap(target, label):
        if target not in mapping:
            return target, label
        return mapping[target], ref if old_ref and ref and label == old_ref else label

    return swap


def _move_note(tree, old, new, ref=None):
    """Move the note at old to new: rewrite links to it across the tree, repoint parent and blocked_by fields that
    name it (see _repoint), and rewrite its own relative links for its new folder. Frontmatter paths of the moved
    note itself are left to the caller."""
    _repoint(tree, old, new, ref)

    # The moved note's own relative links now start from a different folder.
    text = links.rewrite(old.read_text(encoding="utf-8"), old.parent, tree.root, _moved({old: new}), base=new.parent)
    files.write_text(new, text)
    files.remove(old)


def _repoint(tree, old, new, ref=None, generated=True):
    """Rewrite links to the note at old across the realm to name new instead, and the parent and blocked_by fields
    that name it to hold ref: given, or the ref of the note at new, or at old while new is not written yet. A ref
    that does not change is left as it is. generated: also rewrite the
    generated ROADMAP.md and HISTORY.md, so `forge` reads a moved note's old row as its own; a merge passes False,
    so the old row keeps naming the merged note."""
    old_ref = ref_of(tree, old)
    ref = ref or ref_of(tree, new) or old_ref
    for md in links.markdown_files(tree.root, skip=() if generated else GENERATED):
        if md.resolve() == old:
            continue
        text = md.read_text(encoding="utf-8")
        rewritten = links.rewrite(text, md.parent, tree.root, _moved({old: new}, old_ref, ref))
        if rewritten != text:
            files.write_text(md, rewritten)
    for note in tree.issues():
        if note.path.resolve() == old:
            continue
        updates = {}
        if note.parent and note.parent != ref and note.link_target(note.parent) == old:
            updates["parent"] = ref
        moved = [ref if note.link_target(b) == old else b for b in note.blocked_by]
        if moved != note.blocked_by:
            updates["blocked_by"] = moved
        if updates:
            set_note_fields(note.path, updates)


GENERATED = ("ROADMAP.md", "HISTORY.md")  # written by `forge`, which drops links to deleted notes


def referrers(tree, path):
    """The notes and other markdown files in the realm that name the note at path: a link in their text, or a
    `parent` or `blocked_by` field. Generated files do not count."""
    target = Path(path).resolve()
    found = []
    for md in links.markdown_files(tree.root, skip=GENERATED):
        if md.resolve() == target:
            continue
        if any(path == target for _, path in links.targets(md.read_text(encoding="utf-8"), md.parent, tree.root)):
            found.append(md)
    for note in tree.issues():
        named = [n for n in (note.parent, *note.blocked_by) if n]
        if note.path not in found and any(note.link_target(n) == target for n in named):
            found.append(note.path)
    return found


def delete_note(tree, note):
    """Delete a note nothing names, with the evidence folders it owns. Refuses, listing them, while a note or file in
    the realm links to it or into its evidence, or names it in `parent` or `blocked_by`: merge it instead, or fix
    those first. Files in its own evidence folders do not count."""
    folders = evidence_folders(tree, note)
    named_by = [p for p in referrers(tree, note.path) if not inside(p, folders)]
    named_by += [p for p in links_into(tree, folders, note.path.resolve()) if p not in named_by]
    if named_by:
        names = ", ".join(str(p.relative_to(tree.root)) for p in named_by)
        raise MuspelError(f"{note.path.name} is named by {names}; fix those first, or merge it into another note")
    files.remove(note.path)
    for folder in folders:
        files.remove(folder)


def merge_note(tree, note, other, today):
    """Merge note into other, of the same kind: other keeps its fields and gains note's text under `## Merged from
    <title> (<date>)`, with note's upstream link and blockers; links, parent and blocked_by that name note name
    other; note is removed. Returns other's path."""
    old, new = note.path.resolve(), other.path.resolve()
    if old == new:
        raise MuspelError("a note cannot be merged into itself")
    if type(note) is not type(other) and not getattr(note, "is_draft", False):
        raise MuspelError(f"{note.path.name} and {other.path.name} are different kinds of note; merge like into like")
    heading = f"Merged from {note.title} ({today.isoformat()})"
    _link_to_section(tree, new, old, heading_anchor(heading))
    _repoint(tree, old, new, generated=False)
    _, rest = frontmatter.split(old.read_text(encoding="utf-8"))
    body = re.sub(r"^\s*# .+\n?", "", rest, count=1)
    body = links.rewrite(body, old.parent, tree.root, _moved({}), base=new.parent).strip()
    urls = ", ".join(map(str, as_list("upstream", note.meta.get("upstream"))))
    section = f"## {heading}\n\n" + (f"Upstream: {urls}\n\n" if urls else "")
    text = new.read_text(encoding="utf-8").rstrip("\n") + "\n\n" + section + (body + "\n" if body else "")
    files.write_text(new, text)
    blockers = getattr(note, "blocked_by", [])
    if isinstance(other, Issue):
        current = parse_note(new.read_text(encoding="utf-8"))[0].get("blocked_by") or []
        refs = tree.refs()
        kept = []
        for b in [*current, *blockers]:
            if b not in kept and link_target(b, refs) not in (new, old):
                kept.append(b)
        if kept != current:
            set_note_fields(new, {"blocked_by": kept})
    files.remove(old)
    return new


def heading_anchor(heading):
    """The anchor of a markdown heading, as GitHub and most editors make it: lower case, punctuation dropped, spaces
    as hyphens."""
    return re.sub(r"[^\w\- ]", "", heading.lower()).replace(" ", "-")


def _link_to_section(tree, path, target, anchor):
    """Point the links in the note at path to the note file target at `#anchor` in the same note instead, so a link
    to a note merged into it leads to the section that holds the merged text."""

    def swap(linked, label):
        return (f"#{anchor}" if linked == target else linked), label

    files.write_text(path, links.rewrite(path.read_text(encoding="utf-8"), path.parent, tree.root, swap))


def retitle(tree, note, title, keep_name=False):
    """Set the `# ` heading of an issue or epic to title and, unless keep_name, rename its file to
    `<id>-<slug of title>.md`, rewriting links, parent and blocked_by that name it. Returns the note's path.
    The same title changes nothing."""
    title = title.strip()
    if not title or not is_one_line(title):
        raise MuspelError("the title must be one line of text")
    path = note.path.resolve()
    if title != note.title:
        text = path.read_text(encoding="utf-8")
        head = frontmatter.head(text)
        rest = text[len(head) :]
        heading = re.compile(r"^# .+$", re.M)
        rest = heading.sub(lambda _: f"# {title}", rest, count=1) if heading.search(rest) else f"\n# {title}\n{rest}"
        files.write_text(path, head + rest)
    if keep_name:
        return path
    name = f"{note.id}-{slugify(title)}.md" if note.id else f"{slugify(title)}.md"
    if name == path.name:
        return path
    new = free_path(path.parent / name)
    _move_note(tree, path, new)
    return new


def transfer_issue(tree, issue, project, projects=None):
    """Move an issue or epic to another project, keeping every link to it and from it working: an epic's children
    follow it."""
    tree.require_project(project)
    if project == issue.project:
        raise MuspelError(f"{issue.path.name} is already in {project}")
    old = issue.path.resolve()
    number = next_id(tree, project)
    name = issue.path.name.removeprefix(f"{issue.id}-") if issue.id else issue.path.name
    new = free_path((tree.project_dir(project) / "issues" / f"{number}-{name}").resolve())

    folders = evidence_folders(tree, issue)
    targets = {f: tree.project_dir(project) / EVIDENCE_DIR / f"{number}-{f.name.partition('-')[2]}" for f in folders}
    taken = [t for t in targets.values() if t.exists()]
    if taken:
        raise MuspelError(f"{taken[0].relative_to(tree.root)} exists; rename it before the transfer")
    _move_note(tree, old, new, ref=f"{project}:{number}")
    for folder, target in targets.items():
        _move_folder(tree, folder, target)
    set_id(new, number)
    take_ids(tree, project, number + 1)

    set_note_fields(new, {"projects": list(projects or []) if project == SHARED else []})
    return new


def evidence_folders(tree, issue):
    """The `<id>-<topic>` folders in the issue's project's evidence/: the evidence the issue owns."""
    folder = tree.project_dir(issue.project) / EVIDENCE_DIR
    if not issue.id or not folder.is_dir():
        return []
    return [
        entry.resolve()
        for entry in sorted(folder.iterdir())
        if entry.is_dir() and entry.name.startswith(f"{issue.id}-")
    ]


def _move_folder(tree, old, new):
    """Move the folder old to new and rewrite every link in the realm into it. Markdown files inside keep their
    links to each other and to the rest of the realm."""
    old, new = old.resolve(), new.resolve()
    inside = [old, *sorted(p.resolve() for p in old.rglob("*"))]
    mapping = {path: new / path.relative_to(old) for path in inside}
    files.rename(old, new)
    for path, moved in mapping.items():
        if moved.is_file() and moved.suffix == ".md":
            text = moved.read_text(encoding="utf-8")
            files.write_text(moved, links.rewrite(text, path.parent, tree.root, _moved(mapping), base=moved.parent))
    for md in links.markdown_files(tree.root):
        if md.resolve().is_relative_to(new):
            continue
        text = md.read_text(encoding="utf-8")
        rewritten = links.rewrite(text, md.parent, tree.root, _moved(mapping))
        if rewritten != text:
            files.write_text(md, rewritten)


def inside(path, folders):
    return any(Path(path).resolve().is_relative_to(folder) for folder in folders)


def links_into(tree, folders, exclude):
    """The markdown files of the realm, other than exclude and those in the folders, that link into a folder."""
    found = []
    for md in links.markdown_files(tree.root, skip=GENERATED):
        if md.resolve() == exclude or inside(md, folders):
            continue
        if any(
            inside(path, folders) for _, path in links.targets(md.read_text(encoding="utf-8"), md.parent, tree.root)
        ):
            found.append(md)
    return found
