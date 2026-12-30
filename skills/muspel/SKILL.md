---
name: muspel
description: Plan and track work as muspel issue notes. Use when the user asks to write down a bug, feature or task; to score, rank, triage or plan work ("what should I do next", "plan the quarter"); to resolve a reference like `api:14`, `api:now:1` or `now:2`; to close an issue; to file a note as a GitHub issue; to check what a change affects before choosing a fix direction (change impact analysis, "what does this change reach"); or to report done work ("what did I do last quarter", "write a status report"). Also use when a muspel hook reports a note error or stale roadmaps.
---

# muspel

muspel keeps work as markdown issue notes with frontmatter, in a realm marked by `muspel.toml`. The `muspel`
command validates the notes and generates ranked roadmaps from them. You do the judgement: writing notes, scoring,
triage and reports. The command does the bookkeeping. Never edit a `ROADMAP.md` or `HISTORY.md` by hand.

Change notes with `muspel` commands for everything they can do: creating notes, frontmatter fields, status,
plans, scores, parents and blockers. Write by hand only the prose: the sections of a note's body and its
`## Outcome`. A command validates before it writes and shows the user one short line; a hand edit of the same
field shows them a diff and skips the checks. Don't print note text back with `cat`, `grep` or `git diff` unless
you need it.

Run `muspel --help` and `muspel <command> --help` for the exact options. Use `--json` when you need to read
results; it is versioned (`"version": 1`).

## Realm

```
muspel.toml
ROADMAP.md                      global: Now and Next across projects, then counts per project
projects/<project>/PROJECT.md   frontmatter (description, repos, uses), then free text
projects/<project>/ROADMAP.md   generated: the project's Drafts, Now, Next and Backlog
projects/<project>/HISTORY.md   generated: closed issues of the last retention_days
projects/<project>/issues/*.md  the issue notes: bugs, features, tasks, epics, and drafts
projects/<project>/participants/*.md  the project's own participants, named <project>:<name>
projects/<project>/evidence/    records our work produced: `<id>-<topic>/` owned by note <id>, or `<topic>/`
projects/<project>/references/  external material: datasheets, specs, standards, design documents
projects/shared/                issues with no project, or with several
projects/shared/boundaries/*.md       boundaries: what projects and participants share
projects/shared/participants/*.md     participants shared across projects
```

muspel finds the realm from `--realm`, then `MUSPEL_REALM`, then a `muspel.toml` above the working directory, then
the user's realm. `muspel realm which` shows the choice. When no realm is found, say so and suggest
`muspel realm set <path>` for existing notes; never create a realm unless asked. `muspel realm init` starts
snapshots of the realm; run `--adopt` only after the user confirms the repo it prints holds their notes. Inside a
folder linked to a project
(`muspel project which`), commands that take a project default to it. Change a project's description with
`muspel project edit <project> --description <text>`, never by hand.

## Issue notes

```markdown
---
type: bug                 # bug | feature | task
subtype:                  # optional; feature: new | enhancement; task: maintenance | investigation
status: open              # open | done | wontfix
since: 2026-12-17         # date the issue entered its status
created: 2026-12-17       # never changes
evidence: [static]        # bugs only, at least one: static | observed | reproduced
plan: now                 # now | next | backlog
due: 2027-01-10           # optional; sets time_criticality, as does the epic's due date
parent: api:3             # optional; ref of the epic
blocked_by: [api:2]       # optional; refs of notes (issues), or URLs, this issue waits for
upstream: []              # issues and pull requests upstream that track the work
score:                    # three WSJF inputs; time_criticality comes from due. See scoring.md
  business_value: 3
  risk_reduction: 8
  job_size: 2
---

# Short title stating the problem or the goal
```

- Every issue has the same keys in the same order, epics included; a key that does not apply stays empty. A note in
  `projects/<p>/` belongs to `<p>` and keeps `projects: []`. A note in `projects/shared/` lists `projects: []` or
  at least two projects. One project means it belongs in that project's folder.
