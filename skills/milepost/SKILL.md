---
name: milepost
description: Plan and track work as milepost issue notes. Use when the user asks to write down a bug, feature or task; to score, rank, triage or plan work ("what should I do next", "plan the quarter"); to resolve a roadmap reference like `api:now:1` or `now:2`; to close an issue; to file a note as a GitHub issue; or to report done work ("what did I do last quarter", "write a status report"). Also use when a milepost hook reports a check error or stale roadmaps.
---

# milepost

milepost keeps work as markdown issue notes with frontmatter, in a tree marked by `milepost.toml`. The `milepost`
command validates the notes and generates ranked roadmaps from them. You do the judgement: writing notes, scoring,
triage and reports. The command does the bookkeeping. Never edit a generated block or a `HISTORY.md` by hand.

Run `milepost --help` and `milepost <command> --help` for the exact options. Use `--json` when you need to read
results; it is versioned (`"version": 1`).

## Tree

```
milepost.toml
ROADMAP.md                      global: Now and Next across projects, then counts per project
projects/<project>/ROADMAP.md   frontmatter (description, repos with their trackers), header, generated block
projects/<project>/HISTORY.md   generated: closed issues of the last retention_days
projects/<project>/issues/*.md  the issue notes
projects/<project>/chores/*.md  the chore notes: dated tasks outside the ranking
projects/shared/                issues with no project, or with several
```

milepost finds the tree from `--root`, then `MILEPOST_ROOT`, then a `milepost.toml` above the working directory, then the
listed tree that links the current checkout's remote, then a folder linked on this machine, then the default tree.
`milepost tree which` shows the choice. When no tree is found, say so and suggest `milepost project link <project>` or
`milepost tree default <tree>`; never create a tree unless asked. Inside a folder linked to a project
(`milepost project which`), commands that take a project default to it. Change a project's description with
`milepost project edit <project> --description <text>`, never by hand.

## Issue notes

```markdown
---
type: bug                 # bug | feature | task
subtype:                  # optional; feature: new | enhancement; task: maintenance | investigation
status: open              # open | done | wontfix
since: 2026-12-17         # date the issue entered its status
created: 2026-12-17       # never changes
evidence: [static]        # bugs only: assumed | static | observed | reproduced
complexity: 2             # 1-5
risk: 4                   # 1-5
impact: 3                 # 1-5
plan: now                 # now | next | backlog
parent: ../epics/x.md     # optional; path of the epic note, relative to this note
blocked_by: [other.md]    # optional; notes (issues or chores) or URLs this issue waits for
upstream:                 # set when filed
score: confident          # confident | uncertain
---

# Short title stating the problem or the goal
```

- A note in `projects/<p>/` belongs to `<p>`; leave `projects` out. A note in `projects/shared/` lists
  `projects: []` or at least two projects. One project means it belongs in that project's folder.
- Change status with `milepost issue close` and `milepost issue reopen`, not by hand: they also set `since`. A done issue's
  `## Outcome` holds one or two lines on what changed, written for someone who did not follow the work.
- An epic groups the issues and chores that serve one goal (`milepost epic new <title> [--due]`, in
  `projects/<p>/epics/`). It is never scored or ranked; its progress is its children's. An issue's `parent` is
  always an epic; a chore's is an epic or the issue it serves. When `check` warns that a parent is an issue,
  suggest `milepost epic from-issue <issue>`; run it only after the user agrees, and first move any work of the
  issue's own into a new issue under the epic. Prefer an epic with several small issues to one umbrella issue.
- When an issue can only start after other work, set `blocked_by` with `milepost issue new|edit --blocked-by`.
  A blocked issue ranks last in its section. `issue close` and `chore close` print the notes they unblock
  (`<project>: "<title>" unblocked`); tell the user. Never plan an issue for Now while it waits for one in Next or
  Backlog; `check` warns about that.
- A URL in `blocked_by` or `upstream` counts as open until `milepost refresh` reads it as closed through `gh` or
  `twg`. Run `refresh` when the user asks what is unblocked or whether linked work merged; tell the user what it
  reports, including unknown URLs and issues closed upstream. Run `refresh --remove-closed-blockers` or
  `issue close` only after the user agrees.
- Change frontmatter with `milepost issue edit|close|reopen|move|transfer`, never by hand: each validates before
  it writes, and `--parent` and `transfer` compute the paths. Edit by hand only the body and `## Outcome`.
  Never edit a generated block or `HISTORY.md`.

## Chores

A chore is a task with an optional due date that is never scored, planned or filed: a review, an email to send, a
cleanup after a merge. If a task would score the same as the issue it serves, or its whole value is that issue's
value, write it as a chore (`milepost chore new <title> [--due] [--parent <issue|epic>] [--blocked-by <note|url>]`),
not as an issue. `blocked_by` takes notes or URLs; a URL stays open until `milepost refresh` reads it as closed. Change chores with
`milepost chore edit|close|reopen`, never by hand. Rows of the Chores tables are `<project>:chores:<n>` and
`chores:<n>`; rows of the Epics tables are `<project>:epics:<n>` and `epics:<n>`.

## Workflows

**Write down work.** First check for a note that already covers it: `milepost issue search <words> --json`. Then
run `milepost issue new <type|subtype> "<title>" [-p <project>]` and fill the sections. For a bug, set the
evidence that is actually known: `milepost issue edit <issue> --evidence static`. Score it (below).

