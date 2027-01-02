# JSON output

Every muspel command that lists or reports something takes `--json` and prints one JSON document to stdout. Scripts
and AI agents read this rather than the tables, which change shape to fit the terminal.

The examples below run against one small realm: projects `shop` and `web`, an epic, four open issues (one blocked,
one a task with a due date), one issue closed this month and one closed over a year ago. The date is 2026-12-17. A
test runs every example and compares its output with this page, so the page always matches the code.

## Version

Every document starts with `"version"`. The number goes up when a key is removed or renamed, or when a value
changes meaning. A new key does not raise it, so a reader should ignore keys it does not know.

For example, version 4 came when `tree list` became `realm list` and its key `trees` became `realms`; every
document went to 4 together. When `effective_priority` was added to issue rows, the version stayed at 4. Version 5
came when unset values became `null`, as the next section describes. Version 6 came when drafts became issues: the
`drafts` lists are gone, and a draft is an issue or epic row with `"draft": true`. Version 7 came when epics
became issues of type `epic`: issue and epic rows share one shape, epics are rows of `issues`, and the `epics` and
`todos` keys are gone. Version 8 came when `upstream` became a list of URLs, `[]` when unset, and the filing aids
went: issue rows lost `ready_to_file` and `file_to`, and project rows lost `trackers`. Version 9 came when `parent`
and `blocked_by` began to name notes by ref, such as `"shop:1"`, in place of a path relative to the note; a URL in
`blocked_by` stays a URL.

## Unset and empty values

A value that is not set is `null`: an issue with no due date has `"due": null`, never `"due": ""`. A list that is
empty is `[]`: an issue that waits for nothing has `"blocked_by": []`, never `null`. Every row of a kind has the
same keys, so a reader can index a row without checking that the key is there. An epic row has `null`, `false` or
`[]` for the keys that do not apply to an epic, such as `plan` and `blocked_by`.

This holds for frontmatter fields the note leaves empty or leaves out, and for the values muspel works out, such as
`effective_due` and `outcome`.

## Paths

Every document names its realm in `"realm"`, an absolute path. A note's `path` is relative to the realm: join the
two to open the note. The files a command wrote or deleted, in `written` and `removed`, and the paths in
`issue transfer` and `issue edit`, are absolute. Files git ignores, such as traces in an evidence folder that
`issue transfer` moves, are not listed. This page shows the realm as `~/notes`.

## Notes

Issues and epics share one row shape, used by every command that lists them. An epic is the row with
`"type": "epic"`.

A draft is an open issue or epic that is not ranked yet: it has no `type`, or not every score input its type
takes. Its `status` stays `"open"`, as stored; `draft` says it is one, and `missing` says what it lacks. A task
with only `business_value` set has `"missing": ["risk_reduction", "job_size"]`; a note with no type and no score
has `["type", "score"]`.

### Rows

| Key | Meaning |
|---|---|
| `path`, `project`, `ref`, `title` | Where the note is, and its stable reference `<project>:<id>` |
| `done`, `total` | For an epic, its closed children and all its children; `null` for any other issue |
| `priority` | The note's own priority from its scores; `null` while it is a draft. An epic's is its cost of delay: business value + time criticality + risk reduction |
| `draft`, `missing` | Whether it is a draft, and what it lacks: `type`, then `score` or the score inputs not set; `[]` for a ranked or closed issue |
| `time_criticality` | Worked out from `effective_due` today; not stored |
| `effective_due` | The due date it is ranked by: its own `due`, its epic's, or the earlier of both. An epic's is its own `due` |
| `effective_priority` | The priority it ranks by: its own, or a higher one it inherits because an issue in the same or an earlier section waits for it. An epic's is its `priority` |
| `raised_by` | The ref of the issue it inherits from; `null` when it ranks by its own priority, and always for an epic |
| `blocked`, `open_blockers` | Whether it waits for open work, and the `blocked_by` entries that are still open; `false` and `[]` for an epic |
| `open_blocker_refs` | The same open blockers as a list names them: `<project>:<id>` for a note, the last part of a URL (`#12` for a number) |
| `outcome` | The text of its `## Outcome` section; `null` when the section is missing or empty |
| `id`, `type`, `subtype`, `status`, `since`, `created`, `evidence`, `plan`, `due`, `parent`, `blocked_by`, `upstream`, `score`, `projects` | The frontmatter as written; `score` is an object of the inputs given, and `upstream` a list of URLs, also when the note holds one URL as before version 8 |