- Change status with `muspel issue close` and `muspel issue reopen`, not by hand: they also set `since`. A done issue's
  or epic's `## Outcome` holds one or two lines on what changed, written for someone who did not follow the work.
- Every issue and epic says what is true when it is done, in `## Done when`, before it gets a score.
  Write a state someone can check: "`muspel issue list --json` prints a `due` field for every issue", not "work on
  due dates". A bug states it in Symptom and Trigger instead: the actual and the expected behaviour, one line
  each, and at least one step that reproduces it. Its Verification says how to show the fix.
- An epic groups the issues that serve one outcome (`muspel issue new <title> --type epic [--due] [--score …]`): an
  issue of type `epic` in `projects/<p>/issues/`. It is never planned; its progress is its children's. Its score is
  business_value and risk_reduction, no job_size; its priority, BV + TC + RR, ranks it among epics only. An issue's
  `parent` is always an epic. When `forge` warns that a parent is an
  issue, suggest `muspel issue edit <issue> --type epic`, which changes the issue's type in place; run it only after the
  user agrees, and first move any work of the issue's own into a new issue under the epic.
- Write an epic only when its outcome has a `## Done when` of its own and takes at least three issues, each
  delivering a result of its own. "Every child is closed" holds for any group, so it is not an outcome.
  "Release api 1.0", done when 1.0 is tagged and its changelog lists every change since 0.9, is an epic.
  These are not:
  - Steps toward one result: one issue, with the steps in its body.
  - Two issues, one waiting for the other: two issues linked with `blocked_by`.
  - Findings from one source, such as "Findings from the api review": one issue per finding, each naming the
    source in its text.
  - Work that shares an area, such as "CI fixes": issues of their own, unless they serve one outcome.
