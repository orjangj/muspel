"""A project's PROJECT.md and the repos linked to it: its description, its repo links, the keys muspel writes to
it, and the project rows of `project list`."""

import json
from dataclasses import dataclass
from pathlib import Path

from muspel import files, frontmatter
from muspel.errors import MuspelError
from muspel.model import (
    as_list,
    json_value,
)
from muspel.render import (
    json_header,
)
from muspel.repo import checkout_remote, checkout_repo, checkout_top, remote_id
from muspel.tree import (
    PROJECT_FILE,
    find_path_link,
    read_user_config,
    remove_path_link,
    set_path_link,
)


def edit_project(tree, project, description):
    """Replace a project's description; its repos and the roadmap text stay."""
    tree.require_project(project)
    if not description.strip():
        raise MuspelError("the description must not be empty")
    set_fields(tree.project_dir(project) / PROJECT_FILE, {"description": description.strip()})


@dataclass
class LinkPlan:
    """What linking a folder would write: a repo name in the tree, or a path link on this machine."""

    repo: str = None
    folder: Path = None
    top: Path = None


def plan_link(tree, project, target, config_home=None):
    """Check a link without writing anything; raises MuspelError for a link that cannot be made."""
    target = Path(target).expanduser().resolve()
    if not target.is_dir():
        raise MuspelError(f"{target} is not a folder")
    top = checkout_top(target)
    url = checkout_remote(top) if top else None
    if url is None:
        if config_home is None:
            raise MuspelError(f"{target} has no remote; a link by path needs the user config")
        folder = top or target
        current = read_user_config(config_home).links.get(folder)
        if current and current != (tree.root, project):
            raise MuspelError(f"{folder} is already linked to project '{current[1]}' in {current[0]}")
        return LinkPlan(folder=folder)
    repo = remote_id(url)
    if repo is None:
        raise MuspelError(f"remote '{url}' of {top} is a local path, not a repository host")
    for other in tree.projects():
        if other != project and repo in tree.project_meta(other)["repos"]:
            raise MuspelError(f"{repo} is already linked to project '{other}'")
    return LinkPlan(repo=repo, top=top)


def apply_link(tree, project, plan, config_home=None):
    """Write a checked link; returns what was linked."""
    if plan.folder is not None:
        set_path_link(plan.folder, tree.root, project, config_home=config_home)
        return f"{plan.folder} (path link, this machine only)"
    if plan.repo not in tree.project_meta(project)["repos"]:
        path = tree.project_dir(project) / PROJECT_FILE
        written = frontmatter.parse(path.read_text(encoding="utf-8"))[0].get("repos") or []
        set_fields(path, {"repos": [*as_list("repos", written), plan.repo]})
    if config_home is not None:
        remove_path_link(plan.top, config_home=config_home)
    return plan.repo


def link_repo(tree, project, target, config_home=None):
    """Link a checkout or folder to a project. A checkout with a remote is stored in the tree as its repo name; a
    folder with no remote is linked on this machine only (needs config_home). Returns what was linked."""
    tree.require_project(project)
    return apply_link(tree, project, plan_link(tree, project, target, config_home), config_home)


def which_project(tree, cwd, config_home=None):
    """The project of the checkout or folder at cwd: by repo name in the tree, then by a link on this machine."""
    _, repo = checkout_repo(cwd)
    if repo is not None:
        for project in tree.projects():
            if repo in tree.project_meta(project)["repos"]:
                return project
    if config_home is not None:
        link = find_path_link(cwd, read_user_config(config_home).links)
        if link and link[1] == tree.root and link[2] in tree.projects():
            return link[2]
    return None


def path_links(tree, config_home):
    """{project: [folder, ...]} linked to this tree on this machine."""
    result = {}
    for folder, (root, project) in sorted(read_user_config(config_home).links.items()):
        if root == tree.root:
            result.setdefault(project, []).append(str(folder))
    return result


def projects_json(tree, config_home=None):
    issues = [i for i in tree.issues() if i.is_open]
    drafts = tree.drafts(issues=issues)
    paths = path_links(tree, config_home) if config_home is not None else {}
    rows = []
    for name in tree.projects():
        meta = tree.project_meta(name)
        own = [i for i in issues if i.project == name]
        ranked = [i for i in own if not i.is_draft]
        rows.append(
            {
                "name": name,
                "description": json_value("description", meta["description"]),
                "repos": meta["repos"],
                "paths": paths.get(name, []),
                "open": len(own),
                "drafts": sum(1 for e in drafts if e.project == name),
                **{plan: sum(1 for i in ranked if i.plan == plan) for plan in ("now", "next", "backlog")},
            }
        )
    return json.dumps({**json_header(tree.root), "projects": rows}, indent=2)


def set_fields(path, updates):
    """Set frontmatter keys of the PROJECT.md at path in place, keeping its other lines; see frontmatter.set_keys."""
    try:
        text = frontmatter.set_keys(path.read_text(encoding="utf-8"), updates)
    except ValueError:
        raise MuspelError(f"{path} has no frontmatter") from None
    files.write_text(path, text)