`muspel history` adds `epic`, the title of the epic the issue was closed under, or `null`.

With `--children`, an epic row adds `children`, the epic's issues by section and rank. A child row is an issue
row with `kind` (`issue`) first.

## Lists

`muspel issue list` gives the issues in rank order, by project. Its filters (`--plan`, `--status`, `--type` and the
rest) choose the rows; they do not change the row shape.

```console
$ muspel issue list -p shop --plan now --json
{
  "version": 9,
  "realm": "~/notes",
  "issues": [
    {
      "path": "projects/shop/issues/2-cart-total-ignores-discounts.md",
      "project": "shop",
      "ref": "shop:2",
      "title": "Cart total ignores discounts",
      "done": null,
      "total": null,
      "priority": 8.0,
      "time_criticality": 5,
      "effective_due": "2027-01-10",
      "draft": false,
      "missing": [],
      "blocked": false,
      "open_blockers": [],
      "outcome": null,
      "id": 2,
      "type": "bug",
      "subtype": null,
      "projects": [],
      "status": "open",
      "since": "2026-12-17",
      "created": "2026-12-17",
      "evidence": [
        "reproduced"
      ],
      "plan": "now",
      "due": "2027-01-10",
      "parent": "shop:1",
      "blocked_by": [],
      "upstream": [],
      "score": {
        "business_value": 8,
        "risk_reduction": 3,
        "job_size": 2
      },
      "open_blocker_refs": [],
      "effective_priority": 8.0,
      "raised_by": null
    }
  ]
}
```

`muspel issue search` finds issues by title or body. Its rows are issue rows.

```console
$ muspel issue search invoice --json
{
  "version": 9,
  "realm": "~/notes",
  "issues": [
    {
      "path": "projects/shop/issues/3-pay-by-invoice.md",
      "project": "shop",
      "ref": "shop:3",
      "title": "Pay by invoice",
      "done": null,
      "total": null,
      "priority": 1.4,
      "time_criticality": 1,
      "effective_due": null,
      "draft": false,
      "missing": [],
      "blocked": true,
      "open_blockers": [
        "shop:2"
      ],
      "outcome": null,
      "id": 3,
      "type": "feature",
      "subtype": null,
      "projects": [],
      "status": "open",
      "since": "2026-12-17",
      "created": "2026-12-17",
      "evidence": [],
      "plan": "backlog",
      "due": null,
      "parent": null,
      "blocked_by": [
        "shop:2"
      ],
      "upstream": [],
      "score": {
        "business_value": 5,
        "risk_reduction": 1,
        "job_size": 5
      },
      "open_blocker_refs": [
        "shop:2"
      ],
      "effective_priority": 1.4,
      "raised_by": null
    }
  ]
}
```

`muspel issue list --type epic` gives the epics by priority, then by due date, as rows of `issues`.

```console
$ muspel issue list --type epic --children --json
{
  "version": 9,
  "realm": "~/notes",
  "issues": [
    {
      "path": "projects/shop/issues/1-checkout-rework.md",
      "project": "shop",
      "ref": "shop:1",
      "title": "Checkout rework",
      "done": 0,
      "total": 1,
      "priority": null,
      "time_criticality": 3,
      "effective_due": "2027-02-01",
      "draft": true,
      "missing": [
        "score"
      ],
      "blocked": false,
      "open_blockers": [],
      "outcome": null,
      "id": 1,
      "type": "epic",
      "subtype": null,
      "projects": [],
      "status": "open",
      "since": "2026-12-17",
      "created": "2026-12-17",
      "evidence": [],
      "plan": null,
      "due": "2027-02-01",
      "parent": null,
      "blocked_by": [],
      "upstream": [],
      "score": null,
      "open_blocker_refs": [],
      "effective_priority": null,
      "raised_by": null,
      "children": [
        {
          "kind": "issue",
          "path": "projects/shop/issues/2-cart-total-ignores-discounts.md",
          "project": "shop",
          "ref": "shop:2",
          "title": "Cart total ignores discounts",
          "done": null,
          "total": null,
          "priority": 8.0,
          "time_criticality": 5,
          "effective_due": "2027-01-10",
          "draft": false,
          "missing": [],
          "blocked": false,
          "open_blockers": [],
          "outcome": null,
          "id": 2,
          "type": "bug",
          "subtype": null,
          "projects": [],
          "status": "open",
          "since": "2026-12-17",
          "created": "2026-12-17",
          "evidence": [
            "reproduced"
          ],
          "plan": "now",
          "due": "2027-01-10",
          "parent": "shop:1",
          "blocked_by": [],
          "upstream": [],
          "score": {
            "business_value": 8,
            "risk_reduction": 3,
            "job_size": 2
          },
          "open_blocker_refs": [],
          "effective_priority": 8.0,
          "raised_by": null
        }
      ]
    }
  ]
}
```