- When an issue can only start after other work, set `blocked_by` with `muspel issue new --blocked-by`, or
  `muspel issue edit --append --blocked-by` to keep the blockers already set. Do it whenever a note's goal or steps say it needs another note's work ("reuses the delete command", "after
  api:14"): ranking reads only `blocked_by`, never the prose. Say in your reply which links you set.
  A blocked issue keeps its place by priority. `issue close` prints the issues it unblocks
  (`<project>: "<title>" unblocked`); tell the user. A blocker ranks at the
  priority of the most urgent issue waiting for it in the same or an earlier section (the roadmap's P shows `own (raised from
  <ref>)`; `issue list` shows `raised^` and names `<ref>` under LINKS), and before its waiters on a tie. Never plan an issue earlier than a blocker it waits for; `forge` warns about that. Ask the user whether
  to move the blocker up or the waiter down, and fix a `blocked_by` cycle that `forge` reports.
- A URL in `blocked_by` or `upstream` counts as open until `muspel forge --fetch` reads it as closed through `gh`
  or `twg`. Run `forge --fetch` when the user asks what is unblocked or whether linked work merged, and before
  planning or a report; tell the user what it reports, including unknown URLs and issues closed upstream. A closed
  blocker stays in `blocked_by` as history. Run `issue close` on an issue closed upstream only after the user
  agrees.
- Change frontmatter with `muspel issue edit|close|reopen|move|transfer`, never by hand: each validates before
  it writes; `--parent` and `--blocked-by` write the ref of the note they name. `parent` and `blocked_by` hold
  refs like `api:3`; links in a note's text stay markdown links to files.
- Delete a note with `muspel issue|epic delete`, only when it holds nothing worth keeping (noise). A note
  whose text matters elsewhere is merged instead: `muspel issue|epic merge <note> --into <other>`, then edit
  the appended `## Merged from` section into place. Never `rm` a note. Run `muspel forge` after either.
- When unsure whether a note is noise, ask the user, and name what each choice loses: a delete drops the note's
  text and its evidence folders and leaves no link to it; a merge keeps the text in the other note and repoints
  the links. A merge leaves the evidence folders where they are; `forge --check` then names them.
- Before a cleanup of several notes, show one table (note, delete or merge, into, reason) and wait for a yes
  before changing any of them.
- Change a note's title with `muspel issue edit <note> --title "<title>" --json`, never by hand: it
  renames the file and rewrites links inside the realm. muspel writes nothing outside the realm, so search the
  folders around it for the old file name from `removed` and fix those links yourself.

## Small work

There are no todos. A small job is one of three things:

- **Step**: its whole value is another issue's value (a review, a cleanup after a merge, a question to ask). Add it
  as a `- [ ] <action>` line under that issue's `## Steps`, creating the section after `## Done when` if missing.
- **Task**: it delivers a result of its own, or has to happen by a date. Write it as a task
  (`muspel issue new <title> --type task [--due]`) and score it; a due date sets its time_criticality.
- **Reminder**: a date with no result to check. It does not go in muspel; tell the user to put it in a calendar.

Rows of the Epics tables are `<project>:epics:<n>` and `epics:<n>`.

**Triage former todos.** A realm moved by `scripts/migrate_realm.py` holds its old todos as unscored tasks in the
backlog, so each open one is a draft. `forge` warns about each one whose parent is an issue. Show the user one
table (note, step, task or reminder, into, reason) and wait for a yes. Then, per approved row:

- step: add the `- [ ]` line to the parent's `## Steps`, remove the note from every `blocked_by` that names it
  (`muspel issue edit <waiter> --remove --blocked-by <note>`), then `muspel issue delete <note>`;
- task: score it (see Score); clear a parent that is an issue with `muspel issue edit <note> --parent ''`, and set
  `--blocked-by <parent>` instead when it waits for that issue;
- reminder: `muspel issue delete <note>`, after the user has it elsewhere.

A closed former todo stays a closed task; it needs only a one-line `## Outcome`.

## Drafts

A draft is an idea, a finding or an unknown that nobody has judged yet. It is an open issue in `issues/`, planned
in the backlog, that has no type or not every score input its type takes; muspel derives `draft` and never stores
it. The issue is ranked as soon as its last missing field is set. Rows of the Drafts table are
`<project>:drafts:<n>`; their Missing column, and `missing` in JSON, say what each lacks. A draft stays in the
backlog: `forge` and `issue edit --plan` refuse it in Now or Next, and `issue edit` refuses to clear a score input of an
issue in Now or Next; move it to the backlog first.

**Write a draft or an issue?** Write an issue when the work is understood: its type is clear, you can score it,
and a bug has at least `static` evidence. Write a draft for anything else: an idea, a hunch, a question, a
finding seen during other work, a design proposal not yet accepted. Search first
(`muspel issue search <words> --json`, `muspel issue list --status draft --json`), then
`muspel issue new "<title>" [-p <project>]` and add a few lines below the heading: what was seen or thought, and
where. Do not score it, type it or plan it.

**Capture during other work.** A finding or idea that is not part of the work at hand becomes a draft. Write it,
name it in one line of the reply, and go on with the work. Do not type or score it in the same turn.

**Triage drafts.** When the user asks, or the session-start hook reports drafts, read `muspel issue list --status draft --json`
and `muspel issue list --type epic --status draft --json`, and each draft. A draft that has a type and lacks only scores needs scoring (see Score), not a new type. Propose one action per draft in one table, with columns `#`, `ID`, `Title`, `Action`, `Why`:

| Action | When |
|---|---|
| type `bug` | A defect with a symptom you can state, and evidence for it: `--evidence static` or higher, only for what is shown |
| type `feature`, `new` or `enhancement` | An idea that adds or changes behaviour, and fits one issue: one outcome |
| type `task`, `maintenance` | Work that changes no behaviour: an upgrade, a cleanup |
| type `investigation` | An unknown that has to be answered before anyone can say what the work is |
| type `epic` | An idea that needs at least three issues for one outcome, or a design proposal (an RFC) accepted for work |
| merge into `<ref>` | An existing note already covers it: `muspel issue merge <draft> --into <note>` |
| delete | Not worth doing, already done, or no longer true |
| keep | Not enough is known to judge it; say what would settle it |

Apply only the rows the user approves; triage is a planning decision.

**Type.** For each approved row:

1. Retitle first if the title does not follow the title rule below: `muspel issue edit <draft> --title "<title>"`.
2. `muspel issue edit <draft> --type <type> [--plan <now|next|backlog>] [--score NAME=VALUE]… [--due YYYY-MM-DD]`.
   It edits the note in place. For an issue, give the scores (see Score) and the plan the user approved; Now or Next
   needs the full score. A bug also needs `--evidence` with what was shown. For an epic, its business_value and
   risk_reduction and `--due`, no plan.
3. Rewrite the body into the sections of its kind (for a bug: Symptom, Trigger, Mechanism and the rest; for an
   epic: Goal and Done when), keeping every fact the draft held.
4. For an epic, write its first child issues with `--parent <epic>`, or list them in the epic if the user wants
   to plan them later.

An RFC or design proposal starts as a draft: its title names the proposal, its body says what it would change
and links the design document. Make it an epic when the user accepts the proposal; the epic links the
document, and the work is planned as its child issues.

## Workflows

**Write down work.** First check for a note that already covers it: `muspel issue search <words> --json`. Then
run `muspel issue new "<title>" --type <type|subtype> [-p <project>]` and fill the sections, starting with
`## Done when` (for a bug, Symptom and Trigger). A bug needs the evidence that is actually known:
`muspel issue new "<title>" --type bug --evidence static`. Score it (below).

**Write the title.** The title names the note in every table, and its first 80 characters, after the note's id,
become the file name. Keep
it under 80 characters, about twelve words, and make it say what the note is about without the body:

- Bug: the symptom, as a statement of what is broken. "Note file names are cut in the middle of a word", not
  "Fix slugify".
- Feature or task: the outcome, in the imperative. "Document the --json output format".
- Epic: the goal. "Release muspel 0.1.0".
- Name the exact command, field or identifier. Leave out the project name, since the folder gives it, and openers
  such as "Investigate", "Issue with" or "Problem:".

**Keep one issue per outcome.** An issue is one cohesive change that delivers one result someone notices: a fixed
bug, a usable feature. The commits it takes are steps in its Fix direction or Proposal, not issues of their own.
Split only when parts deliver results on their own, each worth closing even if the other parts never happen. If so:

- Write one note per such part, scored on its own impact, not the goal's.
- Several symptoms of one root cause stay one bug: never cut a Mechanism chain apart.
- A step whose whole value is another note's value is a `- [ ]` line under that note's `## Steps`, not an issue.
- Put three or more parts under one epic; two parts need no epic. Set `blocked_by` where one part must wait for
  another.
- Show the proposed split to the user before writing more than one note.

**Score.** You score, not the user, with WSJF. Score only a note that says what is true when it is done
(`## Done when`; for a bug, Symptom and Trigger): without it, job_size and business_value are guesses. If the
note has none, write it first; `forge` warns about each open note without one. If the user cannot say what is
true at the end, leave the note unscored and ask whether it is an investigation (done when its question is
answered), findings to split into issues, or a draft. A finding or feature found during other work that has no
outcome yet is written as a draft (`issue new <title>`), and becomes an issue or epic once its Done when can be
stated.
Read [scoring.md](scoring.md), pick each input from its anchors, and set them together, on
`muspel issue new` or later on `muspel issue edit <issue>`: `--score business_value=3 --score risk_reduction=8
--score job_size=2`. Ask "is there a deadline?" and set `--due YYYY-MM-DD` when there is one; time_criticality
comes from it. An epic takes business_value and risk_reduction only, on `muspel issue new --type epic` or `muspel issue edit`.
When the issue has an epic, show the epic's score next to yours as context (`muspel issue list --type epic --json`), but score
the issue on its own: the epic's importance does not raise its children. When you cannot place an input, write in
the note what you are unsure
about and ask the user in your reply. Never ask about scores you are sure of. An issue with a partial score is a
draft until the rest is set. `muspel issue list --status draft` lists what is left.

**Rescore.** Scores are set when a note is written and drift. When the user asks to rescore or re-evaluate
scores, review one slice at a time: one project's Now and Next (`muspel issue list -p <project> --plan now --json`,
then `--plan next`), or the top N of its Backlog. Read each note, not only its title. A note without a Done when gets
one first, as in Score. Unscored notes in the slice get first scores.

