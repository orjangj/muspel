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

## What muspel is for

muspel is a local issue tracker for work that spans several projects and repos. It is built for four things:

- **Track and triage across projects.** Bugs, features and tasks from every project live in one place, scored
  and ranked into a roadmap for each project and a global roadmap across them all.
- **Capture findings without losing focus.** A finding or idea that comes up during other work becomes a draft
  in one command, and you go back to what you were doing. Drafts wait for triage.
- **Work an issue out before it goes upstream.** Collect the [evidence](#evidence-and-references), write the symptom, steps and scope, and
  decide later whether the issue belongs on the project's tracker. Ideas that don't pan out and bugs that stay
  unconfirmed stay local. A filed issue links to its upstream issue or pull request; see
  [Linked issues and pull requests](#linked-issues-and-pull-requests) for the trackers muspel reads.
- **Change impact analysis.** Declare the [boundaries](#boundaries) your projects share, such as a library's API,
  a protocol or a screen, and who provides and consumes each. Before you choose how to change one side, muspel
  lists everyone the change reaches, so each gets a check, a follow-up issue or a message.

When the work is done, the closed notes become the history you can report from. muspel runs locally, for one
developer: the realm is a folder of markdown files on your own machine.

The Claude Code plugin lets you work on the notes with Claude. Claude writes and scores notes, captures and
triages findings, checks what a change reaches before you choose a fix, and helps with planning and writing
reports, always through the `muspel` command, so the notes
stay consistent. [muspel.nvim](https://github.com/orjangj/muspel.nvim) shows the same lists in Neovim.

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
`~/notes` as your realm in `~/.config/muspel/config.toml`, so `muspel` finds it from any folder. The folder must be
new or empty.

The realm keeps snapshots of every change, so a note's earlier text can be found again. `realm init` makes the
realm a git repo and takes the first snapshot. The snapshots are commits by your git identity, or by
`muspel <muspel@localhost>` when git has none. The snapshots stay on this machine: muspel never pushes, and it does
not sync a realm with a remote. To write a realm without snapshots, pass `--no-snapshots`; running `muspel realm init` on it later
starts them.

Your notes may already be a git repo. `realm init` takes it over only when the realm is the top folder of the repo,
holds a `muspel.toml` and has no uncommitted changes, and only with `--adopt`. It prints the repo's branch, remotes
and number of commits first. A folder that is not empty and holds no `muspel.toml`, such as a code checkout, is
refused even with `--adopt`, and so is a realm inside a bigger repo.

You have one realm. To use notes you already have, point muspel at them with `muspel realm set ~/notes`.

With no realm found, every command stops with an error that lists what it tried. `muspel realm which` shows which
realm muspel uses in the current folder, and why.

## Snapshots

In a realm with snapshots, muspel commits every change as it happens. You never commit the notes yourself.

- Each command that writes commits the files it wrote, and only those. The message names the command and the
  notes, such as `issue close: api:12`, and the body holds the command line.
- With the [Claude Code plugin](#claude-code-plugin), the files Claude edits by hand during one turn become one
  snapshot when the turn ends.
- `muspel forge` commits edits made outside muspel, such as in your editor, as `edit outside muspel`, then the
  roadmaps it wrote as `forge`. `forge -m "<why>"` puts the reason in their body.

For example, Claude edits `api:12` and `api:14` by hand, runs `muspel issue close api:12`, and ends its turn. The
realm gets two snapshots: `issue close: api:12`, then `edit: api:14`. The text of `api:12` that Claude wrote went
into the first one, with the close.

A snapshot holds one piece of work, so the earlier text of one note can be brought back without touching
another. Several Claude sessions can work in the realm at once: each turn's snapshot holds that session's files,
and each carries a `Session:` trailer. When two sessions commit at the same moment, the later one is rebuilt on
top of the earlier one, so neither loses the other's change.

A file you staged with `git add` is left alone: muspel commits through an index of its own. A snapshot that
fails, such as on a detached HEAD, is a warning; the command's own work is done.

muspel's own commits never squash or amend; they stay small. Each adds less than a tenth of a second to a command.

### Log

`muspel log` lists the realm's snapshots, newest first; `-p api` keeps those that touched project api, and
`--since 2026-12-01` those from that date on. `muspel issue log api:12` lists those that touched one note. It
follows the note through a new title, a transfer to another project, and notes merged into it.

Snapshots stay small, so the log folds a run of them: consecutive snapshots with the same subject by the same
session, each less than 15 minutes after the one before, show as one line. An agent that changes the plan of
`api:12` at 10:02, 10:05 and 10:11 shows as:

```text
4be635f  2026-12-28 10:02-10:11  issue edit: api:12  (3 snapshots)
```

The `forge` that follows a change goes into the same line: the session that edits a note and then runs `forge`
shows one line, `issue edit: api:12 + forge`, not two.

`--all` shows each snapshot. The id at the start of a line is that of its newest snapshot, and `issue show --at`
and `issue restore --at` take it.

`muspel issue diff api:12` shows the note's last change; `--since <when>` shows every change from that snapshot
or date to the note as it is now, edits not yet in a snapshot included.

### Earlier text

`muspel issue show api:12 --at <when>` prints a note as a snapshot held it. `<when>` is a snapshot id, or a prefix
of one, or a date: `--at 2026-12-28` takes the last snapshot of that day. A note deleted or transferred since is
found by the reference it has now, or had when it went.

`muspel issue restore api:12 --at <when>` writes that text back:

- For a note that exists, only the body comes back. The frontmatter stays as it is now, so a restore never
  reopens or closes a note or changes its scores; use `issue reopen` and `issue close` for that.
- A deleted note comes back whole, under its old path and reference, with its evidence folders. Without `--at`
  it comes from the last snapshot that held it.
- A merged note is refused: its text already lives in the note it was merged into, and the refusal names that
  note.

A restore is a command like any other, so it takes a snapshot of its own, `issue restore: api:12`, with a
`Restored-from:` trailer naming the snapshot it came from. On a realm without snapshots, both commands stop with
exit 2.

Add a project for each product, service or area you plan work for:

```sh
muspel project add shop "Web shop" --repo ~/src/shop
muspel project add app "Phone app"
```

Project names use lowercase letters, digits, `_` and `-`. `--repo` links a folder to the project; you can also link
one later with `muspel project link <project> <path>`. Inside a linked folder, muspel knows the project, so
`muspel issue new "…" --type bug` needs no project name there.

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

Some work for a project lands in a repo the project does not own, such as a shared library. List those repos under
`uses`:

```yaml
uses: [github.com/acme/common-lib]
```

An issue's `upstream` link may then point at an issue or pull request in `common-lib` without a warning from
`muspel forge`. A used repo is not linked to a checkout.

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
      participants/*.md         the project's own participants (see Boundaries)
      evidence/                 logs, traces and analyses behind the notes (see Evidence and references)
      references/               datasheets, specs and other documents the notes rely on
    app/…
    shared/
      issues/*.md               issues with no project, or with several
      boundaries/*.md           what projects and participants share (see Boundaries)
      participants/*.md         participants shared across projects
      references/               documents several projects rely on
```

## Issue notes

Create a note with `muspel issue new`. `-p` names the project; inside a linked checkout you can leave it out. The
command prints the path of the new file:

```sh
$ muspel issue new "Password reset link never expires" --type bug --evidence static -p shop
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
evidence: [static]
plan: backlog
parent:
upstream: []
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
| `evidence` | `static`, `observed`, `reproduced` | Bugs only: how sure the bug is. List every kind the note has. A bug needs at least one; a hypothesis is a draft |
| `plan` | `now`, `next`, `backlog` | Which roadmap section the issue is in; a draft stays in `backlog` |
| `parent` | a ref, like `shop:3` | The epic this issue belongs to; see [Epics](#epics) |
| `blocked_by` | a list of refs and URLs, like `[shop:2, https://github.com/acme/shop/pull/12]` | The work this issue waits for; see [Daily use](#daily-use) |
| `upstream` | a list of issue and pull request URLs | The issues and pull requests upstream that track the work: GitHub, Jira or any tracker. A note written with one URL, as before this was a list, still reads, and `forge` rewrites it as a list |
| `score` | the WSJF inputs | Empty until the issue is scored, and a draft until all are set; see [Priority](#priority) |

An issue in `projects/shop/` belongs to `shop` and needs no `projects` field. An issue in `projects/shared/` lists
the projects it affects: none, as `projects: []`, or two or more, as `projects: [shop, app]`. An issue for one
project belongs in that project's folder, and `muspel forge` says so.

An issue can belong to an epic, named in `parent`; see [Epics](#epics).

Change the frontmatter with commands rather than by hand. Each takes a reference such as `shop:14` or
`shop:now:1` (see [References](#references)) or the path of the note, and checks the result before it writes anything:

```sh
muspel issue edit shop:now:2 --score business_value=3 --score risk_reduction=8 --score job_size=2 --due 2027-01-10
muspel issue edit shop:now:2 --append --evidence observed --parent shop:epics:1
muspel issue edit shop:now:2 --upstream https://github.com/acme/shop/issues/12
muspel issue edit shop:now:2 --append --upstream https://github.com/acme/shop/pull/15
muspel issue transfer shop:now:2 app       # move the note to another project
```

`parent` and `blocked_by` name a note by its ref, such as `shop:3`, written in full also within the project, so
renaming a note's file changes neither. `--parent` and `--blocked-by` take any reference or path to the note and
write its ref. A note written before refs may hold a path relative to the note there: it still reads,
`muspel forge --check` warns about it, and `muspel forge` rewrites it as the ref.
`transfer` moves the note and rewrites every link to it and from it. It moves an epic too, and the epic's issues
keep it as their parent. Moving a note into `shared` takes `--projects shop,app`.

muspel reads and rewrites only links to files inside the realm, written as a path relative to the note or as an
absolute path; an absolute link stays absolute. URLs, links in code and links that leave the realm stay as they
are written, also when their note moves.

`--plan` moves an open issue to another section. Three more commands change an issue's state:

```sh
muspel issue edit shop:backlog:3 --plan now                # plan it for now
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

A frontmatter key muspel does not know, in a note or a `PROJECT.md`, is a warning, so keys that other tools add,
such as Obsidian's `aliases`, do not stop `forge`. muspel ignores the key and leaves it in the file. When the key is
close to one of muspel's, the warning names it, so a typo is easy to spot:

```text
projects/shop/issues/4-retry-failed-webhooks.md: warning: unknown key 'blocked-by'; did you mean blocked_by?
```

The checks also warn about a link in an issue or epic to a `.md` file in the realm that does not exist, such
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

An issue can wait for other work. `blocked_by` lists notes, by ref like `shop:2`, or URLs, and the issue is
blocked while any of them is open:

```sh
muspel issue new "Retire the old importer" --type task -p shop --blocked-by shop:now:2
muspel issue edit shop:next:1 --append --blocked-by https://github.com/acme/shop/pull/12
```

A blocked issue keeps its place in its section by priority, and the Blocked by column names what it waits for. `muspel issue list` and `issue list --type epic --children` show `blocked` as its status, and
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

Closing a note prints the issues it unblocks:

```sh
$ muspel issue close shop:now:2
/home/you/notes/projects/shop/issues/2-upgrade-the-database-driver.md
shop: "Retire the old importer" unblocked
```

A note is listed only when the closed note was its last open blocker. A URL counts as open until
`muspel forge --fetch` reads it as closed; see [Linked issues and pull requests](#linked-issues-and-pull-requests).
`muspel forge` warns when an issue in Now waits for an issue planned for Next or Backlog. The global `ROADMAP.md` ranks Now and Next across all projects, with a Projects column, and
counts each project's open issues.

## Small work

muspel has no separate kind of note for small work. A small job is one of three things:

- A step toward an issue's result. It goes in that issue's body, as a `- [ ]` line under `## Steps`, and is ticked
  when done. It needs no note of its own, because its whole value is the issue's value.
- A task: an issue of type `task`, scored and ranked like any other. A due date raises its time criticality, so a
  small task that has to happen this week ranks above larger work that can wait.
- A reminder: something with a date but no result to check, such as calling a supplier on Friday. It belongs in a
  calendar, not in muspel.

```sh
muspel issue new "Review PR 17" --type task -p shop --due 2026-12-20 \
  --score business_value=2 --score risk_reduction=1 --score job_size=1
```

A list of todos beside the ranking split the work in two: the roadmap ranked one half and left the other to be
read by date. `muspel forge` reports a note left in a `projects/<project>/todos/` folder as an error.

## Drafts

A draft is an idea, a finding or an unknown that nobody has judged yet. Writing one takes a title and a few
lines, and no decisions: no type, no section, no scores. It waits in the backlog until you triage it, and then
becomes a ranked issue or an epic, or is merged or dropped.

```sh
muspel issue new "Session timeout is never logged" -p api    # an issue with no type is a draft
```

A draft is an issue like any other, in `issues/`, with `status: open` and `plan: backlog`. muspel never stores
"draft": an open issue is one while it has no `type`, or while any score input its type takes is unset. A task
written with `--score business_value=3` and nothing else is a draft that lacks `risk_reduction` and `job_size`.
An epic is a draft until it has `business_value` and `risk_reduction`.

Say you are fixing a login bug in `api` and notice that the session timeout is never logged. You write a draft
and keep working on the login bug. At the next triage you decide it is a bug worth fixing soon, and give it a type,
a score and a plan:

```sh
muspel issue edit api:7 --type bug --evidence static --plan next --score business_value=3 --score risk_reduction=5 --score job_size=2
```

The note stays where it is and keeps its id, text and links, and from then on it is ranked in Next. The fields can
also be set one edit at a time: the issue is ranked once the last missing one is set. A bug needs `--evidence`
with what was checked, such as `static` for reading the code; while it is only a hunch, it stays a draft. An idea that needs several issues becomes an epic instead:
`muspel issue edit api:8 --type epic`. One that an existing note already covers is merged into it with
`muspel issue merge api:9 --into api:4`; one that is not worth doing is deleted.

A draft stays in the backlog. Planning it in Now or Next is an error until it is ranked, because there is no
priority to place it by: `muspel issue edit api:7 --plan now` on a draft says what it still lacks. The same holds the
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
drafts apart from its backlog, and the session-start hook names the count. `muspel forge` warns about an issue
that waits for a draft, because the draft has to be ranked first.

## Epics

An epic groups the issues that serve one goal, such as "Login rework" or "Release 1.0". Its progress is
how many of its children are closed. An epic is an issue of type `epic`, in `projects/<project>/issues/` with the
other issues, and a due date is optional.

```sh
muspel issue new "Login rework" --type epic -p shop --due 2027-01-31 --score business_value=8 --score risk_reduction=3
muspel issue new "Hash passwords" --type task -p shop --parent shop:epics:1
muspel issue list --type epic --children   # each epic with its open issues below it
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
upstream: []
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
children still open, closes it anyway, and adds an empty `## Outcome` section, as it does for an issue.

An issue's `parent` is always an epic.

Older realms used an issue as the epic. `muspel forge` warns about each issue whose parent is an issue, and
`muspel issue edit <issue> --type epic` turns that issue into an epic in place: its type becomes `epic`, and its subtype,
evidence, plan, blockers and scores are cleared. The file stays where it is, so its children and the links to it
need no change. Move any work of the issue's own into a new issue under the epic first.

## Boundaries

A boundary is something projects share that a change can break: a library's API, a wire protocol, a web service,
a screen, a data format. Each boundary names its providers, the side that defines or implements it, and its
consumers, the side that relies on it. Declare them, and muspel knows who is on the other side of a change.
Boundaries are optional: a realm without them works as before, and a project on no boundary is never warned about.

A boundary is a file in `projects/shared/boundaries/`:

```markdown
---
class: service
providers: [api]
consumers: [web, shop, mobile-app]
spec: https://github.com/acme/api/blob/main/openapi.yaml
---

# Checkout API

The endpoints the web shop and the mobile app call to place an order.
```

`class` is one of five:

| Class | What crosses the boundary |
|---|---|
| `code` | An API that other repos build against |
| `protocol` | Messages on a wire: framing, commands, transport |
| `service` | Requests to a running service |
| `ui` | What people see and do: screens, lights, sounds |
| `data` | The shape and meaning of what is sent or stored: payload schemas, units, file layouts |

A protocol and its payload are two boundaries. A change to the units of a reading leaves the wire format alone, so
only the `data` boundary shows who reads it.

Providers and consumers are participants:

- a project, by its name: `web`;
- a repo, by its URL or by the last part of it when no other repo shares that: `github.com/acme/web-e2e` or `web-e2e`;
- a shared participant, by its file name: `mobile-app` for `projects/shared/participants/mobile-app.md`;
- a project's own participant, as `<project>:<name>`: `web:qa` for `projects/web/participants/qa.md`.

A participant file says who the participant is and who to tell about a change. A project's own participant may
list its repos; it extends the shared participant of the same name, when there is one:

```markdown
---
repos:
  - url: github.com/acme/web-e2e
---

# QA

The end-to-end tests for the web shop. Tell the QA channel before a checkout change merges.
```

A name in a boundary is read as a project or participant before a repo, so `api` is the project even when its repo
is `github.com/acme/api`. A short name that two repos share is an error where a boundary uses it; give the URL.

A repo has one owner in the graph: the project that lists it, or else the first participant that does. `forge
--check` warns on a participant that lists a repo another project or participant already owns, since its edges
go to the owner and not to that participant.

`muspel forge --check` reports a name that is not a repo, project or participant, an unknown class, and a shared
participant named like a project. It warns where a consumer is likely missing:

```sh
$ muspel forge --check
projects/shared/boundaries/checkout.md: warning: shop and web provide it; web:qa consumes it, shop:qa does not
projects/shared/participants/mobile-app.md: warning: on no boundary
```

It also warns about a boundary with no providers or no consumers. Add the missing consumer, or leave the warning if
the gap is real: the warning stays as a reminder.

`muspel graph consumers` lists what a change reaches. A project's `uses` count as `code` boundaries, named after
the used repo, and a repo reaches the project whose `repos` list it:

```sh
$ muspel graph consumers api
api reaches 3 participants
DEPTH  PARTICIPANT  CLASS  PATH
1      shop         code   github.com/acme/api ─api→ shop
1      web          code   github.com/acme/api ─api→ web
2      end-users    ui     github.com/acme/api ─api→ web ─ui→ end-users
```

The walk from the project `api` starts at the project and its repo; the repo shows by its URL because the project
has the same name. Each row shows the shortest path through one boundary, so a participant reached through two
boundaries gets two rows, and DEPTH is the number of hops in that row's path. `(+1)` at the end of a path says one more participant leads here through the same
boundary; `--json` names it. `--depth 1` stops at the direct consumers, and
`--boundary checkout` starts at a boundary's providers instead of at a participant.

A change goes on through what builds it in and stops at what only relies on it. `web` builds in `api`'s code, so
a change in `api` is a change in `web`, and the walk goes on to `web`'s consumers. `end-users` only see `web`'s
screens, so the path ends there: what end users provide is not walked. Read in the change's direction, a path is
`code` boundaries and part hops, then at most one boundary of another class. A part hop after it still names the
project that owns a reached repo. When a consumer changes its own interfaces in answer, walk again from it.

`muspel graph providers` walks the same paths from the other end: what a participant relies on directly, then the
code that builds into those. A project reaches its repos, and from them what they build on.

A path never visits a participant twice, so a boundary both sides of which are the same projects ends the walk.

## Evidence and references

A project keeps the material behind its notes next to them, in two folders:

| Folder | Holds | Named |
|---|---|---|
| `projects/<project>/evidence/` | What your own work produced: logs, traces, bench results, the scripts that made them, analyses | `<id>-<topic>/`, owned by note `<id>`: `14-retry-timeout/`. A folder for material no single note owns has no id: `sensor-drift/` |
| `projects/<project>/references/` | External material you rely on: datasheets, specs, standards, application notes, design documents | By document and revision: `sht4x-datasheet-rev6.2.pdf`. Material several projects use goes in `projects/shared/references/` |

A note lists its evidence in a `## Evidence` section, one line per item: the evidence level, when and where it was
seen, the claim, and where to find it. A code or document reference is a line of its own and needs no file. Only
what cannot be pointed at, such as a log or a trace, is a file:

```markdown
## Evidence

- static 2026-12-28: the retry loop never resets its counter: acme/api `3f2a91c` `src/retry.c:88-95`
- static 2026-12-28: SHT4x datasheet rev 6.2, §4.5, p. 9: "heater on-time must not exceed 10% duty cycle": [datasheet](../references/sht4x-datasheet-rev6.2.pdf)
- observed 2026-12-20, bench unit 3, firmware 2.4.1: webhooks stop after 30 s: [run.log](../evidence/14-retry-timeout/run.log)
```

Point at code by commit, not by copying it, so the line stays true after the code changes. Keep a copy of a
document in `references/` when its source can change or disappear, as vendor datasheets do.

`muspel forge --check` warns about a link from a note to a file in the realm that does not exist, and about an
evidence folder whose id is no note of the project, such as the folder of a note that was merged: rename the
folder or delete it. `muspel issue transfer` moves the evidence folders a note owns to the new project,
renamed to its new number, and rewrites every link to them. `muspel issue merge` keeps the links of the text it
moves working. `muspel issue delete` and `muspel forge --prune` delete a note's evidence folders with the note;
`issue delete` refuses while another note links into them, and `--prune` lists those notes.

muspel never runs tests or benches, and it does not copy files into the realm: write evidence where it belongs from
the start. Large or generated files, such as traces and images, are kept out of git by the realm's own
`.gitignore`.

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

`muspel forge` reports an error for a link on one of these hosts, in `upstream` or `blocked_by`, that does not
have the shape in the table, so a mistyped link shows up before a fetch. A URL on any other host only has to be a
URL. A URL muspel cannot read is listed as unknown, with the reason, and keeps counting as open. A Jira link works
only for the site `twg` is signed in to.

The states are kept in `.cache/upstream.json` in the realm. `forge` without `--fetch` and the roadmaps read
that cache and never go online, so the hooks stay fast and work offline. The folder holds its own `.gitignore`, so git ignores it wherever the realm lives. When a tool is
missing or fails, the last state read stays in the cache.

Fetching changes no note. A closed blocker stays in `blocked_by` as a record of what the note waited for; it no
longer blocks. An open issue whose `upstream` links are all closed is reported, and you close it with
`muspel issue close`. One link still open keeps it quiet: a fix merged while its backport is open is not done.

## Commands

Commands for the whole realm stay at the top level. The rest are grouped by what they act on: `muspel realm …`,
`muspel graph …`, `muspel project …` and `muspel issue …`. Epics and drafts are issues, so `issue` commands act on them too.

| Command | Does |
|---|---|
| `muspel realm init <path> [--adopt] [--no-snapshots]` | Creates a realm that keeps snapshots and makes it your realm; on an existing realm, starts its snapshots. See [First-time setup](#first-time-setup) |
| `muspel realm set <path>` | Makes an existing realm your realm |
| `muspel realm which` | Prints the realm used here and the rule that chose it; exits with 1 when there is none |
| `muspel forge [--check \| --fetch] [--prune] [--strict] [-m <why>] [--json]` | Checks the notes, numbers notes written by hand, writes the roadmaps and `HISTORY.md` files, and prints the rank changes. In a realm with snapshots it first commits edits made outside muspel, then its own files, with `-m` in their body. An error stops it before it writes. `--check` changes nothing and lists every finding; `--prune` also deletes closed notes past the retention period, with their evidence folders, and lists the notes that link to them; `--strict` treats warnings as errors; `--fetch` first reads the state of linked issues and pull requests |
| `muspel history [-p P] [--since] [--until] [--wontfix] [--json]` | Lists closed issues |
| `muspel log [-p P] [--since] [--all] [--json]` | Lists the realm's snapshots, folding runs of small ones. See [Log](#log) |
| `muspel graph consumers\|providers <participant> [--depth N] [--json]` | Lists what a change in a participant reaches, or what the participant relies on, with the path to each; `--boundary NAME` starts at a boundary instead. See [Boundaries](#boundaries) |
| `muspel project add <name> <description> [--repo PATH]` | Adds a project |
| `muspel project edit <name> --description <text>` | Changes a project's description; its repos stay |
| `muspel project link <name> [path]` | Links a checkout or folder to a project |
| `muspel project which` | Prints the project of the current folder; exits with 1 when it is not linked |
| `muspel project list [--json]` | Lists projects in a table: open issues in NOW, NEXT and BACKLOG, then DRAFTS, the number of REPOS, and the description |
| `muspel list [-p P] [--status\|--all] [--sort KEY] [--type T]… [--json]` | Lists open epics and issues in one table, per project its epics first, then its issues by section and priority. The columns are ID, TYPE, STATUS, PLAN, DUE (days left), P and TITLE, with `-` for an empty cell; DONE (an epic's closed and all children), LINKS and UPSTREAM (the first upstream link as `owner/repo#N` or a Jira key, then `+N` for the others) follow when a row has one. Every list command prints this table. `--sort priority\|due\|created\|title` sorts across projects and types instead; `issue list` takes the same `--sort`. `--type` keeps only notes of that type or subtype; `--type epic` keeps the epics |
| `muspel issue new <title> [--type T] [-p P] [--due] [--parent EPIC] [--blocked-by NOTE\|URL]… [--score NAME=VALUE]…` | Writes a new note; without a type or a full score it is a draft. `--type` takes a type or subtype; `--type epic` writes an epic, whose score takes `business_value` and `risk_reduction` |
| `muspel issue show [--path] [--at <when>] <issue>…` | Prints notes of any type; with `--at`, as a snapshot held them. See [Snapshots](#snapshots) |
| `muspel issue restore <issue> [--at <when>] [--json]` | Writes back a note's text from a snapshot. See [Snapshots](#snapshots) |
| `muspel issue log <issue> [--all] [--json]` | Lists the snapshots that touched a note. See [Log](#log) |
| `muspel issue diff <issue> [--since <when>]` | Shows a note's last change, or every change since a snapshot |
| `muspel issue list [-p P] [--plan] [--status\|--all] [--sort KEY] [--parent EPIC] [--type T]… [--paths] [--json]` | Lists open issues in the `muspel list` table, epics left out; on a terminal, long titles are cut to fit. `--all` adds done and wontfix issues, `--status` picks one status, `--parent` keeps an epic's issues, `--type bug` (or `feature`, `task`, a subtype; repeatable) keeps one type, `--paths` adds each note's path |
| `muspel issue list --type epic [-p P] [--status\|--all] [--sort KEY] [--children] [--json]` | Lists open epics in the `muspel list` table, per project, then by priority, then due date. `--children` lists each epic's issues below it, titles indented |
| `muspel issue search <text> [--json]` | Finds issues by title or body |
| `muspel issue edit <issue> [options] [--json]` | Changes frontmatter fields, including `--plan` and `--type`. The list options `--upstream`, `--blocked-by`, `--evidence` and `--projects` are repeatable and replace their list; with `--append` they add to it, with `--remove` they drop from it, and removing a value the list does not hold is an error. `--type` takes a type or subtype; `--type epic` turns the issue into an epic in place. An epic takes only `--due`, `--score` and `--title`. `--title` sets the heading and renames the file to match, rewriting links to it; `--keep-name` keeps the file name |
| `muspel issue close\|reopen\|transfer <issue> …` | Changes state or project; closing an epic lists the children still open |
| `muspel issue delete <note> [--json]` | Deletes a note, with its evidence folders, that nothing in the realm links to or names in `parent` or `blocked_by`; otherwise lists what does |
| `muspel issue merge <note> --into <other> [--json]` | Appends the note's text to another of the same type under `## Merged from`, repoints links, `parent` and `blocked_by` to it, and deletes the note. A draft merges into a note of any type |

`muspel <command> --help` shows every option.

When the realm sits inside a larger git repository, commit only the files a command changed. `forge`,
`issue transfer`, `issue edit`, `delete` and `merge` take `--json` and list them as absolute paths, in `written` and `removed`,
ready to name after `git commit --`. Files git ignores are left out, so every listed path can be committed:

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

Every issue and epic has a number, unique within its project. `shop:14` is note 14 of the shop project,
whatever kind it is. The number is the note's `id`, its file name starts with it (`14-password-reset-link.md`),
and lists and roadmaps show the reference in their ID column. It never changes, so use it to point at a note in a
chat, a message or a commit.

muspel gives a new note the project's next number. The counter is `next_id` in the project's `PROJECT.md`, so a
number stays taken after its note is deleted. A note moved to another project with `muspel issue transfer` gets a
new number there. Links to it get the new path, and a link whose text is the old reference, such as `[api:3](…)`,
gets the new one: `[web:1](…)`. A reference written in plain text is left alone, since `api:3` in prose may name
something else.

A note written by hand has no number yet, and `muspel forge --check` warns about it. The next `muspel forge` gives it one,
in the order such notes were created, starts its file name with it and repoints the links to it:

```sh
$ muspel forge
numbered shop:15 projects/shop/issues/retry-failed-payments.md -> 15-retry-failed-payments.md
update projects/shop/ROADMAP.md
```

Links to the note from files outside the realm are not followed, so number a note before you link to it from
elsewhere.

`muspel forge` also repairs a markdown link in a note's text whose target file is gone, as after a rename that did
not go through muspel, when exactly one file in the target's folder starts with the same number. It prints each one:

```sh
$ muspel forge
repair link in projects/shop/issues/7-retry-failed-payments.md: 2-old-name.md -> 2-upgrade-the-database-driver.md
```

With several such files, it leaves the link, and `muspel forge --check` warns that it is broken.

Roadmap rows also have a rank reference. `shop:now:1` is row 1 of Now in the shop roadmap; `now:2` is row 2 of Now
in the global roadmap. `shop:epics:1` and `epics:1` point at rows of the Epics tables the same way, and
`shop:drafts:1` at a row of the shop Drafts table.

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
what `--prune` would delete, with the evidence folders and the notes that link to each, without deleting anything.
A note's evidence folders are deleted with it, so evidence lasts as long as the note that owns it.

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
workflows, and four hooks. Install the command first; the plugin calls it. Then add the plugin:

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
  current repo belongs to, lists that project's Now, and adds the [findings](#configuration) rule. When the
  project or repo provides a boundary, it names each one with its direct consumers, and reminds Claude of change
  impact analysis. In a repo that is not linked, Claude gets the realm and the rule only.
- After each edit, `muspel hook post-edit` checks the note that changed and shows Claude any error. An edit
  inside a generated block or `HISTORY.md` is reported too, since `forge` would overwrite it.
- Before Claude stops, `muspel hook stop` checks whether the roadmaps are out of date. If they are, Claude runs
  `muspel forge` and tells you the rank changes it prints. Otherwise, in a realm with
  [snapshots](#snapshots), it commits the files Claude edited by hand during the turn.
- When a session ends, `muspel hook session-end` commits the edits the session left, such as those of a turn you
  interrupted: Claude Code skips the Stop hook then.

The hooks do nothing outside a muspel realm, and nothing when the `muspel` command is not installed.

## Development

```sh
uv run pytest        # tests, with the dev tools from uv.lock; need git
make check           # everything CI checks, before a push
make fmt             # fix lint findings and formatting in place
make lint test       # only some checks: lint, plugin, test, smoke
```

The Makefile needs uv, and npx for `make plugin`. muspel needs no Python packages, but its development tools do:
ruff, pytest and pytest-xdist are the `dev` group in `pyproject.toml`, and `uv.lock` pins the versions CI uses.
`make test` runs the tests on the system's `python3`, in parallel, one worker per core. To run them on other
versions, name them: `make test PYTHONS="3.11 3.14"`, after `uv python install 3.11 3.14`. CI names each version it
tests this way. `make smoke` builds muspel from the
checkout and drives it through a realm and user config in a temporary folder, so your own realm is not touched.

CI calls the same targets on every push and pull request, and runs the tests on Python 3.11 to 3.14 on Linux. The tests run on macOS (Python 3.14) once a week and on demand,
since hosted macOS runners can keep a job waiting for an hour.

## Name

In Norse myth, Muspelheim is the realm of fire. Its sparks met the ice of Niflheim in the void Ginnungagap, and the
world took shape there. muspel does the same for work: raw ideas, bugs and features go in, and come out scored,
ranked and planned.

The myth is where muspel started, not a vocabulary to learn. The notes have plain names: drafts, issues and
epics. Two words keep the theme where they still say what they mean: a `realm` holds your projects, and `forge` puts
the notes to the test and makes the roadmaps from them before anything is filed upstream.

## License

Copyright 2026 Ørjan Gjengedal. Licensed under the [Apache License, Version 2.0](LICENSE).
