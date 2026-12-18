# Scoring

A tree scores its issues with one model, named in `muspel.toml`. WSJF is the default; `manual` lets you set the
priority by hand.

```toml
[scoring]
model = "wsjf"   # or "manual"
```

The priority sorts a roadmap section, higher first. It never moves an issue between Now, Next and Backlog.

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

| Value | business_value | time_criticality | risk_reduction | job_size |
|---|---|---|---|---|
| 1 | Nice to have | No time pressure | Cosmetic; nobody notices | A few hours |
| 2 | Saves a few people some time | Should happen eventually | Rare, or easy to work around | A day or two |
| 3 | Users or stakeholders notice the difference | Wanted within weeks | Some users notice; it reaches support | About a week |
| 5 | A core feature works, or the team's workflow is unblocked | Needed soon, or blocks planned work | Many users affected, or data is lost | A few weeks, or several codebases |
| 8 | Needed to win or keep a customer, required by law, or the team's build or release is broken | A hard deadline, or blocks current work | An outage that does not recover, an exploitable security hole, or a legal blocker | Over a month, or needs other teams |

13 and 20 are for work far beyond the 8 row; use them rarely. A job_size above 8 means the issue should be split.

Examples:

| Issue | Value | Time | Risk | Size | Priority |
|---|---|---|---|---|---|
| Serious bug with a quick fix | 3 | 5 | 8 | 2 | 8.0 |
| Small cleanup | 1 | 1 | 2 | 1 | 4.0 |
| Feature a release waits for | 5 | 3 | 1 | 5 | 1.8 |
| Month-long feature, no deadline | 5 | 1 | 1 | 8 | 0.9 |

Among equal priorities, the higher time_criticality comes first, then the older note.

Set the inputs together, and record who scored:

```sh
muspel issue edit <issue> --score business_value=3 --score time_criticality=5 \
  --score risk_reduction=8 --score job_size=2 --scored-by claude
```

## Manual

The priority is a whole number from 0 to 10 that you set, higher first: `muspel issue edit <issue> --score
priority=7`. Among equal priorities, the older note comes first.

## Evidence

Evidence says how sure a bug is. It does not change the priority: a high-risk bug with only `assumed` evidence
gets a cheap investigation task first, which then ranks high.

| Evidence | Meaning |
|---|---|
| `assumed` | A hypothesis, not checked against code or data |
| `static` | Shown by reading the code, or by static analysis |
| `observed` | Seen happen, but not on demand: a crash report, a log, a support case |
| `reproduced` | Made to happen on demand: a test or a known sequence of steps |