1. Compare notes in pairs, "is api:14 worth more than api:9?", not each on its own, so values don't bunch at 2
   and 3.
2. Per note, look for a missing `blocked_by`: another note that its steps name. In the table's deadline column,
   give each note its own entry: the date if the note names one, "?" if a deadline is plausible but unknown, "—"
   if none applies. The user answers the "?" rows with their OK.
3. Show one table: ref, title, old and new inputs, priority before and after, deadline, and the reason. Change
   nothing before the user's OK. They may accept all rows, name the rows to apply, or correct a value.
4. Apply only the approved rows with `muspel issue edit <issue> --score …`, plus `--due` and `--append --blocked-by`
   where approved. When `forge` reports a stored time_criticality as no longer read, drop it in the same edit
   with `--score time_criticality=`. Run `muspel forge` and show the rank changes it prints.

**Triage review findings.** Search first; add to an existing note rather than writing a duplicate. Every finding
becomes a note when the review is written, so none waits in a table. Write a bug when the actual and expected
behaviour and a trigger are known, with evidence set honestly: `static` for code reading, `observed` for seen
once, `reproduced` for on demand. A hypothesis nobody has checked is a draft. Add evidence as it comes in:
`--append --evidence observed`. A bug's evidence is enough to file it with `reproduced`, or with `static` and `observed`
together. The review keeps its table and links each row to its note, and each note names the review as its source.
Findings from one review are not an epic; move a note that belongs elsewhere with `muspel issue transfer`.