`muspel issue list --status draft` gives the drafts that are not epics, in rank order, and `muspel issue list
--type epic --status draft` the draft epics.

```console
$ muspel issue list --status draft --json
{
  "version": 9,
  "realm": "~/notes",
  "issues": [
    {
      "path": "projects/shop/issues/7-gift-cards.md",
      "project": "shop",
      "ref": "shop:7",
      "title": "Gift cards",
      "done": null,
      "total": null,
      "priority": null,
      "time_criticality": 1,
      "effective_due": null,
      "draft": true,
      "missing": [
        "type",
        "score"
      ],
      "blocked": false,
      "open_blockers": [],
      "outcome": null,
      "id": 7,
      "type": null,
      "subtype": null,
      "projects": [],
      "status": "open",
      "since": "2026-12-17",
      "created": "2026-12-17",
      "evidence": [],
      "plan": "backlog",
      "due": null,
      "parent": null,
      "blocked_by": [],
      "upstream": [],
      "score": null,
      "open_blocker_refs": [],
      "effective_priority": null,
      "raised_by": null
    },
    {
      "path": "projects/web/issues/1-slow-product-page.md",
      "project": "web",
      "ref": "web:1",
      "title": "Slow product page",
      "done": null,
      "total": null,
      "priority": null,
      "time_criticality": 1,
      "effective_due": null,
      "draft": true,
      "missing": [
        "score"
      ],
      "blocked": false,
      "open_blockers": [],
      "outcome": null,
      "id": 1,
      "type": "task",
      "subtype": null,
      "projects": [],
      "status": "open",
      "since": "2026-12-17",
      "created": "2026-12-17",
      "evidence": [],
      "plan": "backlog",
      "due": null,
      "parent": null,
      "blocked_by": [],
      "upstream": [],
      "score": null,
      "open_blocker_refs": [],
      "effective_priority": null,
      "raised_by": null
    }
  ]
}
```

`muspel list` gives epics and issues in one `issues` list: for each project its epics as `issue list --type epic`
orders them, then its issues as `issue list` does. Drafts are among them. `--sort` orders the whole list.

```console
$ muspel list -p web --json
{
  "version": 9,
  "realm": "~/notes",
  "issues": [
    {
      "path": "projects/web/issues/1-slow-product-page.md",
      "project": "web",
      "ref": "web:1",
      "title": "Slow product page",
      "done": null,
      "total": null,
      "priority": null,
      "time_criticality": 1,
      "effective_due": null,
      "draft": true,
      "missing": [
        "score"
      ],
      "blocked": false,
      "open_blockers": [],
      "outcome": null,
      "id": 1,
      "type": "task",
      "subtype": null,
      "projects": [],
      "status": "open",
      "since": "2026-12-17",
      "created": "2026-12-17",
      "evidence": [],
      "plan": "backlog",
      "due": null,
      "parent": null,
      "blocked_by": [],
      "upstream": [],
      "score": null,
      "open_blocker_refs": [],
      "effective_priority": null,
      "raised_by": null
    }
  ]
}
```

`muspel project list` gives each project's description, repos, the folders linked to it on this machine
(`paths`), and its open issues: `open` in all, then per section.

