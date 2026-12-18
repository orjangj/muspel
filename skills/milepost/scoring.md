# Scoring

Each issue gets three scores from 1 to 5.

**Complexity** is how much change or time the issue takes, including the chance that the change breaks
something.

**Risk** is the harm expected while the issue is *not* done: how likely the harm is, and how bad it is. It is not
the risk of making the change; that belongs in complexity.

**Impact** is the value the issue adds when it is done, for the team, users, customers or the business.

Bugs mostly score on risk, features on impact.

| Score | Complexity | Risk (while not done) | Impact (when done) |
|---|---|---|---|
| 1 | A few hours | Cosmetic; nobody notices | Nice to have |
| 2 | A day or two | Rare, or easy to work around | Saves a few people some time |
| 3 | About a week | Some users notice; it reaches support | Users or stakeholders notice the difference |
| 4 | A few weeks, or changes across several codebases | Many users affected, or data is lost | Unblocks a goal for a product or a release |
| 5 | Over a month, or needs other teams | An outage that does not recover, an exploitable security hole, or a legal blocker | Needed to win or keep a customer, or required by law |

## Priority

milepost computes the priority; it is not stored:

```
priority = round_half_up((impact + risk) / complexity)
```

It is a whole number from 0 to 10; higher is sooner. Among equal priorities, higher risk goes first, then higher
impact.

| Impact | Risk | Complexity | Priority |
|---|---|---|---|
| 5 | 5 | 1 | 10 |
| 3 | 1 | 1 | 4 |
| 4 | 2 | 2 | 3 |
| 3 | 3 | 4 | 2 |
| 1 | 1 | 5 | 0 |

Dividing by complexity puts quick, valuable work first. Adding impact and risk, rather than multiplying them,
keeps a feature with no risk attached from scoring near zero.

## Evidence

Evidence says how sure a bug is. It does not change the priority: a high-risk bug with only `assumed` evidence
gets a cheap investigation task first, which then ranks high.

| Evidence | Meaning |
|---|---|
| `assumed` | A hypothesis, not checked against code or data |
| `static` | Shown by reading the code, or by static analysis |
| `observed` | Seen happen, but not on demand: a crash report, a log, a support case |
| `reproduced` | Made to happen on demand: a test or a known sequence of steps |