**Resolve a reference.** `api:14` is note 14 of project api, whatever its kind, and never changes: use it when you
name a note to the user or in a commit. `muspel issue show api:14`. A rank (`api:now:1`, `now:2`) is valid only for
the roadmap as last generated. Never count rows yourself. A note written by hand gets its id at the next
`muspel forge`.

**Plan.** Read `muspel issue list --json --plan now` and `--plan next`. Priority orders the list but does not decide:
a deadline or a dependency overrides it. For a quarter, add up the job_size of the chosen issues as a rough
load and compare it with the time available. Move issues between sections with `muspel issue edit <issue> --plan <now|next|backlog>`.

When the user asks what to do next, answer with one table in the order you recommend, then one line on what can
wait. Columns: `#`, `ID` (`<project>:<id>`), `Title`, `P`, and "Why here": one short reason, such as a dependency, a
deadline or reuse of earlier work. For example:

| # | ID | Title | P | Why here |
|---|---|---|---|---|
| 1 | api:14 | Retry failed webhooks | 4 | Unblocks api:9 and api:12 |
| 2 | api:9 | Show webhook delivery status | 3 | Needs the retry state from api:14 |

**Change impact analysis.** Before you settle the fix direction for a change in a participant that provides a
boundary, such as a library, a firmware or a protocol, and whenever the user asks what a change affects:

1. Run `muspel graph consumers <participant> --json`, or `--boundary NAME` when the change is to one boundary. If
   nothing is reached, say that muspel knows no consumer; that does not mean none exists.
