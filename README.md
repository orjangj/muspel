# muspel

*Toss in raw bugs and ideas, fuse the scattered pieces under heat, and keep only what converts.*

muspel keeps your work as markdown files, one issue per file, and builds ranked roadmaps from them. Each issue
note has a few lines of frontmatter: its type, status, three scores and a plan. The `muspel` command checks the
notes and writes the roadmaps, the history of closed work, and JSON for scripts and AI agents
([docs/json.md](docs/json.md)).

The notes are plain markdown in a folder you own, so they work with any editor and with git. muspel also ships as
a Claude Code plugin. With the plugin, Claude writes and scores issue notes, triages findings, plans a quarter and
writes reports of the work you finished.

muspel is opinionated. Field names, types, sections, scores and the folder layout are fixed, so the command and
the plugin always agree on what a realm looks like.

## Install

muspel needs Python 3.11 or later and `git` 2.7 or later, and installs no Python packages. It runs `git` to read a
checkout's remote for [links](#first-time-setup). The Claude Code skill uses the GitHub CLI, `gh`, to file issues.

```sh
uv tool install git+https://github.com/orjangj/muspel   # or: pipx install git+https://github.com/orjangj/muspel
muspel --version
```

For the Claude Code plugin, see [Claude Code plugin](#claude-code-plugin).

## First-time setup

Create a realm, the folder that holds your projects and their issues:

```sh
muspel realm init ~/notes
```

This writes `~/notes/muspel.toml`, an empty global `ROADMAP.md` and the reserved `shared` project, and records
`~/notes` as your realm in `~/.config/muspel/config.toml`, so `muspel` finds it from any folder.

You have one realm. On a new machine, clone your notes and point muspel at them with `muspel realm set ~/notes`.

With no realm found, every command stops with an error that lists what it tried. `muspel realm which` shows which
realm muspel uses in the current folder, and why.

Add a project for each product, service or area you plan work for:

```sh
muspel project add shop "Web shop" --repo ~/src/shop
muspel project add app "Phone app"
```

Project names use lowercase letters, digits, `_` and `-`. `--repo` links a folder to the project; you can also link
one later with `muspel project link <project> <path>`. Inside a linked folder, muspel knows the project, so
`muspel issue new bug "…"` needs no project name there.

What a link stores depends on the folder:

| Folder | Stored | Where |
|---|---|---|
| git checkout with a remote | `github.com/acme/shop` | the project's `PROJECT.md`, in the realm |
| git checkout with no remote, or a plain folder | the folder's path | your user config, on this machine only |

muspel reads the `origin` remote, or the only remote when there is no `origin`, and stores its host and path, so
SSH and HTTPS clones of a repo match. The host is taken as written: a remote through an SSH alias, such as
`git@github-work:acme/shop.git`, is stored as `github-work/acme/shop`, and `muspel forge` warns about it. Point
`origin` at the real host, or link the checkout by path. A host that serves only SSH is stored as its web host:
`git@ssh.bitbucket.org:acme/shop.git` is stored as `bitbucket.org/acme/shop`, the same as an HTTPS clone. A remote name, unlike a path, is
the same on every machine, so it can live in the realm and work for everyone who uses it. A folder with no remote
exists on one machine only, so its link stays on that machine. Once such a checkout gets a remote, run
`muspel project link` again: the link moves into the realm.

A linked repo files no issues upstream until you say where its issues go. Give the repo a `tracker` in the
project's `PROJECT.md`:

```yaml
repos:
  - url: github.com/acme/shop
    tracker: self                              # the repo's own GitHub issues
  - url: github.com/acme/shop-admin
    tracker: acme.atlassian.net/browse/SHOP    # a Jira project, or an issues repo like github.com/acme/issues
  - url: gitlab.com/acme/shop-tools            # no tracker: nothing is filed upstream
```

A repo without `tracker`, or with `tracker: none`, files nothing. Several repos may name the same tracker.
`muspel issue list --json` lists, in `file_to`, the GitHub trackers an issue can be filed to. A list such as
`repos: [github.com/acme/shop]` still works, with no tracker for any of its repos.

The default is `none` because filing publishes the issue: a forgotten line should file nothing rather than file to
the wrong place.

Some work for a project lands in a repo the project does not own, such as a shared library. List those repos under
`uses`:

```yaml
uses: [github.com/acme/common-lib]
```

An issue's `upstream` link may then point at an issue or pull request in `common-lib` without a warning from
`muspel forge`. A used repo is not linked to a checkout and is never a filing target.

The realm then looks like this:

```
~/notes/
  muspel.toml
  ROADMAP.md                    Now and Next across all projects
  projects/
    shop/
      PROJECT.md                description, repos and your own notes about the project
      ROADMAP.md                the project's Drafts, Now, Next and Backlog
      HISTORY.md                issues closed in the last year
      issues/*.md               the issue notes
    app/…
    shared/…                    issues with no project, or with several
```

## Issue notes

Create a note with `muspel issue new`. `-p` names the project; inside a linked checkout you can leave it out. The
command prints the path of the new file:

```sh
$ muspel issue new bug "Password reset link never expires" -p shop
/home/you/notes/projects/shop/issues/1-password-reset-link-never-expires.md
```

The type is `bug`, `feature` or `task`. You can give a subtype instead (`new`, `enhancement`, `maintenance`,
`investigation`), and muspel sets both. The note starts like this:

```markdown
---
id: 1
type: bug
subtype:
status: open
since: 2026-12-17
created: 2026-12-17
evidence: [assumed]
plan: backlog
parent:
upstream:
score:
---

# Password reset link never expires

## Symptom
…
```

| Field | Values | Meaning |
|---|---|---|
| `type` | `bug`, `feature`, `task`, `epic` | What kind of work it is; empty for a draft, see [Drafts](#drafts) |
| `subtype` | features: `new`, `enhancement`; tasks: `maintenance`, `investigation` | Optional |
| `status` | `open`, `done`, `wontfix` | Where the issue is in its life |
| `since` | `YYYY-MM-DD` | The day the issue entered its status. For a closed issue, the day it closed |
| `created` | `YYYY-MM-DD` | The day the note was written; never changes |
| `evidence` | `assumed`, `static`, `observed`, `reproduced` | Bugs only: how sure the bug is. List every kind the note has |
| `plan` | `now`, `next`, `backlog` | Which roadmap section the issue is in; a draft stays in `backlog` |
| `parent` | a path, like `3-login-rework.md` | The epic this issue belongs to; see [Epics](#epics) |
| `upstream` | an issue or pull request URL | Set once the issue is filed upstream: GitHub, Jira or any tracker. Notes written before the rename say `github`; it still reads, and `forge` warns until the key is renamed |
| `score` | the WSJF inputs | Empty until the issue is scored, and a draft until all are set; see [Priority](#priority) |

An issue in `projects/shop/` belongs to `shop` and needs no `projects` field. An issue in `projects/shared/` lists
the projects it affects: none, as `projects: []`, or two or more, as `projects: [shop, app]`. An issue for one
project belongs in that project's folder, and `muspel forge` says so.

An issue can belong to an epic, named in `parent`; see [Epics](#epics).

Change the frontmatter with commands rather than by hand. Each takes a reference such as `shop:14` or
`shop:now:1` (see [References](#references)) or the path of the note, and checks the result before it writes anything:

```sh
muspel issue edit shop:now:2 --score business_value=3 --score risk_reduction=8 --score job_size=2 --due 2027-01-10
muspel issue edit shop:now:2 --add-evidence observed --parent shop:epics:1
muspel issue edit shop:now:2 --github https://github.com/acme/shop/issues/12
muspel issue transfer shop:now:2 app       # move the note to another project
```

`--parent` takes an issue and writes the path relative to the note, which is easy to get wrong by hand.
`transfer` moves the note and rewrites every link to it and from it. Moving an issue into `shared` takes
`--projects shop,app`.

Three more commands change an issue's state:

```sh
muspel issue move shop:backlog:3 now                       # plan it for now
muspel issue close shop:now:1                              # done
muspel issue close shop:7 --wontfix                        # by number
muspel issue reopen projects/shop/issues/7-old-idea.md     # by path
```

`close` and `reopen` set `status`, and set `since` to today. `close` also adds an empty `## Outcome` section. Fill
it with one or two lines on what changed: the outcome is what [history](#history-and-reports) shows. For a
`wontfix`, write the reason in the note instead. `move` changes only `plan`, and refuses a closed issue.

The default sections come from the first of these that exists: the file given with `--template`, the linked
repo's `.github/ISSUE_TEMPLATE/`, the `[templates]` table in `muspel.toml`, or muspel's built-in sections.

## Priority

muspel ranks each roadmap section by a priority, higher first. It uses Weighted Shortest Job First (WSJF), which
has four inputs. You score three of them, each 1, 2, 3, 5, 8, 13 or 20: business value, risk reduction and job
size. The fourth, time criticality, comes from the due date. muspel computes the priority to one decimal:

```
priority = (business_value + time_criticality + risk_reduction) / job_size
```

The top is the cost of delay: what waiting costs. Dividing by the size puts quick, valuable work first. A serious
bug with a quick fix, due in two weeks (value 3, time 5, risk 8, size 2) gets 16 / 2 = 8.0. A month-long feature
with no deadline (value 5, time 1, risk 1, size 8) gets 7 / 8 = 0.9. Among equal priorities, a blocker comes before
the issues that wait for it, then the higher time criticality, then the older note. The priority runs from 0.2 to
48; most issues land between 0.5 and 8.

Time criticality follows from the days left to the issue's due date, worked out each time muspel ranks:

| Days left | Time criticality |
|---|---|
| No due date, or more than 90 | 1 |
| 30 to 90 | 3 |
| 7 to 29 | 5 |
| Fewer than 7, or overdue | 8 |

An issue without a due date of its own takes its epic's, and with both, the earlier one. So an epic due on
2027-02-01 lifts every open child as the date comes closer: to 3 on 2026-11-03, to 5 on 2027-01-03 and to 8 on
2027-01-26. Set the date with `muspel issue new|edit --due`. The list commands show it as days left (`+12d`, `0d`,
`-3d`); notes, JSON and roadmaps keep the date.

Urgency comes from dates only because a stored number goes stale while the date it stood for comes closer. A
`time_criticality` left in a note's score is not read; `muspel forge` warns when it differs from the one the date
gives.

WSJF is an established model, and close to the one muspel used before: impact became business value, risk became
risk reduction and complexity became job size. Time criticality is new.

WSJF is the one scoring model. muspel's ranking features, such as the tiebreak and priority inheritance, are built
around its inputs, and a second model would have to be kept in step with each of them.

`muspel issue new` and `issue edit` take `--score`. It accepts only the four WSJF inputs, and only values on their
scale. The priority sorts a section; it does not move issues between sections. You decide what goes in Now and Next.

The inputs sit together in the note, as a block under `score:`.
[skills/muspel/scoring.md](skills/muspel/scoring.md) gives the anchors for each input.

## Daily use

After editing notes, forge the roadmaps. `forge` checks the notes first, then rewrites each `ROADMAP.md` and
`HISTORY.md`:

```sh
$ muspel forge
update projects/shop/ROADMAP.md
update ROADMAP.md
4 issues, 0 errors, 1 warnings
```

A warning, such as an issue without a `## Done when`, does not stop `forge`; the last line counts them. An error does: a note with
a broken field, such as `type: story`, makes `forge` list the errors, write nothing and exit with 1. Fix the note
and run it again. This keeps a broken note from reaching the roadmaps.

`muspel forge --check` changes nothing. It lists every error and warning, and exits with 1 on an error or when a
generated file is out of date:

```sh
$ muspel forge --check
projects/shop/issues/2-upgrade-the-database-driver.md: warning: no `## Done when`: say what is true when it is done
4 issues, 0 errors, 1 warnings
```

`--strict` treats warnings as errors, for CI.

The checks also warn about a link in an issue, todo or epic to a `.md` file in the realm that does not exist, such
as a note that was deleted or renamed. Links in code, URLs and links that leave the realm are not checked. A folder
in `projects/` without a `PROJECT.md` is not a project: muspel skips its notes and warns about it.

After the files it rewrote, `forge` prints the rank changes in each project roadmap:

```sh
$ muspel forge
update projects/shop/ROADMAP.md
update ROADMAP.md
shop: "Upgrade the database driver" next:1 -> now:2
shop: "Password reset link never expires" new -> now:1
shop: "Drop the legacy cart" backlog:4 -> done
4 issues, 0 errors, 0 warnings
```

A row is listed when it is new, when it left (done, won't fix, or removed), when it changed section, or when it
changed order against the rows around it. A row pushed down one place because another row arrived above it is
not listed. `--json` gives the same as data.

`ROADMAP.md` and `HISTORY.md` are fully generated. Text about a project, such as its decisions or where its
analyses live, goes in its `PROJECT.md`, which muspel only reads. A hand edit to a generated file is lost at the
next `forge`; with the Claude Code plugin, Claude is told so right after the edit.

A project roadmap ranks its open issues in each section. Issues in `shared` that name the project appear there
too:

```markdown
## Now

| # | ID | Issue | Type | Evidence | P | Parent | Upstream | Blocked by |
|---|---|---|---|---|---|---|---|---|
| 1 | shop:1 | [Password reset link never expires](issues/1-password-reset-link-never-expires.md) | bug | static, observed | 8 |  |  |  |
| 2 | shop:2 | [Upgrade the database driver](issues/2-upgrade-the-database-driver.md) | task |  | 3 |  |  |  |
```

An issue without a type or a full score is not ranked here: it is a draft, listed under Drafts (see below).

An issue can wait for other work. `blocked_by` lists notes (issues or todos, as paths relative to the note) or
URLs, and the issue is blocked while any of them is open:

```sh
muspel issue new task "Retire the old importer" -p shop --blocked-by shop:now:2
muspel issue edit shop:next:1 --add-blocked-by https://github.com/acme/shop/pull/12
```

A blocked issue keeps its place in its section by priority, and the Blocked by column names what it waits for. `muspel issue list`, `todo list` and `epic list --children` show `blocked` as its status, and
`--status blocked` lists only those. The note itself keeps `status: open`: blocked is worked out from `blocked_by`
each time, so it clears by itself when the blocker closes.

A blocker ranks at the priority of the most urgent open issue that waits for it, directly or through a chain, the
way priority inheritance works in a real-time scheduler. Say `Upgrade the driver` has priority 1.5 and
`Retire the old importer`, priority 6, waits for it: the driver upgrade ranks as 6 in its section, and its P cell
reads `1.5 (6 from shop:4)`. Among equal priorities, a blocker ranks before the issues that wait for it, so the
roadmap reads in the order the work can be done. `muspel issue list` ranks the same way, and `--json` gives
`effective_priority` and `raised_by`.

Only a waiter planned in the same section or an earlier one raises its blocker, so work planned for later does not
reorder the work planned now. muspel never moves a note to another section: `muspel forge` warns when a blocker is
planned later than the issue that waits for it, and reports a cycle in `blocked_by` as an error.

Closing a note prints the issues and todos it unblocks:

```sh
$ muspel issue close shop:now:2
/home/you/notes/projects/shop/issues/2-upgrade-the-database-driver.md
shop: "Retire the old importer" unblocked
```

A note is listed only when the closed note was its last open blocker. A URL counts as open until
`muspel forge --fetch` reads it as closed; see [Linked issues and pull requests](#linked-issues-and-pull-requests).
`muspel forge` warns when an issue in Now waits for an issue planned for Next or Backlog. The global `ROADMAP.md` ranks Now and Next across all projects, with a Projects column, and
counts each project's open issues.

## Todos

A todo is work that needs doing but does not need a rank: reviewing a pull request, sending questions and
recording the answers, deleting a draft once a PR merges. Todos are never scored, planned or filed upstream. They
live in `projects/<project>/todos/`, next to `issues/`.

```sh
muspel todo new "Review PR 17" -p shop --due 2026-12-20 --parent shop:now:1
muspel todo new "Delete the first-PR drafts" -p shop --blocked-by https://github.com/acme/shop/pull/1
muspel todo list
muspel todo close shop:todos:1
```

```markdown
---
status: open             # open | done | wontfix
since: 2026-12-18        # date the todo entered its status
created: 2026-12-18
due: 2026-12-20          # optional
parent: ../issues/login-rework.md            # optional; the issue it serves
blocked_by: [other-todo.md, https://github.com/acme/shop/pull/1]   # optional
---

# Review PR 17
```

A todo is blocked while any note in `blocked_by` is open. A URL counts as open until `muspel forge --fetch` reads it
as closed. The roadmaps list open todos under Todos, after the issues: unblocked todos first, by
due date, then undated ones, then blocked ones with what they wait for.

The rule of thumb: if a task would score the same as the issue it serves, or its whole value is that issue's
value, it is a todo. If it produces something people outside the team track, it is an issue.

## Drafts

A draft is an idea, a finding or an unknown that nobody has judged yet. Writing one takes a title and a few
lines, and no decisions: no type, no section, no scores. It waits in the backlog until you triage it, and then
becomes a ranked issue or an epic, or is merged or dropped.

```sh
muspel draft new "Session timeout is never logged" -p api
muspel issue new "Session timeout is never logged" -p api    # the same: an issue with no type is a draft
```

A draft is an issue like any other, in `issues/`, with `status: open` and `plan: backlog`. muspel never stores
"draft": an open issue is one while it has no `type`, or while any score input its type takes is unset. A task
written with `--score business_value=3` and nothing else is a draft that lacks `risk_reduction` and `job_size`.
An epic is a draft until it has `business_value` and `risk_reduction`.

Say you are fixing a login bug in `api` and notice that the session timeout is never logged. You write a draft
and keep working on the login bug. At the next triage you decide it is a bug worth fixing soon, and convert it:

```sh
muspel draft convert api:7 bug --plan next --score business_value=3 --score risk_reduction=5 --score job_size=2
```

The note stays where it is and keeps its id, text and links; it gains a type, a score and a plan, and from then
on it is ranked in Next. `muspel issue edit api:7 --type bug --score …` does the same, step by step: the issue is
ranked once the last missing field is set. An idea that needs several issues becomes an epic instead:
`muspel draft convert api:8 epic`. One that an existing note already covers is merged into it with
`muspel draft merge api:9 --into api:4`; one that is not worth doing is deleted.

A draft stays in the backlog. Planning it in Now or Next is an error until it is ranked, because there is no
priority to place it by: `muspel issue move api:7 now` on a draft says what it still lacks. The same holds the
other way: clearing a score input of an issue in Now or Next is refused, since it would make a draft there. Move
the issue to the backlog first, then clear the input.

Drafts come first in a project roadmap, with their count in the heading, so a growing pile is hard to miss. The
Missing column says what each one lacks:

```markdown
## Drafts (2)

| # | ID | Draft | Type | Missing | Created |
|---|---|---|---|---|---|
| 1 | api:7 | [Session timeout is never logged](issues/7-session-timeout-is-never-logged.md) |  | type, score | 2026-12-17 |
| 2 | api:8 | [Rotate the signing keys](issues/8-rotate-the-signing-keys.md) | task | job_size | 2026-12-18 |
```

Drafts are not ranked; they keep the order they were written in. `muspel issue list` shows `draft` as their status
and `--status draft` lists only them. The global `ROADMAP.md` and `muspel project list` count each project's
drafts apart from its backlog, and the session-start hook names the count. `muspel forge` warns about an issue or
todo that waits for a draft, because the draft has to be ranked first.

## Epics

An epic groups the issues and todos that serve one goal, such as "Login rework" or "Release 1.0". Its progress is
how many of its children are closed. An epic is an issue of type `epic`, in `projects/<project>/issues/` with the
other issues, and a due date is optional.

```sh
muspel epic new "Login rework" -p shop --due 2027-01-31 --score business_value=8 --score risk_reduction=3
muspel issue new task "Hash passwords" -p shop --parent shop:epics:1
muspel todo new "Review the login plan" -p shop --parent shop:epics:1
muspel epic list --children                # each epic with its open issues and todos below it
muspel issue list --parent shop:epics:1    # one epic's issues, in the issue table
```

```markdown
---
id: 3
type: epic
subtype:
projects: []
status: open             # open | done | wontfix
since: 2026-12-18
created: 2026-12-18
evidence: []
plan:
due: 2027-01-31          # optional
parent:
blocked_by: []
upstream:
score:
  business_value: 8
  risk_reduction: 3
---

# Login rework
```

Every issue has the same keys in the same order, epics included. A key that does not apply to a type stays empty:
an epic has no subtype, evidence, plan, parent or blockers.

An epic has no job size, because it is never worked as one piece. Its priority is its cost of delay: business
value, plus time criticality from its due date, plus risk reduction. "Login rework" above, with 30 to 90 days left to its due date, scores
8 + 3 + 3 = 14. The epic's score ranks it among epics only. Its children are scored on their own, so a small issue
under an important epic does not jump ahead of a larger, more valuable one elsewhere. Only the due date passes down.

The roadmaps list open epics under Epics, after Backlog, by priority, then by due date, then by title. An epic
without its score is a draft, listed under Drafts until it is scored. A Done column shows progress, such as `1/3`. `muspel history` groups closed issues by epic. Closing an epic lists the
children still open, and closes it anyway.

An issue's `parent` is always an epic. A todo's `parent` is an epic, or the one issue it serves.

Older realms used an issue as the epic. `muspel forge` warns about each issue whose parent is an issue, and
`muspel epic from-issue <issue>` turns that issue into an epic in place: its type becomes `epic`, and its subtype,
evidence, plan, blockers and scores are cleared. The file stays where it is, so its children and the links to it
need no change. Move any work of the issue's own into a new issue under the epic first.

## Linked issues and pull requests

`muspel forge --fetch` first reads the state of every URL that an open note links to, in `blocked_by` or
`upstream`, and reports what changed since the last fetch. Then it forges as usual, so a note whose last blocker
closed moves up in the roadmap:

```sh
$ muspel forge --fetch
2 links read
https://github.com/acme/shop/pull/12: closed
shop: "Retire the old importer" unblocked
update projects/shop/ROADMAP.md
shop: "Retire the old importer" next:2 -> next:1
```

muspel reads each tracker through its own command-line tool, which must be installed and signed in. Nothing is
written upstream.

| Tracker | URL | Tool | Closed when |
|---|---|---|---|
| GitHub | `https://github.com/<owner>/<repo>/issues/<n>` or `/pull/<n>` | `gh` | the issue or pull request is closed or merged |
| Jira Cloud | `https://<site>.atlassian.net/browse/<KEY-n>` | `twg` | the status is in the Done category |
| Bitbucket Cloud | `https://bitbucket.org/<workspace>/<repo>/pull-requests/<n>` | `twg` (after `twg setup bitbucket`) | the pull request is merged, declined or superseded |

A URL muspel cannot read is listed as unknown, with the reason, and keeps counting as open. A Jira link works
only for the site `twg` is signed in to.

The states are kept in `.cache/upstream.json` in the realm. `forge` without `--fetch` and the roadmaps read
that cache and never go online, so the hooks stay fast and work offline. The folder holds its own `.gitignore`, so git ignores it wherever the realm lives. When a tool is
missing or fails, the last state read stays in the cache.

Fetching changes no note. A closed blocker stays in `blocked_by` as a record of what the note waited for; it no
longer blocks. An issue whose `upstream` link is closed is reported, and you close it with `muspel issue close`.

## Commands

Commands for the whole realm stay at the top level. The rest are grouped by what they act on: `muspel realm …`,
`muspel project …`, `muspel issue …` and `muspel todo …`.

| Command | Does |
|---|---|
| `muspel realm init <path>` | Creates a realm and makes it your realm |
| `muspel realm set <path>` | Makes an existing realm your realm, such as a clone of your notes on a new machine |
| `muspel realm which` | Prints the realm used here and the rule that chose it; exits with 1 when there is none |
| `muspel forge [--check \| --fetch] [--prune] [--strict] [--json]` | Checks the notes, numbers notes written by hand, writes the roadmaps and `HISTORY.md` files, and prints the rank changes. An error stops it before it writes. `--check` changes nothing and lists every finding; `--prune` also deletes closed notes past the retention period and lists the notes that link to them; `--strict` treats warnings as errors; `--fetch` first reads the state of linked issues and pull requests |
| `muspel history [-p P] [--since] [--until] [--wontfix] [--json]` | Lists closed issues |
| `muspel project add <name> <description> [--repo PATH]` | Adds a project |
| `muspel project edit <name> --description <text>` | Changes a project's description; its repos stay |
| `muspel project link <name> [path]` | Links a checkout or folder to a project |
| `muspel project which` | Prints the project of the current folder; exits with 1 when it is not linked |
| `muspel project list [--json]` | Lists projects with their open-issue counts |
| `muspel list [-p P] [--status\|--all] [--sort KEY] [--type T]… [--json]` | Lists open epics, issues and todos in one table, epics first, then issues by section and priority, then todos. PLAN/DUE shows an issue's plan or a due date. `--sort priority\|due\|created\|title` sorts across projects and kinds instead; the issue, todo and epic lists take the same `--sort`. `--type` keeps only issues of that type or subtype |
| `muspel issue new [type] <title> [-p P] [--blocked-by NOTE\|URL]… [--score NAME=VALUE]…` | Writes a new note; without a type or a full score it is a draft |
| `muspel draft new <title> [-p P]` | Writes a draft: an issue with no type or score, to triage later |
| `muspel draft list [-p P] [--json]` / `show [--path] <draft>…` | Lists drafts in the order written, with what each lacks / prints them |
| `muspel draft convert <draft> <type> [--plan] [--score NAME=VALUE]… [--due] [--json]` | Gives a draft its type or subtype, or makes it an epic with `epic`, in place; with a full score it is ranked |
| `muspel draft edit <draft> --title` / `delete` / `merge <draft> --into <note>` | Retitles, deletes or merges a draft; it can merge into a note of any kind |
| `muspel issue show [--path] <issue>…` | Prints notes |
| `muspel issue list [-p P] [--plan] [--status\|--all] [--sort KEY] [--parent EPIC] [--type T]… [--paths] [--json]` | Lists open issues as a table; on a terminal, long titles are cut to fit. `--all` adds done and wontfix issues, `--status` picks one status, `--parent` keeps an epic's issues, `--type bug` (or `feature`, `task`, a subtype; repeatable) keeps one type, `--paths` adds each note's path |
| `muspel issue search <text> [--json]` | Finds issues by title or body |
| `muspel issue edit <issue> [options]` | Changes frontmatter fields, including `--blocked-by` and `--add-blocked-by`. `--title` sets the heading and renames the file to match, rewriting links to it; `--keep-name` keeps the file name |
| `muspel issue close\|reopen\|move\|transfer <issue> …` | Changes state, section or project |
| `muspel issue\|todo\|epic delete <note> [--json]` | Deletes a note that nothing in the realm links to or names in `parent` or `blocked_by`; otherwise lists what does |
| `muspel issue\|todo\|epic merge <note> --into <other> [--json]` | Appends the note's text to another of the same kind under `## Merged from`, repoints links, `parent` and `blocked_by` to it, and deletes the note |
| `muspel todo new <title> [-p P] [--due] [--parent] [--blocked-by]…` | Writes a new todo note |
| `muspel todo show [--path] <todo>…` | Prints todo notes |
| `muspel todo list [-p P] [--status\|--all] [--sort KEY] [--parent EPIC] [--json]` | Lists open todos by due date, with whether each is blocked. `--all` adds closed ones, `--parent` keeps an epic's todos |
| `muspel todo edit <todo> [--due] [--parent] [--blocked-by] [--add-blocked-by] [--title]` | Changes due date, parent, blockers or title |
| `muspel todo close\|reopen <todo> [--wontfix]` | Changes state |
| `muspel epic new <title> [-p P] [--due] [--score NAME=VALUE]…` | Writes a new epic note; its score takes `business_value` and `risk_reduction` |
| `muspel epic show [--path] <epic>…` | Prints epic notes |
| `muspel epic list [-p P] [--status\|--all] [--sort KEY] [--children] [--json]` | Lists open epics by priority, then due date, with their progress. `--all` adds closed ones, `--children` lists each epic's issues and todos below it |
| `muspel epic edit <epic> [--due] [--score NAME=VALUE]… [--title]` | Changes the due date, score or title |
| `muspel epic close\|reopen <epic> [--wontfix]` | Changes state; closing lists the children still open |
| `muspel epic from-issue <issue> [--json]` | Turns an issue used as an epic into an epic |

`muspel <command> --help` shows every option.

When the realm sits inside a larger git repository, commit only the files a command changed. `forge`,
`issue transfer`, `epic from-issue`, `delete`, `merge` and `edit --title` take `--json` and list them as absolute paths, in `written` and `removed`,
ready to name after `git commit --`:

```sh
$ muspel issue transfer web:4 shop --json
{
  "version": 5,
  "realm": "/home/you/notes",
  "path": "/home/you/notes/projects/shop/issues/7-oauth.md",
  "written": ["/home/you/notes/projects/shop/issues/7-oauth.md", "/home/you/notes/projects/shop/issues/3-login-rework.md"],
  "removed": ["/home/you/notes/projects/web/issues/4-oauth.md"]
}
```

## References

Every issue, todo and epic has a number, unique within its project. `shop:14` is note 14 of the shop project,
whatever kind it is. The number is the note's `id`, its file name starts with it (`14-password-reset-link.md`),
and lists and roadmaps show the reference in their ID column. It never changes, so use it to point at a note in a
chat, a message or a commit.

muspel gives a new note the project's next number. The counter is `next_id` in the project's `PROJECT.md`, so a
number stays taken after its note is deleted. A note moved to another project with `muspel issue transfer` gets a
new number there.

A note written by hand has no number yet, and `muspel forge --check` warns about it. The next `muspel forge` gives it one,
in the order such notes were created, starts its file name with it and repoints the links to it:

```sh
$ muspel forge
numbered shop:15 projects/shop/issues/retry-failed-payments.md -> 15-retry-failed-payments.md
update projects/shop/ROADMAP.md
```

Links to the note from files outside the realm are not followed, so number a note before you link to it from
elsewhere.

Roadmap rows also have a rank reference. `shop:now:1` is row 1 of Now in the shop roadmap; `now:2` is row 2 of Now
in the global roadmap. `shop:todos:1` and `todos:1` point at rows of the Todos tables the same way, and
`shop:epics:1` and `epics:1` at rows of the Epics tables.

```sh
muspel issue show shop:14              # prints the note
muspel issue show shop:now:1           # the note in row 1 of Now
muspel issue show --path now:2         # prints only its path
```

A rank reads the roadmap as last generated. When scores change, ranks move, so a rank is for the conversation at
hand. Use the number anywhere it has to last, and link to the note's file in notes.

Two sessions that create notes in one project at the same time can take the same number. `muspel forge` warns
about a number used twice; renumber one of the notes by hand, or remove its `id` and run `muspel forge`.

## History and reports

`muspel history` lists closed issues, newest first, grouped by project and then by epic:

```sh
$ muspel history --since 2026-10-01 --until 2026-12-31
# History

2026-10-01 to 2026-12-31. 1 done: 1 feature.

## shop

- 2026-11-20 [Export orders as CSV](projects/shop/issues/5-export-orders-as-csv.md)
  Shop owners can download a month of orders as CSV; shipped in 2.3.0.
```

The output is markdown, so it pastes into a document or a chat. Name a project to see only its work, including the
`shared` issues that name it (`-p shop`). `--wontfix` adds issues closed as `wontfix`, and `--json` gives the same data for scripts.

`history` reads the notes themselves, so it reaches back as far as the notes exist. Each project's `HISTORY.md` is
the same output for the last `retention_days`.

With the Claude Code plugin, ask "what did I finish last quarter?" or "write a status report".
Claude turns the period into dates, reads `muspel history --json` and `muspel issue list --json`, and writes the report
from the outcomes.

## Configuration

`muspel.toml` holds the only settings:

```toml
[history]
retention_days = 365   # closed issues older than this leave HISTORY.md
on_expiry = "drop"     # "drop": the note stays; "delete": `muspel forge` also deletes it

[findings]
capture = "always"     # "always" | "ask" | "off"

[templates]            # optional; paths relative to muspel.toml
bug = "templates/bug.md"
```

`[findings] capture` decides what an AI agent does with findings: the defects, risks and open questions that come
up while it works on anything, not only while planning. A finding mentioned only in a chat is lost when the chat
ends, and that is the problem muspel was made for.

| Value | What the agent does |
|---|---|
| `always` (default) | Before its turn ends, it writes each finding to an issue note, and each decision to the note it concerns, then says where |
| `ask` | At the end of the turn, it lists the findings not yet in a note and offers to write them |
| `off` | Nothing; findings are written down only when you ask |

With `on_expiry = "drop"`, an expired note stays until you run `muspel forge --prune`, and `history` can still
report on it. `muspel forge --check` lists expired notes as warnings, and `muspel forge --check --prune` lists
what `--prune` would delete, with the notes that link to each, without deleting anything.

The realm has its own `muspel.toml`, committed with it. Where your realm is, is per machine, in
`~/.config/muspel/config.toml` (or under `$XDG_CONFIG_HOME`). The `muspel realm` commands write it; you can also
edit it by hand:

```toml
realm = "~/notes"

# folders with no remote, linked to a project with `muspel project link`
[links]
"~/scratch/prototype" = { realm = "~/notes", project = "app" }
```

muspel finds the realm in this order, and uses the first match:

1. `--realm <path>`
2. the `MUSPEL_REALM` environment variable
3. a `muspel.toml` in the working directory or a folder above it
4. your realm, `realm` in the user config

Step 3 lets a repo carry a realm of its own, such as one a team shares, next to your personal one: inside that
repo, muspel uses the repo's realm. A config written by an older muspel, with a list of `realms` and a `default`,
still reads: its default, or else its first realm, is your realm.

## Claude Code plugin

The repo is also a Claude Code plugin. It holds the `muspel` skill, which teaches Claude the note format and the
workflows, and two hooks. Install the command first; the plugin calls it. Then add the plugin:

```sh
claude plugin marketplace add orjangj/muspel
claude plugin install muspel@muspel
```

The skill covers writing notes, scoring, triaging review findings, resolving references, planning, closing,
filing on GitHub and reports. Claude scores the issues itself, and asks you
only about inputs it cannot place. It never files an issue on GitHub without your approval: it shows you the repo, title and body
and waits for your yes.

That rule is an instruction in the skill, so it is a safety net, not a guarantee: muspel does not stop a
`gh issue create` that Claude runs anyway. What does stop it is Claude Code's permission settings. Leave
`gh issue create` and `gh api` out of your allowed commands, and Claude Code asks you before each one.

The hooks connect every session to your realm, whichever repo you start Claude in:

- When a session starts, `muspel hook session-start` tells Claude where the realm is and which project the
  current repo belongs to, lists that project's Now, and adds the [findings](#configuration) rule. In a repo
  that is not linked, Claude gets the realm and the rule only.
- After each edit, `muspel hook post-edit` checks the note that changed and shows Claude any error. An edit
  inside a generated block or `HISTORY.md` is reported too, since `forge` would overwrite it.
- Before Claude stops, `muspel hook stop` checks whether the roadmaps are out of date. If they are, Claude runs
  `muspel forge` and tells you the rank changes it prints.

The hooks do nothing outside a muspel realm, and nothing when the `muspel` command is not installed.

## Development

```sh
python -m unittest   # tests; need git, no Python packages
make check           # everything CI checks, before a push
make fmt             # fix lint findings and formatting in place
make lint test       # only some checks: lint, plugin, test, smoke
```

The Makefile needs uv, and npx for `make plugin`. It uses the ruff and Claude Code versions CI uses; ruff's settings
are in `pyproject.toml`. `make test` runs the tests on the system's `python3`. To run them on other
versions, name them: `make test PYTHONS="3.11 3.14"`, after `uv python install 3.11 3.14`. CI names each version it
tests this way. `make smoke` builds muspel from the
checkout and drives it through a realm and user config in a temporary folder, so your own realm is not touched.

CI calls the same targets on every push and pull request, and runs the tests on Python 3.11 to 3.14 on Linux. The tests run on macOS (Python 3.14) once a week and on demand,
since hosted macOS runners can keep a job waiting for an hour.

## Name

In Norse myth, Muspelheim is the realm of fire. Its sparks met the ice of Niflheim in the void Ginnungagap, and the
world took shape there. muspel does the same for work: raw ideas, bugs and features go in, and come out scored,
ranked and planned.

The myth is where muspel started, not a vocabulary to learn. The notes have plain names: drafts, issues, epics
and todos. Two words keep the theme where they still say what they mean: a `realm` holds your projects, and `forge` puts
the notes to the test and makes the roadmaps from them before anything is filed upstream.

## License

Copyright 2026 Ørjan Gjengedal. Licensed under the [Apache License, Version 2.0](LICENSE).