```console
$ muspel project list --json
{
  "version": 9,
  "realm": "~/notes",
  "projects": [
    {
      "name": "shared",
      "description": "Issues that belong to no project, or to several.",
      "repos": [],
      "paths": [],
      "open": 0,
      "drafts": 0,
      "now": 0,
      "next": 0,
      "backlog": 0
    },
    {
      "name": "shop",
      "description": "Web shop",
      "repos": [],
      "paths": [],
      "open": 4,
      "drafts": 2,
      "now": 1,
      "next": 0,
      "backlog": 2
    },
    {
      "name": "web",
      "description": "Public website",
      "repos": [],
      "paths": [],
      "open": 1,
      "drafts": 1,
      "now": 0,
      "next": 0,
      "backlog": 0
    }
  ]
}
```

## Reports

`muspel log --json` and `muspel issue log --json` give `entries`, newest first. Each entry is a snapshot or a run
of them folded together: `commit` is the newest snapshot's id, `commits` every id in the entry, newest first,
`first` and `last` the times of the oldest and newest, `subject` the message's first line, `session` the Claude
Code session or `null`, and `notes` the references of the notes the entry touched. With `--all` each entry holds
one snapshot.

`muspel history` gives the closed issues, newest first. `since` and `until` are the dates asked for, or `null`.
Issues closed as won't fix are left out unless `--wontfix` is given.

```console
$ muspel history -p shop --json
{
  "version": 9,
  "realm": "~/notes",
  "since": null,
  "until": null,
  "issues": [
    {
      "path": "projects/shop/issues/5-upgrade-the-database-driver.md",
      "project": "shop",
      "ref": "shop:5",
      "title": "Upgrade the database driver",
      "done": null,
      "total": null,
      "priority": null,
      "time_criticality": 1,
      "effective_due": null,
      "draft": false,
      "missing": [],
      "blocked": false,
      "open_blockers": [],
      "outcome": "Driver 4.2 in production; connection errors gone.",
      "id": 5,
      "type": "task",
      "subtype": null,
      "projects": [],
      "status": "done",
      "since": "2026-12-10",
      "created": "2026-12-01",
      "evidence": [],
      "plan": "backlog",
      "due": null,
      "parent": null,
      "blocked_by": [],
      "upstream": [],
      "score": null,
      "epic": null
    }
  ]
}
```

## Graph

`muspel graph consumers` and `muspel graph providers` give a walk of the boundaries. `start` is the participant or
`{"boundary": name}` asked for, `direction` is `consumers` or `providers`, and `depth_limit` is the `--depth` given,
or `null`. `participants` describes every participant the document names, by id: a repo by its URL, a project by
its name, a declared participant by its file name or as `<project>:<name>`. Its `kind` is `repo`, `project` or
`declared`.

`reached` has one row per participant the walk reaches, sorted by `depth`, the number of hops on its shortest path, then by id.
`paths` holds the shortest path through each boundary the participant is reached by, which can be longer than `depth`, each hop in full: an edge
(`hop: "edge"`, with its `boundary`, `class`, `provider`, `consumer`, and `source`: `boundary` for a boundary
file, `uses` for a project's `uses`) or a part hop (`hop: "part"`, a repo and the project or participant whose
`repos` list it). Among paths of one length, the one from the first participant by id is shown. `also_via` lists
each other participant a hop into this one comes from, with that hop's `boundary` (`null` for a part hop): the
ways in the paths leave out.
`warnings` are the `forge --check` warnings about the boundaries on the walk.

```console
$ muspel graph consumers shop --json
{
  "version": 9,
  "realm": "~/notes",
  "start": {
    "participant": "shop"
  },
  "direction": "consumers",
  "depth_limit": null,
  "participants": {
    "shop": {
      "kind": "project",
      "repos": []
    },
    "end-users": {
      "kind": "declared",
      "project": null,
      "file": "projects/shared/participants/end-users.md",
      "extends": null,
      "repos": []
    },
    "web": {
      "kind": "project",
      "repos": []
    }
  },
  "reached": [
    {
      "participant": "end-users",
      "depth": 1,
      "also_via": [],
      "paths": [
        [
          {
            "hop": "edge",
            "boundary": "checkout",
            "class": "service",
            "provider": "shop",
            "consumer": "end-users",
            "source": "boundary"
          }
        ]
      ]
    },
    {
      "participant": "web",
      "depth": 1,
      "also_via": [],
      "paths": [
        [
          {
            "hop": "edge",
            "boundary": "checkout",
            "class": "service",
            "provider": "shop",
            "consumer": "web",
            "source": "boundary"
          }
        ]
      ]
    }
  ],
  "warnings": []
}
```

