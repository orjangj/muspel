"""`muspel project`: add, edit, link and list projects."""

import sys

from muspel.cli import output
from muspel.cli.option import WRITTEN_HELP, actions, command, json
from muspel.projects import apply_link, edit_project, link_repo, plan_link, project_rows, which_project
from muspel.tree import PROJECT_FILE, add_project


def register(top):
    sub = actions(command(top, "project", "add, edit, link and list projects"))
    p = command(sub, "add", "add a project")
    p.add_argument("project")
    p.add_argument("description")
    p.add_argument("--repo", action="append", default=[], metavar="PATH", help="link a checkout (repeatable)")
    json(p, WRITTEN_HELP)
    p.set_defaults(run=_add)
    p = command(sub, "link", "link a checkout or folder to a project (a folder with no remote: on this machine only)")
    p.add_argument("project")
    p.add_argument("path", nargs="?", default=".")
    json(p, "print what was linked and every file written")
    p.set_defaults(run=_link)
    p = command(sub, "edit", "change a project's description; its repos stay")
    p.add_argument("project")
    p.add_argument("--description", required=True)
    json(p, WRITTEN_HELP)
    p.set_defaults(run=_edit)
    p = command(sub, "which", "print the project of the current checkout; exit 1 when it is not linked")
    p.set_defaults(run=_which)
    p = command(sub, "list", "list projects with their open-issue counts")
    json(p)
    p.set_defaults(run=_list)


def _add(args, ctx):
    tree = ctx.tree
    plans = [plan_link(tree, args.project, ctx.cwd / repo, config_home=ctx.config_home) for repo in args.repo]
    add_project(tree, args.project, args.description)
    for plan in plans:
        apply_link(tree, args.project, plan, config_home=ctx.config_home)
    output.print_written(ctx, args.json, tree.project_dir(args.project))


def _link(args, ctx):
    linked = link_repo(ctx.tree, args.project, ctx.cwd / args.path, config_home=ctx.config_home)
    if args.json:
        output.print_json(ctx.tree.root, linked=str(linked), **output.touched_json(ctx.tree, ctx.touched))
    else:
        print(linked)


def _edit(args, ctx):
    edit_project(ctx.tree, args.project, args.description)
    output.print_written(ctx, args.json, ctx.tree.project_dir(args.project) / PROJECT_FILE)


def _which(args, ctx):
    project = which_project(ctx.tree, ctx.cwd, config_home=ctx.config_home)
    if project is None:
        print("muspel: this folder is not linked to a project; run `muspel project link <project>`", file=sys.stderr)
        return 1
    print(project)
    return 0


def _list(args, ctx):
    rows = project_rows(ctx.tree, config_home=ctx.config_home)
    if args.json:
        output.print_json(ctx.tree.root, projects=rows)
    else:
        output.print_projects(rows)