2. Write `## Impact` in the root issue, the issue in the project where the change lands, with one row per reached
   participant:

   | Participant | Path | Verdict | Evidence |
   |---|---|---|---|
   | web | lib ─lib→ web | behaviour changes | `src/cart.c:88` relies on the old default |
   | end-users | lib ─lib→ web ─ui→ end-users | tell | support: totals now round down |

   - A repo or project: fetch the default branch of each of its repos, not the local checkout; search for what the
     change touches (symbols, settings, messages) and read the call sites. Give one verdict with `file:line`:
     `not used`, `used, no effect`, `behaviour changes`, `change needed` or `could not determine`.
   - A declared participant: a `tell` step naming who to tell, from its participant file.
   - A participant judged `not used` or `used, no effect` ends its branch; give the participants below it one line
     saying why.
   - Copy the command's `warnings` under the table as they are.
3. For each `behaviour changes` or `change needed`, write an issue in that participant's project, `blocked_by` the
   root, closed with that project's bump: the fix lands in `lib:3`, and `api:12` and `web:7` wait for it. A defect
   in a library is never one issue in `shared`.
4. When a consumer the map lacked turns up, here or later in a bug report, a review or a bump, add it to the
   boundary file in the same turn and say so in the root issue.

Neither you nor muspel searches globally for consumers, and there is no check rule per class.

**Close.** `muspel issue close <issue>` sets the status and `since` and adds an empty `## Outcome`; fill it.
`muspel issue close <issue> --wontfix` closes without one; write the reason in the note. `muspel issue reopen <issue>`
reverses either. `<issue>` is a reference or a note path, everywhere.

**File upstream.** File an issue on a tracker only after the user's clear yes in the chat to the repo, title and
body you showed; it covers that text only. Then record the link with
`muspel issue edit <issue> --append --upstream <url>`.

**Report done work.** Turn "last quarter" or "this year" into dates, run
`muspel history [-p <project>] --since YYYY-MM-DD --until YYYY-MM-DD --json`, and write the report from it: group by
project and epic, lead with outcomes, not issue counts. For a status report, add `muspel issue list --json --plan now`
for work in progress and `--plan next` for what comes next. For repos on github.com, `gh` can add merged PRs and release tags.

**End of a turn that changed notes.** Run `muspel forge`. It checks the notes first: on an error it lists the errors
and writes nothing, so fix each one and run it again. After the files it
rewrote, it prints one line per rank change (`api: "Title" next:2 -> now:1`, `new -> backlog:3`, `now:1 -> done`).
Tell the user those lines, or that no rank moved. The Stop hook sends you back when you forget.
Give `forge -m "<why>"` the reason for the turn's changes, such as "Record the decisions of the api review"; it
goes in the body of the snapshots it takes.

**Snapshots.** A realm made by `muspel realm init` keeps snapshots: muspel commits each command's files, your hand
edits at the end of each turn, and edits made outside muspel at the next `forge`. Never commit in such a realm
yourself. Change note text with Edit or Write, never with shell redirection or `sed`: only those edits count as
your turn's. To see or bring back earlier text, use `muspel issue show <note> --at <when>` and
`muspel issue restore <note> [--at <when>]`; a restore of a note that exists brings back only its body.
`muspel log`, `muspel issue log <note>` and `muspel issue diff <note> [--since <when>]` show what changed and when;
use them, not `git log`, when the user asks what happened to a note.

A realm without snapshots that sits in a larger git repo is committed by hand: name exactly the files
your commands changed, from `written` and `removed` in each writing command's `--json`, plus the notes you edited
yourself.

## Boundaries

A boundary is something participants share that a change can break, in `projects/shared/boundaries/<name>.md`:
frontmatter `class` (`code`, `protocol`, `service`, `ui` or `data`), `providers`, `consumers` and an optional
`spec` link, then prose on what it covers. A participant is a project, a repo (URL, or its last part when unique),
a shared participant (`projects/shared/participants/<name>.md`) or a project's own (`<project>:<name>`, in
`projects/<project>/participants/<name>.md`, with its `repos`). A participant file says who it is and who to tell
about a change. The README's Boundaries section has the details.

