import datetime

from muspel import frontmatter

DEFAULT_META = {
    "type": "task",
    "subtype": "maintenance",
    "status": "open",
    "since": "2026-12-01",
    "created": "2026-12-01",
    "plan": "now",
    "upstream": [],
    "score": {"business_value": 2, "risk_reduction": 3, "job_size": 2},  # priority 3: time_criticality 1, no due date
}
EPIC_META = {
    "type": "epic",
    "status": "open",
    "since": "2026-12-01",
    "created": "2026-12-01",
    "upstream": [],
    "score": {"business_value": 2, "risk_reduction": 3},  # a scored epic: an unscored one is a draft
}
TODAY = datetime.date(2026, 12, 17)
# A full score, so a new issue is ranked: one without a type or a full score is a draft. An epic takes no job size.
EPIC_SCORE = ("--score", "business_value=2", "--score", "risk_reduction=3")
TASK_SCORE = (*EPIC_SCORE, "--score", "job_size=2")
SCORE_INPUTS = ("business_value", "time_criticality", "risk_reduction", "job_size")
# What an open note says is true when it is done, so check does not warn; a test of that warning writes its own.
DONE_WHEN = "\n## Done when\n\nIt works.\n"
BUG_OUTCOME = "\n## Symptom\n\n- Observed: it fails.\n- Expected: it works.\n\n## Trigger\n\n1. Run it.\n"


def write_issue(root, next_id, project, slug, title=None, body="", outcome=True, **meta):
    """Write an issue note by hand, without muspel, and return its path; next_id(project) gives its id unless meta
    has one. Score inputs given as keywords go into the score block; None leaves a field or an input out. With
    type="epic", the note starts from an open epic instead: no subtype, plan or score.

    With outcome, a body that has no Done when (or, for a bug, no Symptom) gets one at its end.
    """
    merged = {"id": meta.pop("id") if "id" in meta else next_id(project)}
    if meta.get("type") == "epic":
        merged |= {**EPIC_META, **meta}
    else:
        score = dict(DEFAULT_META["score"])
        score.update({k: meta.pop(k) for k in SCORE_INPUTS if k in meta})
        merged |= {**DEFAULT_META, "score": {k: v for k, v in score.items() if v is not None} or "", **meta}
    merged = {k: v for k, v in merged.items() if v is not None}
    path = root / "projects" / project / "issues" / f"{slug}.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    if outcome:
        bug = merged.get("type") == "bug"
        if (bug and "## Symptom" not in body) or (not bug and "## Done when" not in body):
            body += BUG_OUTCOME if bug else DONE_WHEN
    path.write_text(frontmatter.dump(merged) + f"\n# {title or slug}\n\n{body}")
    return path
