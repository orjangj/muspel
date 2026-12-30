"""A blocker ranks at the priority of the most urgent open issue that waits for it, directly or through a chain.
Issues rank by that effective priority alone; on a tie, a blocker comes before what waits for it."""

import pytest

from muspel.render import note_index, priority_text, rank_key
from tests.conftest import section

HIGH = {"business_value": 8, "risk_reduction": 8, "job_size": 1}  # priority 17
LOW = {"business_value": 1, "risk_reduction": 1, "job_size": 8}  # priority 0.4


@pytest.fixture
def peer(realm):
    """Projects api and web; the issue Peer (priority 3) in Now of api, written by hand."""
    realm.ok("project", "add", "web", "Frontend")
    realm.write_issue("api", "peer", title="Peer")
    return realm


def raised(realm):
    """{title: (raised priority, title of the issue it comes from)} of the issues raised as blockers."""
    issues = realm.tree.issues()
    by_path = note_index(realm.tree, issues)
    return {i.title: (r.priority, r.source.title) for i in issues if (r := by_path.raised.get(i.path.resolve()))}


def ranked(realm):
    """The titles of api's issues in Now, in rank order."""
    issues = realm.tree.issues()
    by_path = note_index(realm.tree, issues)
    now = [i for i in issues if i.project == "api" and i.plan == "now"]
    return [i.title for i in sorted(now, key=lambda i: rank_key(i, by_path))]


def score(values):
    return [arg for name, value in values.items() for arg in ("--score", f"{name}={value}")]


# Raised priorities


def test_raised_blocker_of_a_higher_issue_takes_its_priority(peer):
    peer.write_issue("api", "gate", title="Gate", **LOW)
    peer.write_issue("api", "x", title="X", blocked_by=["gate.md"], **HIGH)

    assert raised(peer) == {"Gate": (17, "X")}


def test_raised_blocker_of_a_blocker_takes_the_priority_through_the_chain(peer):
    peer.write_issue("api", "root", title="Root", **LOW)
    peer.write_issue("api", "gate", title="Gate", blocked_by=["root.md"], **LOW)
    peer.write_issue("api", "x", title="X", blocked_by=["gate.md"], **HIGH)

    assert raised(peer) == {"Root": (17, "X"), "Gate": (17, "X")}


@pytest.mark.parametrize(
    ("gate", "waiter"),
    [
        (HIGH, {**LOW}),
        (LOW, {**HIGH, "plan": "backlog"}),
        (LOW, {"status": "done", "since": "2026-12-10", "body": "## Outcome\n\nOk.\n"}),
    ],
    ids=["blocker ranks higher", "waiter planned later", "waiter closed"],
)
def test_raised_leaves_the_blocker_at_its_own_priority(peer, gate, waiter):
    peer.write_issue("api", "gate", title="Gate", **gate)
    peer.write_issue("api", "x", title="X", blocked_by=["gate.md"], **waiter)

    assert raised(peer) == {}


def test_raised_ends_on_a_blocked_by_cycle(peer):
    peer.write_issue("api", "a", title="A", blocked_by=["b.md"], **LOW)
    peer.write_issue("api", "b", title="B", blocked_by=["a.md"], **HIGH)

    assert raised(peer) == {"A": (17, "B")}


def test_priority_text_of_a_raised_blocker_shows_both_priorities_and_the_source():
    assert priority_text(0.4, 17, "api:9") == "0.4 (17 from api:9)"


# Rank order


def test_rank_key_puts_a_raised_blocker_above_its_peers(peer):
    peer.write_issue("api", "gate", title="Gate", **LOW)
    peer.write_issue("api", "x", title="X", blocked_by=["gate.md"], **HIGH)

    assert ranked(peer) == ["Gate", "X", "Peer"]


def test_rank_key_keeps_a_blocked_issue_in_its_place_by_priority(peer):
    peer.write_issue("api", "gate", title="Gate", **HIGH)
    peer.write_issue("api", "x", title="X", blocked_by=["gate.md"], business_value=8, risk_reduction=8)

    assert ranked(peer) == ["Gate", "X", "Peer"]


def test_rank_key_puts_a_blocker_before_its_waiter_on_a_tie(peer):
    peer.write_issue("api", "x", title="X", blocked_by=["gate.md"], **HIGH)
    peer.write_issue("api", "gate", title="Gate", **HIGH)

    assert ranked(peer) == ["Gate", "X", "Peer"]