- Boundaries are optional. Write one only when the user asks, or agrees to your proposal after a change crossed a
  boundary nobody had written down. Write boundary and participant files by hand; there is no command for them yet.
- `protocol` is how messages travel; `data` is what they carry or what is stored. A change to units or a schema
  is a `data` change even when the wire format stays.
- `muspel graph consumers <participant> --json` lists what a change reaches, with the path to each;
  `muspel graph providers <participant> --json` lists what a participant relies on. `--depth 1` gives the direct
  ones, `--boundary NAME` starts at a boundary. A change goes on through `code` boundaries and repos and stops at
  the first boundary of another class; when a consumer must change its own interfaces in answer, run the walk again
  from it. Pass the `warnings` of the output on to the user. Before a fix
  direction for a change in a provider, follow Change impact analysis under Workflows.
- `forge --check` warns where a consumer is likely missing: a boundary with no providers or consumers, a
  participant on no boundary, a project provider without the project consumer its sibling has. Tell the user; they
  add the consumer or keep the warning. Never silence it by removing a declaration.

## Evidence and references

Write evidence where it belongs from the start, never in a folder outside the realm. A note lists its evidence
under `## Evidence`, one line per item: level, date and where seen, the claim, the reference.

| Kind | Write it as | Supports |
|---|---|---|
| Code | A line: repo, commit, `path:line`, a short quote if it helps. Never a copied snippet | `static` |
| Document: datasheet, spec, standard, design doc | A line: document, revision, section, page, the quote; link the copy in `references/` when there is one | `static` |
| Run record: log, trace, bench result, photo | Files in `projects/<p>/evidence/<id>-<topic>/`, with the script or steps that made them | `observed`; `reproduced` when the script or steps repeat it |
| Field report: crash report, support ticket, a colleague's report | A line with the link and date | `observed` |
| Analysis | A `.md` file in `evidence/`, citing the items above | Only what it cites |

```markdown
- observed 2026-12-20, bench unit 3, firmware 2.4.1: webhooks stop after 30 s: [run.log](../evidence/14-retry-timeout/run.log)
```

- Name an evidence folder `<id>-<topic>` after the note that produced it; other notes link to it. Use a topic-only
  name only for material no single note owns.
- Put external documents in `projects/<p>/references/`, or `projects/shared/references/` when several projects use
  them, named by document and revision. Keep a copy only when the source can change or disappear.
- Before filing upstream, state each record's result in the issue text: reviewers cannot open the realm.
- When `forge` warns about an evidence folder whose id is no note, ask the user whether to rename it to the note
  that now holds the work or delete it.

## Findings

`[findings] capture` in `muspel.toml` sets what happens to findings: defects, risks and open questions that come
up during any work, not only planning.

- `always` (default): before the turn ends, write each finding to a note and each decision to the note it
  concerns. A finding nobody has judged yet is a draft (see Drafts). Search the realm for an existing note first. Say in the reply where it was written.
- `ask`: at the end of the turn, list the findings that are not in a note yet and offer to write them.
- `off`: no rule.

## Hooks

The plugin runs four hooks. Each does nothing when `muspel` is not on `PATH`; then tell the user to install it
(`uv tool install git+https://github.com/orjangj/muspel`).

- `muspel hook session-start` adds the realm, the current repo's project and its Now list, the boundaries it
  provides with their direct consumers, and the findings rule to the session. When it names boundaries, follow
  Change impact analysis before you choose a fix direction for a change here.
- `muspel hook post-edit` reports errors in the note just edited, and edits inside a generated block or
  `HISTORY.md`; fix the note, or undo the edit and change the issue notes instead. In a realm with snapshots it
  also notes the file for the turn's snapshot.
- `muspel hook stop` reports roadmaps that are out of date; run `muspel forge` and pass on the rank changes it prints.
  Otherwise it commits the turn's hand edits as one snapshot.
- `muspel hook session-end` commits the hand edits the session left, such as those of an interrupted turn.
