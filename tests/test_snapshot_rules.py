"""The snapshot rules that need no git: note references, snapshot messages, and how the log folds and shows them."""

import datetime

import pytest

from muspel.snapshot import message, note_ref
from muspel.snapshot_log import FORGE, Entry, _fold

MINUTE = datetime.timedelta(minutes=1)
START = datetime.datetime(2026, 12, 28, 10, 0)


@pytest.mark.parametrize(
    ("path", "ref"),
    [
        ("projects/api/issues/12-retry-webhooks.md", "api:12"),
        ("projects/api/issues/retry-webhooks.md", None),
        ("projects/api/issues/12-retry-webhooks.txt", None),
        ("projects/api/evidence/12-trace/notes.md", None),
        ("projects/api/PROJECT.md", None),
        ("ROADMAP.md", None),
    ],
)
def test_note_ref_names_only_issue_notes(path, ref):
    assert note_ref(path) == ref


NOTE_1, NOTE_2 = "projects/api/issues/1-a.md", "projects/api/issues/2-b.md"
NOTE_3, NOTE_4 = "projects/api/issues/3-c.md", "projects/web/issues/4-d.md"


@pytest.mark.parametrize(
    ("args", "kwargs", "expected"),
    [
        (("forge", []), {}, "forge"),
        (("forge", ["ROADMAP.md"]), {}, "forge"),
        (("issue close", [NOTE_1, NOTE_1]), {}, "issue close: api:1"),
        (("issue merge", [NOTE_2, NOTE_1]), {}, "issue merge: api:2, api:1"),
        (("forge", [NOTE_1, NOTE_2, NOTE_3, NOTE_4]), {}, "forge: api:1, api:2, api:3 and 1 more"),
        (
            ("issue close", [NOTE_1]),
            {"body": ["muspel issue close api:1"]},
            "issue close: api:1\n\nmuspel issue close api:1",
        ),
        (
            ("issue merge", [NOTE_2]),
            {"session": "s-1", "trailers": ["Merged-into: api:1"]},
            "issue merge: api:2\n\nMerged-into: api:1\nSession: s-1",
        ),
    ],
)
def test_message_names_the_command_its_notes_body_and_trailers_with_the_session_last(args, kwargs, expected):
    assert message(*args, **kwargs) == expected


def entry(subject, minute, session="s-1", sha=None):
    """A snapshot `minute` minutes after START."""
    when = START + minute * MINUTE
    return Entry([sha or f"{subject}@{minute}"], when, when, subject, session)


def shape(entries):
    """(subject, number of commits, forge folded in) of each entry."""
    return [(e.subject, len(e.commits), e.forged) for e in entries]


EDIT_1, EDIT_2 = "issue edit: api:1", "issue edit: api:2"


@pytest.mark.parametrize(
    ("newest_first", "expected"),
    [
        ([entry(FORGE, 1), entry(EDIT_1, 0)], [(EDIT_1, 2, True)]),
        ([entry(FORGE, 1, session="s-2"), entry(EDIT_1, 0)], [(FORGE, 1, False), (EDIT_1, 1, False)]),
        ([entry(EDIT_2, 2), entry(FORGE, 1), entry(EDIT_1, 0)], [(EDIT_2, 1, False), (EDIT_1, 2, True)]),
        ([entry(FORGE, 3), entry(EDIT_1, 2), entry(FORGE, 1), entry(EDIT_1, 0)], [(EDIT_1, 4, True)]),
        ([entry(EDIT_1, 9), entry(EDIT_1, 3), entry(EDIT_1, 0)], [(EDIT_1, 3, False)]),
        ([entry(EDIT_1, 14), entry(EDIT_1, 0)], [(EDIT_1, 2, False)]),
        ([entry(EDIT_1, 15), entry(EDIT_1, 0)], [(EDIT_1, 1, False), (EDIT_1, 1, False)]),
        ([entry(EDIT_1, 1, session="s-2"), entry(EDIT_1, 0)], [(EDIT_1, 1, False), (EDIT_1, 1, False)]),
        ([entry(EDIT_2, 1), entry(EDIT_1, 0)], [(EDIT_2, 1, False), (EDIT_1, 1, False)]),
    ],
    ids=[
        "forge folds into the change before it",
        "forge of another session stays apart",
        "forge folds into the change before it, not the next",
        "a run of one change, each followed by forge, is one entry",
        "a run of one change by one session is one entry",
        "14 minutes apart folds",
        "15 minutes apart stays apart",
        "another session stays apart",
        "another change stays apart",
    ],
)
def test_fold_joins_forge_and_runs_of_one_change_by_one_session(newest_first, expected):
    assert shape(_fold(newest_first)) == expected


def test_fold_keeps_the_newest_commit_first_and_the_span_of_the_run():
    folded = _fold([entry(EDIT_1, 11, sha="c"), entry(EDIT_1, 5, sha="b"), entry(EDIT_1, 2, sha="a")])

    assert (folded[0].commits, folded[0].first, folded[0].last) == (
        ["c", "b", "a"],
        START + 2 * MINUTE,
        START + 11 * MINUTE,
    )


def line(first, last, commits=1, subject=EDIT_1, forged=False):
    shas = [f"{n:07d}aaaa" for n in range(commits)]
    return Entry(shas, first, last, subject, "s-1", forged=forged).line()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (line(START, START), "0000000  2026-12-28 10:00  issue edit: api:1"),
        (
            line(START, START + 30 * MINUTE / 60, commits=2),
            "0000000  2026-12-28 10:00  issue edit: api:1  (2 snapshots)",
        ),
        (
            line(START, START + 11 * MINUTE, commits=2),
            "0000000  2026-12-28 10:00-10:11  issue edit: api:1  (2 snapshots)",
        ),
        (
            line(START, START + 24 * 60 * MINUTE, commits=2),
            "0000000  2026-12-28 10:00-2026-12-29 10:00  issue edit: api:1  (2 snapshots)",
        ),
        (
            line(START, START, commits=2, forged=True),
            "0000000  2026-12-28 10:00  issue edit: api:1 + forge  (2 snapshots)",
        ),
        (line(START, START, subject=FORGE, forged=True), "0000000  2026-12-28 10:00  forge"),
    ],
    ids=["one snapshot", "same minute", "span in a day", "span across days", "forge folded in", "forge alone"],
)
def test_log_line_shows_the_span_the_count_and_a_folded_forge(text, expected):
    assert text == expected
