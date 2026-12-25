# Scoring

muspel scores every issue with WSJF. The priority sorts a roadmap section, higher first. It never moves an issue
between Now, Next and Backlog.

## WSJF

Weighted Shortest Job First comes from SAFe and Reinertsen's cost of delay. It has four inputs. You score three,
each 1, 2, 3, 5, 8, 13 or 20; muspel derives time_criticality from the due date:

- **business_value**: what the work is worth to users, customers or the team once it is done.
- **time_criticality**, derived: from the days left to the effective due date (the issue's own `due`, its
  epic's, or the earlier of both): none or more than 90 gives 1, 30 to 90 gives 3, 7 to 29 gives 5, fewer than 7
  or overdue gives 8. Ask the user "is there a deadline?" when you score, and set `--due` when there is one.
- **risk_reduction**: the harm it removes, or the work it opens up. The harm is what happens while the issue is
  *not* done, not the risk of making the change; that belongs in job_size.
- **job_size**: how much work it is, including the chance that the change breaks something.

muspel computes the priority to one decimal:

```
priority = (business_value + time_criticality + risk_reduction) / job_size
```

The sum on top is the cost of delay: what waiting costs. Dividing by the size puts quick, valuable work first. Bugs
mostly score on risk_reduction, features on business_value.

The priority runs from 0.2, for (1 + 1 + 1) / 20, to 48, for (20 + 8 + 20) / 1, rounded half up to one decimal.
Most issues land between 0.5 and 8. Above 5, waiting costs at least five times what the work does, so look at it
soon. Below 1, the work costs more than waiting for it.

WSJF is an established model, so a reader who knows SAFe reads the inputs without a guide. It is close to the
model muspel used before: impact became business_value, risk became risk_reduction and complexity became job_size.
time_criticality is new; it lets a deadline lift an issue that would otherwise wait. Urgency without a real date
goes into risk_reduction, or becomes a date.

| Value | business_value | risk_reduction | job_size |
|---|---|---|---|
| 1 | Nice to have | Cosmetic; nobody notices | A few hours |
| 2 | Saves a few people some time | Rare, or easy to work around | A day or two |
| 3 | Users or stakeholders notice the difference | Some users notice; it reaches support | About a week |
| 5 | A core feature works, or the team's workflow is unblocked | Many users affected, or data is lost | A few weeks, or several codebases |
| 8 | Needed to win or keep a customer, required by law, or the team's build or release is broken | An outage that does not recover, an exploitable security hole, or a legal blocker | Over a month, or needs other teams |

Beyond the 8 row:

- **13**: about a quarter of work, or a value or harm clearly past the 8 row.
- **20**: off the chart; use it to mark that an input dwarfs every other issue in the realm.

A job_size of 13 or 20 means the issue should be split into issues that each deliver a result of their own.

Examples:

| Issue | Value | Time (from due) | Risk | Size | Priority |
|---|---|---|---|---|---|
| Serious bug with a quick fix, due in two weeks | 3 | 5 | 8 | 2 | 8.0 |
| Small cleanup | 1 | 1 | 2 | 1 | 4.0 |
| Feature a release in six weeks waits for | 5 | 3 | 1 | 5 | 1.8 |
| Month-long feature, no deadline | 5 | 1 | 1 | 8 | 0.9 |

Among equal priorities, a blocker comes before the issues that wait for it, then the higher time_criticality, then
the older note.

Set the three inputs together, and the due date when there is one. muspel writes the inputs as a block under
`score:`:

```sh
muspel issue edit <issue> --score business_value=3 --score risk_reduction=8 --score job_size=2 --due 2027-01-10
```

```yaml
due: 2027-01-10
score:
  business_value: 3
  risk_reduction: 8
  job_size: 2
```

## Epics

An epic is scored on cost of delay alone. You score business_value and risk_reduction with the same anchors as an
issue; time_criticality comes from the epic's `due` in the same way. An epic has no job_size: its size is its
children's, and they are scored on their own.

```
priority = business_value + time_criticality + risk_reduction
```

The priority ranks epics among themselves only, higher first, then the earlier due date, then the title. It is
never compared with an issue's priority, and an issue under the epic does not inherit it: score each child on its
own impact. An epic's due date does reach its children, since their effective due date is the earlier of their own
and the epic's.

For example, "Release api 1.0", due in six weeks, worth a core feature to users and removing some support load:

| Epic | Value | Time (from due) | Risk | Priority |
|---|---|---|---|---|
| Release api 1.0, due in six weeks | 5 | 3 | 3 | 11 |
| Clean up the web styles, no deadline | 2 | 1 | 1 | 4 |

```sh
muspel issue new "Release api 1.0" --type epic -p api --due 2027-02-05 --score business_value=5 --score risk_reduction=3
```

## Evidence

Evidence says how sure a bug is. It does not change the priority: a high-risk bug with only `assumed` evidence
gets a cheap investigation task first, which then ranks high.

| Evidence | Meaning |
|---|---|
| `assumed` | A hypothesis, not checked against code or data |
| `static` | Shown by reading the code, or by static analysis |
| `observed` | Seen happen, but not on demand: a crash report, a log, a support case |
| `reproduced` | Made to happen on demand: a test or a known sequence of steps |