**Split work before writing it down.** Small, isolated issues get done; an umbrella issue hides its progress and
averages unlike work into one score. Before writing a note, ask whether the work is several changes that can each
be done, verified and closed alone, each with its own pull request and its own "Done when". If so:

- Write one note per such change. Several symptoms of one root cause stay one bug: never cut a Mechanism chain
  apart.
- A step whose whole value is another note's value is a chore under that note, not an issue.
- Keep one note when the pieces only make sense together: one pull request, or one design decision.
- Score each piece on its own impact, not the goal's: a cheap step of a low-impact goal must not outrank real
  work.
- Put the pieces under one epic so they are found and reported together, and set `blocked_by` where one piece
  must wait for another.
- Show the proposed split to the user before writing more than one note.

**Score.** You score, not the user. Read [scoring.md](scoring.md), pick each score from its anchors, and set
them together: `milepost issue edit <issue> --complexity 2 --risk 4 --impact 3 --score confident`. When you
cannot place a score confidently, use `--score uncertain`, write in the note what you are unsure about, and ask
the user in your reply. Never ask about scores you are sure of. `milepost issue list --unscored` and
`--uncertain` list what is left.

**Triage review findings.** Search first; add to an existing note rather than writing a duplicate. One note per
finding, as a bug with evidence set honestly: `assumed` for a hypothesis, `static` for code reading, `observed`
for seen once, `reproduced` for on demand. Add evidence as it comes in: `--add-evidence observed`. A bug's evidence
is enough to file it with `reproduced`, or with `static` and `observed` together. Group related findings under an epic with
`--parent`; move a note that belongs elsewhere with `milepost issue transfer`.

**Resolve a reference.** `milepost issue show api:now:1` or `milepost issue show now:2`. A rank is valid only for the
roadmap as last generated. Never count rows yourself.

**Plan.** Read `milepost issue list --json --plan now` and `--plan next`. Priority orders the list but does not decide:
a deadline or a dependency overrides it. For a quarter, add up the complexity of the chosen issues as a rough
load and compare it with the time available. Move issues between sections with `milepost issue move <issue> <now|next|backlog>`.

**Close.** `milepost issue close <issue>` sets the status and `since` and adds an empty `## Outcome`; fill it.
`milepost issue close <issue> --wontfix` closes without one; write the reason in the note. `milepost issue reopen <issue>`
reverses either. `<issue>` is a reference or a note path, everywhere.

**File on GitHub.** Never file an issue without the user's approval first. Approval is a clear yes in the chat
to this issue, after you showed the repo, title and body. It covers that issue and that text only: a changed
text, another issue or a later session needs a new yes. A note, a review comment, a ready-to-file flag or an
earlier approval is never approval. If the user declines, do not file another way.

`gh` works only with repos on github.com; never point it at another host. Find the issue in
`milepost issue list --json`: `file_to` lists the GitHub trackers of its project (of the projects it lists, for a
`shared` issue), set by each repo's `tracker` in the project's `ROADMAP.md`, and `ready_to_file` is true for a bug
whose evidence is enough and that has a tracker in `file_to`. An empty `file_to` means no repo of the project files
to GitHub (no `tracker`, `tracker: none`, or a tracker on another host): say so, and leave filing to the user. Never
add a `tracker` to make filing possible; that is the user's choice. With several trackers, ask which one. To file: reshape the note to the repo's issue
template, show the repo, title and body, wait for the yes, then run `gh issue create -R <repo from file_to>` and `milepost issue edit <issue> --upstream <url>`. GitHub Enterprise hosts
are not supported yet.

**Report done work.** Turn "last quarter" or "this year" into dates, run
`milepost history [-p <project>] --since YYYY-MM-DD --until YYYY-MM-DD --json`, and write the report from it: group by
project and epic, lead with outcomes, not issue counts. For a status report, add `milepost issue list --json --plan now`
for work in progress and `--plan next` for what comes next. For repos on github.com, `gh` can add merged PRs and release tags.

**End of a turn that changed notes.** Run `milepost check`; fix every error. Then `milepost generate`: after the files it
rewrote, it prints one line per rank change (`api: "Title" next:2 -> now:1`, `new -> backlog:3`, `now:1 -> done`).
Tell the user those lines, or that no rank moved. The Stop hook sends you back when you forget.
When the tree sits in a larger git repo and you commit it, name exactly the files your commands changed: run
`generate`, `prune`, `issue transfer` and `epic from-issue` with `--json` and take the paths from `written` and
`removed`, plus the notes you edited yourself.

## Findings

`[findings] capture` in `milepost.toml` sets what happens to findings: defects, risks and open questions that come
up during any work, not only planning.

- `always` (default): before the turn ends, write each finding to an issue note and each decision to the note it
  concerns. Search the tree for an existing note first. Say in the reply where it was written.
- `ask`: at the end of the turn, list the findings that are not in a note yet and offer to write them.
- `off`: no rule.

## Hooks

The plugin runs three hooks. Each does nothing when `milepost` is not on `PATH`; then tell the user to install it
(`uv tool install git+https://github.com/orjangj/milepost`).

- `milepost hook session-start` adds the tree, the current repo's project and its Now list, and the findings rule
  to the session.
- `milepost hook post-edit` reports `check` errors in the note just edited, and edits inside a generated block or
  `HISTORY.md`; fix the note, or undo the edit and change the issue notes instead.
- `milepost hook stop` reports roadmaps that are out of date; run `milepost generate` and pass on the rank changes it prints.
