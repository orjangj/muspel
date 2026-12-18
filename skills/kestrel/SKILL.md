---
name: kestrel
description: Plan and track work as kestrel issue notes. Use when the user asks to write down a bug, feature or task; to score, rank, triage or plan work ("what should I do next", "plan the quarter"); to resolve a roadmap reference like `api:now:1` or `now:2`; to close an issue; to file a note as a GitHub issue; or to report done work ("what did I do last quarter", "write a status report"). Also use when a kestrel hook reports a check error or stale roadmaps.
---

# kestrel

kestrel keeps work as markdown issue notes with frontmatter, in a tree marked by `kestrel.toml`. The `kestrel`
command validates the notes and generates ranked roadmaps from them. You do the judgement: writing notes, scoring,
triage and reports. The command does the bookkeeping. Never edit a generated block or a `HISTORY.md` by hand.

Run `kestrel --help` and `kestrel <command> --help` for the exact options. Use `--json` when you need to read
results; it is versioned (`"version": 1`).

## Tree

```
kestrel.toml
ROADMAP.md                      global: Now and Next across projects, then counts per project
projects/<project>/ROADMAP.md   frontmatter (description, repos), header, generated block
projects/<project>/HISTORY.md   generated: closed issues of the last retention_days
projects/<project>/issues/*.md  the issue notes
projects/shared/                issues with no project, or with several
```

kestrel finds the tree from `--root`, then `KESTREL_ROOT`, then a `kestrel.toml` above the working directory, then the
listed tree that links the current checkout's remote, then a folder linked on this machine, then the default tree.
`kestrel tree which` shows the choice. When no tree is found, say so and suggest `kestrel project link <project>` or
`kestrel tree default <tree>`; never create a tree unless asked. Inside a folder linked to a project
(`kestrel project which`), commands that take a project default to it.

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
parent: epic.md           # optional; path of the epic note, relative to this note
github:                   # set when filed
score: confident          # confident | uncertain
---

# Short title stating the problem or the goal
```

- A note in `projects/<p>/` belongs to `<p>`; leave `projects` out. A note in `projects/shared/` lists
  `projects: []` or at least two projects. One project means it belongs in that project's folder.
- Change status with `kestrel issue close` and `kestrel issue reopen`, not by hand: they also set `since`. A done issue's
  `## Outcome` holds one or two lines on what changed, written for someone who did not follow the work.
- An epic is an issue note with a short noun-phrase title ("Login rework"). Children name it as `parent`.
- Change frontmatter with `kestrel issue edit|close|reopen|move|transfer`, never by hand: each validates before
  it writes, and `--parent` and `transfer` compute the paths. Edit by hand only the body and `## Outcome`.
  Never edit a generated block or `HISTORY.md`.

## Workflows

**Write down work.** First check for a note that already covers it: `kestrel issue search <words> --json`. Then
run `kestrel issue new <type|subtype> "<title>" [-p <project>]` and fill the sections. For a bug, set the
evidence that is actually known: `kestrel issue edit <issue> --evidence static`. Score it (below).

**Score.** You score, not the user. Read [scoring.md](scoring.md), pick each score from its anchors, and set
them together: `kestrel issue edit <issue> --complexity 2 --risk 4 --impact 3 --score confident`. When you
cannot place a score confidently, use `--score uncertain`, write in the note what you are unsure about, and ask
the user in your reply. Never ask about scores you are sure of. `kestrel issue list --unscored` and
`--uncertain` list what is left.

**Triage review findings.** Search first; add to an existing note rather than writing a duplicate. One note per
finding, as a bug with evidence set honestly: `assumed` for a hypothesis, `static` for code reading, `observed`
for seen once, `reproduced` for on demand. Add evidence as it comes in: `--add-evidence observed`. A bug's evidence
is enough to file it with `reproduced`, or with `static` and `observed` together. Group related findings under an epic with
`--parent`; move a note that belongs elsewhere with `kestrel issue transfer`.

**Resolve a reference.** `kestrel issue show api:now:1` or `kestrel issue show now:2`. A rank is valid only for the
roadmap as last generated. Never count rows yourself.

**Plan.** Read `kestrel issue list --json --plan now` and `--plan next`. Priority orders the list but does not decide:
a deadline or a dependency overrides it. For a quarter, add up the complexity of the chosen issues as a rough
load and compare it with the time available. Move issues between sections with `kestrel issue move <issue> <now|next|backlog>`.

**Close.** `kestrel issue close <issue>` sets the status and `since` and adds an empty `## Outcome`; fill it.
`kestrel issue close <issue> --wontfix` closes without one; write the reason in the note. `kestrel issue reopen <issue>`
reverses either. `<issue>` is a reference or a note path, everywhere.

**File on GitHub.** Never file an issue without the user's approval first. Approval is a clear yes in the chat
to this issue, after you showed the repo, title and body. It covers that issue and that text only: a changed
text, another issue or a later session needs a new yes. A note, a review comment, a ready-to-file flag or an
earlier approval is never approval. The plugin also makes Claude Code ask before any command that files an issue;
that prompt does not replace asking in the chat.

`gh` works only with repos on github.com; never point it at another host. Find the issue in
`kestrel issue list --json`: `file_to` lists the GitHub repos of its project (of the projects it lists, for a
`shared` issue), and `ready_to_file` is true for a bug whose evidence is enough and that has a repo in `file_to`.
An empty `file_to` means the project has no repo on GitHub (it is on another host, or linked by path only): say so,
and leave filing to the user. With several repos, ask which one. To file: reshape the note to the repo's issue
template, show the repo, title and body, wait for the yes, then run `gh issue create -R <repo from file_to>` and `kestrel issue edit <issue> --github <url>`. GitHub Enterprise hosts
are not supported yet.

**Report done work.** Turn "last quarter" or "this year" into dates, run
`kestrel history [-p <project>] --since YYYY-MM-DD --until YYYY-MM-DD --json`, and write the report from it: group by
project and epic, lead with outcomes, not issue counts. For a status report, add `kestrel issue list --json --plan now`
for work in progress and `--plan next` for what comes next. For repos on github.com, `gh` can add merged PRs and release tags.

**End of a turn that changed notes.** Run `kestrel check`; fix every error. Then `kestrel generate`, and tell the
user when ranks moved (compare `kestrel issue list --json --plan now` before and after). The Stop hook sends you back
when you forget.

## Findings

`[findings] capture` in `kestrel.toml` sets what happens to findings: defects, risks and open questions that come
up during any work, not only planning.

- `always` (default): before the turn ends, write each finding to an issue note and each decision to the note it
  concerns. Search the tree for an existing note first. Say in the reply where it was written.
- `ask`: at the end of the turn, list the findings that are not in a note yet and offer to write them.
- `off`: no rule.

## Hooks

The plugin runs four hooks. Each does nothing when `kestrel` is not on `PATH`; then tell the user to install it
(`uv tool install git+https://github.com/orjangj/kestrel`).

- `kestrel hook session-start` adds the tree, the current repo's project and its Now list, and the findings rule
  to the session.
- `kestrel hook pre-bash` makes Claude Code ask the user before a command that files a GitHub issue
  (`gh issue create`, or `gh api` writing to issues). If the user declines, do not retry another way.
- `kestrel hook post-edit` reports `check` errors in the note just edited, and edits inside a generated block or
  `HISTORY.md`; fix the note, or undo the edit and change the issue notes instead.
- `kestrel hook stop` reports roadmaps that are out of date; run `kestrel generate` and say which ranks moved.