def test_rank_key_puts_each_blocker_of_a_chain_before_its_waiter(peer):
    peer.write_issue("api", "c", title="C", blocked_by=["b.md"], **LOW)
    peer.write_issue("api", "b", title="B", blocked_by=["a.md"], **LOW)
    peer.write_issue("api", "a", title="A", **LOW)
    peer.write_issue("api", "top", title="Top", blocked_by=["c.md"], **HIGH)

    assert ranked(peer) == ["A", "B", "C", "Top", "Peer"]


# Roadmaps


def test_roadmap_raised_blocker_ranks_first_and_shows_both_priorities_and_the_source(peer):
    peer.write_issue("api", "gate", title="Gate", **LOW)
    peer.write_issue("api", "x", title="X", id=9, blocked_by=["gate.md"], **HIGH)

    peer.ok("forge")

    first = section(peer.roadmap(), "Now").splitlines()[4]
    assert "[Gate]" in first
    assert "| 0.4 (17 from api:9) |" in first


def test_roadmap_blocker_in_another_project_is_raised_in_its_own_roadmap(peer):
    peer.write_issue("web", "gate", title="Gate", **LOW)
    peer.write_issue("web", "other", title="Other")
    peer.write_issue("api", "x", title="X", blocked_by=["../../web/issues/gate.md"], **HIGH)

    peer.ok("forge")

    now = section(peer.roadmap("web"), "Now")
    assert now.index("[Gate]") < now.index("[Other]")


# Check


def test_check_blocked_by_cycle_is_an_error_on_each_note_in_it(realm):
    realm.write_issue("api", "a", blocked_by=["b.md"])
    realm.write_issue("api", "b", blocked_by=["c.md"])
    realm.write_issue("api", "c", blocked_by=["a.md"])

    errors = [m for m in realm.findings("error") if "cycle" in m]

    assert len(errors) == 3


def test_check_blocked_by_chain_without_cycle_reports_no_error(realm):
    realm.write_issue("api", "a", blocked_by=["b.md"])
    realm.write_issue("api", "b", blocked_by=["c.md"])
    realm.write_issue("api", "c")

    assert realm.findings("error") == []


def test_check_next_issue_blocked_by_a_backlog_issue_warns(realm):
    realm.write_issue("api", "gate", plan="backlog")
    realm.write_issue("api", "x", plan="next", blocked_by=["gate.md"])

    warnings = realm.findings("warning")

    assert any("gate.md" in m and "backlog" in m for m in warnings), warnings


# issue list


@pytest.fixture
def gate(realm):
    """api:1 Gate (priority 0.4), raised to 17 by api:2 X, which waits for it."""
    gate = realm.issue("Gate", *score(LOW))
    realm.issue("X", "--blocked-by", str(gate), *score(HIGH))
    return realm


def test_issue_list_json_gives_the_effective_priority_and_its_source(gate):
    rows = {r["title"]: r for r in gate.json("issue", "list")["issues"]}

    assert (rows["Gate"]["effective_priority"], rows["Gate"]["raised_by"], rows["X"]["raised_by"]) == (
        17,
        "api:2",
        None,
    )


def test_issue_list_text_marks_a_raised_priority_and_names_the_issue_it_blocks(gate):
    line = next(line for line in gate.ok("issue", "list").splitlines() if "Gate" in line)

    assert " 17^ " in line
    assert line.endswith("blocks api:2")


def test_issue_list_ranks_as_the_roadmap(peer):
    peer.write_issue("api", "gate", title="Gate", **LOW)
    peer.write_issue("api", "x", title="X", blocked_by=["gate.md"], **HIGH)

    rows = peer.json("issue", "list", "-p", "api")["issues"]

    assert [r["title"] for r in rows] == ranked(peer)


def test_issue_list_ranks_sections_in_plan_order(peer):
    peer.write_issue("api", "later", title="Later", plan="backlog", **HIGH)
    peer.write_issue("api", "soon", title="Soon", plan="next", **HIGH)

    rows = peer.json("issue", "list", "-p", "api")["issues"]

    assert [r["title"] for r in rows] == ["Peer", "Soon", "Later"]