## Changes

`muspel forge` gives the generated files that changed (`changed`, relative) and the notes it deleted at the end of
their retention period. `moves` lists each note whose roadmap rank changed: `from` and `to` are `<section>:<rank>`,
or `new` for a note not on the roadmap before, or the status of a note that left it. `numbered` lists the notes it
gave an id. `repaired` lists each link in a note's text to a renamed note that it pointed at the note's new file:
`path` is the note that holds the link, `from` and `to` the link's old and new target. With `--check` it changes
nothing and `check` is `true`.

`forge` checks the notes first. `issues` counts the notes it read, and `findings` gives each error and warning with its level. An error, or with `--strict` a warning, stops
it: it then writes nothing, `check` is `true` and it exits with 1.

`snapshots` lists the snapshots `forge` took, oldest first, each with its `commit` and `subject`: the hand edits
of the session that runs it, then edits made outside muspel, then the files it wrote. It is `null` when the realm
keeps no snapshots or when `forge` wrote nothing because of `--check` or an error. A snapshot that failed is left
out, with a warning on stderr.

```console
$ muspel forge --json
{
  "version": 9,
  "realm": "~/notes",
  "check": false,
  "issues": 7,
  "errors": 0,
  "warnings": 2,
  "findings": [
    {
      "path": "projects/shop/issues/6-drop-the-old-export.md",
      "level": "warning",
      "message": "closed more than 365 days ago (expired); `muspel forge --prune` deletes it"
    },
    {
      "path": "projects/web/issues/1-slow-product-page.md",
      "level": "warning",
      "message": "no `## Done when`: say what is true when it is done"
    }
  ],
  "changed": [
    "projects/shared/ROADMAP.md",
    "projects/shared/HISTORY.md",
    "projects/shop/ROADMAP.md",
    "projects/shop/HISTORY.md",
    "projects/web/ROADMAP.md",
    "projects/web/HISTORY.md",
    "ROADMAP.md"
  ],
  "deleted": [],
  "linked_from": {},
  "evidence": {},
  "moves": [
    {
      "project": "shop",
      "title": "Checkout rework",
      "path": "projects/shop/issues/1-checkout-rework.md",
      "from": "new",
      "to": "drafts:1"
    },
    {
      "project": "shop",
      "title": "Gift cards",
      "path": "projects/shop/issues/7-gift-cards.md",
      "from": "new",
      "to": "drafts:2"
    },
    {
      "project": "shop",
      "title": "Cart total ignores discounts",
      "path": "projects/shop/issues/2-cart-total-ignores-discounts.md",
      "from": "new",
      "to": "now:1"
    },
    {
      "project": "shop",
      "title": "Renew the TLS certificate",
      "path": "projects/shop/issues/4-renew-the-tls-certificate.md",
      "from": "new",
      "to": "backlog:1"
    },
    {
      "project": "shop",
      "title": "Pay by invoice",
      "path": "projects/shop/issues/3-pay-by-invoice.md",
      "from": "new",
      "to": "backlog:2"
    },
    {
      "project": "web",
      "title": "Slow product page",
      "path": "projects/web/issues/1-slow-product-page.md",
      "from": "new",
      "to": "drafts:1"
    }
  ],
  "numbered": [],
  "repaired": [],
  "written": [
    "~/notes/projects/shared/ROADMAP.md",
    "~/notes/projects/shared/HISTORY.md",
    "~/notes/projects/shop/ROADMAP.md",
    "~/notes/projects/shop/HISTORY.md",
    "~/notes/projects/web/ROADMAP.md",
    "~/notes/projects/web/HISTORY.md",
    "~/notes/ROADMAP.md"
  ],
  "removed": [],
  "snapshots": null
}
```

`muspel forge --prune` also deletes closed notes past the retention period, with their evidence folders.
`deleted` lists the notes, `evidence` gives the folders deleted with each note that has any, and `linked_from`
gives, for each note that other files link to, those files; a link into the note's evidence counts. With `--check`
it deletes nothing.

```console
$ muspel forge --prune --json
{
  "version": 9,
  "realm": "~/notes",
  "check": false,
  "issues": 6,
  "errors": 0,
  "warnings": 2,
  "findings": [
    {
      "path": "projects/shop/issues/6-drop-the-old-export.md",
      "level": "warning",
      "message": "closed more than 365 days ago (expired); `muspel forge --prune` deletes it"
    },
    {
      "path": "projects/web/issues/1-slow-product-page.md",
      "level": "warning",
      "message": "no `## Done when`: say what is true when it is done"
    }
  ],
  "changed": [
    "projects/shared/ROADMAP.md",
    "projects/shared/HISTORY.md",
    "projects/shop/ROADMAP.md",
    "projects/shop/HISTORY.md",
    "projects/web/ROADMAP.md",
    "projects/web/HISTORY.md",
    "ROADMAP.md"
  ],
  "deleted": [
    "projects/shop/issues/6-drop-the-old-export.md"
  ],
  "linked_from": {},
  "evidence": {},
  "moves": [
    {
      "project": "shop",
      "title": "Checkout rework",
      "path": "projects/shop/issues/1-checkout-rework.md",
      "from": "new",
      "to": "drafts:1"
    },
    {
      "project": "shop",
      "title": "Gift cards",
      "path": "projects/shop/issues/7-gift-cards.md",
      "from": "new",
      "to": "drafts:2"
    },
    {
      "project": "shop",
      "title": "Cart total ignores discounts",
      "path": "projects/shop/issues/2-cart-total-ignores-discounts.md",
      "from": "new",
      "to": "now:1"
    },
    {
      "project": "shop",
      "title": "Renew the TLS certificate",
      "path": "projects/shop/issues/4-renew-the-tls-certificate.md",
      "from": "new",
      "to": "backlog:1"
    },
    {
      "project": "shop",
      "title": "Pay by invoice",
      "path": "projects/shop/issues/3-pay-by-invoice.md",
      "from": "new",
      "to": "backlog:2"
    },
    {
      "project": "web",
      "title": "Slow product page",
      "path": "projects/web/issues/1-slow-product-page.md",
      "from": "new",
      "to": "drafts:1"
    }
  ],
  "numbered": [],
  "repaired": [],
  "written": [
    "~/notes/projects/shared/ROADMAP.md",
    "~/notes/projects/shared/HISTORY.md",
    "~/notes/projects/shop/ROADMAP.md",
    "~/notes/projects/shop/HISTORY.md",
    "~/notes/projects/web/ROADMAP.md",
    "~/notes/projects/web/HISTORY.md",
    "~/notes/ROADMAP.md"
  ],
  "removed": [
    "~/notes/projects/shop/issues/6-drop-the-old-export.md"
  ],
  "snapshots": null
}
```

`muspel issue transfer` gives the note's new path. `muspel issue edit` gives the note's path, which does not change:
the note is edited in place, also when `--type epic` makes it an epic.

Every other command that writes gives the same `path`, `written` and `removed` with `--json`: `issue new` the new
note, which also writes the project's `PROJECT.md` to count ids; `issue close` and `issue reopen` the note;
`project add` the project's folder, `project edit` its `PROJECT.md`; `issue restore` the note it wrote back, with
any evidence files under `written`. `issue close` adds `unblocked`, the paths of
the issues the close unblocks, or for an epic `open_children`, the paths of its open issues. `project link` gives
`linked`, what it linked, in place of `path`.

```console
$ muspel issue transfer web:1 shop --json
{
  "version": 9,
  "realm": "~/notes",
  "path": "~/notes/projects/shop/issues/8-slow-product-page.md",
  "written": [
    "~/notes/projects/shop/issues/8-slow-product-page.md",
    "~/notes/projects/shop/PROJECT.md"
  ],
  "removed": [
    "~/notes/projects/web/issues/1-slow-product-page.md"
  ]
}
```

```console
$ muspel issue edit shop:7 --type feature --json
{
  "version": 9,
  "realm": "~/notes",
  "path": "~/notes/projects/shop/issues/7-gift-cards.md",
  "written": [
    "~/notes/projects/shop/issues/7-gift-cards.md"
  ],
  "removed": []
}
```

```console
$ muspel issue edit shop:3 --type epic --json
{
  "version": 9,
  "realm": "~/notes",
  "path": "~/notes/projects/shop/issues/3-pay-by-invoice.md",
  "written": [
    "~/notes/projects/shop/issues/3-pay-by-invoice.md"
  ],
  "removed": []
}
```
