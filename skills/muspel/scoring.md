# Scoring

A realm scores its issues with one model, named in `muspel.toml`. WSJF is the default; `manual` lets you set the
priority by hand.

```toml
[scoring]
model = "wsjf"   # or "manual"
```

The priority sorts a roadmap section, higher first. It never moves an issue between Now, Next and Backlog. Each
model has its own scale, given below; a realm uses one model, so its priorities are always comparable.

## WSJF

Weighted Shortest Job First comes from SAFe and Reinertsen's cost of delay. An issue gets four inputs, each 1, 2,
3, 5, 8, 13 or 20:

- **business_value**: what the work is worth to users, customers or the team once it is done.
- **time_criticality**: how much the value drops while the work waits: a deadline, a release, other work that
  needs it.
- **risk_reduction**: the harm it removes, or the work it opens up. The harm is what happens while the issue is
  *not* done, not the risk of making the change; that belongs in job_size.
- **job_size**: how much work it is, including the chance that the change breaks something.

muspel computes the priority to one decimal:

```
priority = (business_value + time_criticality + risk_reduction) / job_size
```

The sum on top is the cost of delay: what waiting costs. Dividing by the size puts quick, valuable work first. Bugs
mostly score on risk_reduction, features on business_value.

The priority runs from 0.2, for (1 + 1 + 1) / 20, to 60, for (20 + 20 + 20) / 1, rounded half up to one decimal.
Most issues land between 0.5 and 8. Above 5, waiting costs at least five times what the work does, so look at it
soon. Below 1, the work costs more than waiting for it.

WSJF is an established model, so a reader who knows SAFe reads the inputs without a guide. It is close to the
model muspel used before: impact became business_value, risk became risk_reduction and complexity became job_size.
time_criticality is new; it lets a deadline lift an issue that would otherwise wait.

| Value | business_value | time_criticality | risk_reduction | job_size |
|---|---|---|---|---|
| 1 | Nice to have | No time pressure | Cosmetic; nobody notices | A few hours |
| 2 | Saves a few people some time | Should happen eventually | Rare, or easy to work around | A day or two |
| 3 | Users or stakeholders notice the difference | Wanted within weeks | Some users notice; it reaches support | About a week |
| 5 | A core feature works, or the team's workflow is unblocked | Needed soon, or blocks planned work | Many users affected, or data is lost | A few weeks, or several codebases |
| 8 | Needed to win or keep a customer, required by law, or the team's build or release is broken | A hard deadline, or blocks current work | An outage that does not recover, an exploitable security hole, or a legal blocker | Over a month, or needs other teams |

Beyond the 8 row:

- **13**: about a quarter of work, or a value, deadline or harm clearly past the 8 row.
- **20**: off the chart; use it to mark that an input dwarfs every other issue in the realm.

A job_size of 13 or 20 means the issue should be split into issues that each deliver a result of their own.

Examples:

| Issue | Value | Time | Risk | Size | Priority |
|---|---|---|---|---|---|
| Serious bug with a quick fix | 3 | 5 | 8 | 2 | 8.0 |
| Small cleanup | 1 | 1 | 2 | 1 | 4.0 |
| Feature a release waits for | 5 | 3 | 1 | 5 | 1.8 |
| Month-long feature, no deadline | 5 | 1 | 1 | 8 | 0.9 |

Among equal priorities, a blocker comes before the issues that wait for it, then the higher time_criticality, then
the older note.

Set the inputs together. muspel writes them as a block under `score:`:

```sh
muspel issue edit <issue> --score business_value=3 --score time_criticality=5 \
  --score risk_reduction=8 --score job_size=2
```

```yaml
score:
  business_value: 3
  time_criticality: 5
  risk_reduction: 8
  job_size: 2
```

## Manual

The priority is a whole number from 0 to 10 that you set, higher first: `muspel issue edit <issue> --score
priority=7`, written as `score:` with the line `priority: 7` below it. Among equal priorities, the older note comes first.

| Priority | Meaning |
|---|---|
| 9, 10 | Drop other work: an outage, a security hole, a release or customer at stake |
| 7, 8 | Next up: it hurts users or blocks planned work |
| 5, 6 | Worth doing soon: real value or real harm, no pressure |
| 3, 4 | Worth doing when there is room |
| 1, 2 | Nice to have |
| 0 | Kept for the record; not planned |

## Evidence

Evidence says how sure a bug is. It does not change the priority: a high-risk bug with only `assumed` evidence
gets a cheap investigation task first, which then ranks high.

| Evidence | Meaning |
|---|---|
| `assumed` | A hypothesis, not checked against code or data |
| `static` | Shown by reading the code, or by static analysis |
| `observed` | Seen happen, but not on demand: a crash report, a log, a support case |
| `reproduced` | Made to happen on demand: a test or a known sequence of steps |
