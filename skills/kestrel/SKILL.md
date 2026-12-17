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

kestrel finds the tree from `--root`, then `KESTREL_ROOT`, then a `kestrel.toml` above the working directory, then
`root` in `~/.config/kestrel/config.toml`. Inside a checkout linked to a project (`kestrel which`), commands that
take a project default to it.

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
- Change status with `kestrel close` and `kestrel reopen`, not by hand: they also set `since`. A done issue's
  `## Outcome` holds one or two lines on what changed, written for someone who did not follow the work.
- An epic is an issue note with a short noun-phrase title ("Login rework"). Children set `parent`.

## Workflows

**Write down work.** Run `kestrel new <type|subtype> "<title>" [-p <project>]`, then fill the sections and the
frontmatter. For a bug, set `evidence` to what is actually known. Score it (below). Before writing a new note,
search the tree for one that already covers it (`kestrel list --json`, grep).

**Score.** You score, not the user. Read [scoring.md](scoring.md) and pick each score from its anchors. When you
cannot place a score confidently, set `score: uncertain`, write in the note what you are unsure about, and ask
the user in your reply. Never ask about scores you are sure of.

**Triage review findings.** One note per finding, as a bug with `evidence` set honestly: `assumed` for a
hypothesis, `static` for code reading, `observed` for seen once, `reproduced` for on demand. A bug is ready to
file with `reproduced`, or with `static` and `observed` together.

**Resolve a reference.** `kestrel show api:now:1` or `kestrel show now:2`. A rank is valid only for the
roadmap as last generated. Never count rows yourself.

**Plan.** Read `kestrel list --json --plan now` and `--plan next`. Priority orders the list but does not decide:
a deadline or a dependency overrides it. For a quarter, add up the complexity of the chosen issues as a rough
load and compare it with the time available. Move issues between sections with `kestrel move <issue> <now|next|backlog>`.

**Close.** `kestrel close <issue>` sets the status and `since` and adds an empty `## Outcome`; fill it.
`kestrel close <issue> --wontfix` closes without one; write the reason in the note. `kestrel reopen <issue>`
reverses either. `<issue>` is a reference or a note path, everywhere.

**File on GitHub.** Only with the user's explicit yes for that issue. Reshape the note to the repo's issue
template, show the user the title and body, then create it with `gh issue create -R <owner/name>`. Set `github`
to the new URL. A bug is filed only when it is ready to file (see triage).

**Report done work.** Turn "last quarter" or "this year" into dates, run
`kestrel history [-p <project>] --since YYYY-MM-DD --until YYYY-MM-DD --json`, and write the report from it: group by
project and epic, lead with outcomes, not issue counts. For a status report, add `kestrel list --json --plan now`
for work in progress and `--plan next` for what comes next. `gh` can add merged PRs and release tags.

**End of a turn that changed notes.** Run `kestrel check`; fix every error. Then `kestrel generate`, and tell the
user when ranks moved (compare `kestrel list --json --plan now` before and after). The Stop hook sends you back
when you forget.

## Findings

`[findings] capture` in `kestrel.toml` sets what happens to findings: defects, risks and open questions that come
up during any work, not only planning.

- `always` (default): before the turn ends, write each finding to an issue note and each decision to the note it
  concerns. Search the tree for an existing note first. Say in the reply where it was written.
- `ask`: at the end of the turn, list the findings that are not in a note yet and offer to write them.
- `off`: no rule.

## Hooks

The plugin runs three hooks. Each does nothing when `kestrel` is not on `PATH`; then tell the user to install it
(`uv tool install git+https://github.com/orjangj/kestrel`).

- `kestrel hook session-start` adds the tree, the current repo's project and its Now list, and the findings rule
  to the session.
- `kestrel hook post-edit` reports `check` errors in the note just edited; fix them.
- `kestrel hook stop` reports roadmaps that are out of date; run `kestrel generate` and say which ranks moved.
