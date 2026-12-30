"""`blocked_by`: the notes and URLs an issue waits for. A blocked issue ranks after the unblocked ones, and closing
its last open blocker prints it as unblocked."""

import pytest

from tests.conftest import section

PULL = "https://github.com/acme/api/pull/1"

# check


def test_check_issue_blocked_by_a_note_and_a_url_reports_nothing(realm):
    realm.write_issue("api", "gate")
    realm.write_issue("api", "x", blocked_by=["api:1", PULL])

    assert realm.findings("error") + realm.findings("warning") == []


@pytest.mark.parametrize(
    ("blocked_by", "error"),
    [(["gone.md"], "gone.md"), (["x.md"], "itself"), ("gate.md", "blocked_by")],
    ids=["missing note", "itself", "not a list"],
)
def test_check_bad_blocked_by_is_an_error(realm, blocked_by, error):
    realm.write_issue("api", "x", blocked_by=blocked_by)

    assert any(error in m for m in realm.findings("error"))


def test_check_now_issue_blocked_by_a_backlog_issue_is_a_warning(realm):
    realm.write_issue("api", "gate", plan="backlog")
    realm.write_issue("api", "x", plan="now", blocked_by=["api:1"])

    assert any("api:1" in m and "backlog" in m for m in realm.findings("warning"))


@pytest.mark.parametrize(
    "gate",
    [{"plan": "now"}, {"plan": "backlog", "status": "done", "since": "2026-12-10", "body": "## Outcome\n\nDone.\n"}],
    ids=["open in now", "closed in the backlog"],
)
def test_check_now_issue_blocked_by_a_now_or_closed_issue_reports_nothing(realm, gate):
    realm.write_issue("api", "gate", **gate)
    realm.write_issue("api", "x", plan="now", blocked_by=["api:1"])

    assert realm.findings("warning") == []


# Roadmap


def now_rows(realm):
    realm.ok("forge")
    return [line for line in section(realm.roadmap(), "Now").splitlines() if line.startswith("| ")]


def test_roadmap_table_has_the_blocked_by_column_last(realm):
    realm.write_issue("api", "x")

    assert now_rows(realm)[0].endswith("| Upstream | Blocked by |")


def test_roadmap_blocked_issue_ranks_after_an_unblocked_one_despite_its_priority(realm):
    realm.write_issue("api", "gate", title="Gate", job_size=8, risk_reduction=1, business_value=1)
    realm.write_issue("api", "top", title="Top", job_size=1, risk_reduction=8, business_value=8, blocked_by=["gate.md"])

    rows = now_rows(realm)[1:]

    assert rows[0].startswith("| 1 | api:1 | [Gate](issues/gate.md) |")
    assert rows[1].startswith("| 2 | api:2 | [Top](issues/top.md) |")
    assert rows[1].endswith("| [Gate](issues/gate.md) |")


def test_roadmap_issue_with_a_closed_blocker_ranks_by_its_priority(realm):
    realm.write_issue("api", "gate", title="Gate", status="done", since="2026-12-10")
    realm.write_issue("api", "low", title="Low", job_size=8, risk_reduction=1, business_value=1)
    realm.write_issue("api", "top", title="Top", job_size=1, risk_reduction=8, business_value=8, blocked_by=["gate.md"])

    rows = now_rows(realm)[1:]

    assert rows[0].startswith("| 1 | api:3 | [Top](issues/top.md) |")
    assert rows[0].endswith("|  |")


# issue new, edit, list


@pytest.fixture
def gate(realm):
    """api:1 Gate."""
    return realm.issue("Gate")


def test_issue_new_blocked_by_stores_the_reference_of_a_path_and_a_url(realm, gate):
    path = realm.issue("Top", "--blocked-by", str(gate), "--blocked-by", PULL)

    assert realm.meta(path)["blocked_by"] == ["api:1", PULL]


def test_issue_edit_append_blocked_by_appends(realm, gate):
    path = realm.issue("Top")

    realm.ok("issue", "edit", str(path), "--append", "--blocked-by", str(gate))

    assert realm.meta(path)["blocked_by"] == ["api:1"]


def test_issue_edit_empty_blocked_by_clears_it(realm, gate):
    path = realm.issue("Top", "--blocked-by", str(gate))

    realm.ok("issue", "edit", str(path), "--blocked-by", "")

    assert realm.meta(path)["blocked_by"] == []


def test_issue_edit_blocked_by_itself_fails_and_writes_nothing(realm, gate):
    before = gate.read_text()

    realm.refused("issue", "edit", str(gate), "--append", "--blocked-by", str(gate))

    assert gate.read_text() == before


def test_issue_list_json_reports_open_blockers(realm, gate):
    realm.issue("Top", "--blocked-by", str(gate))

    rows = {i["title"]: (i["blocked"], i["open_blockers"]) for i in realm.json("issue", "list")["issues"]}

    assert rows == {"Gate": (False, []), "Top": (True, ["api:1"])}


# issue close


def test_issue_close_without_blocked_notes_prints_only_the_path(realm, gate):
    assert realm.ok("issue", "close", str(gate)).splitlines() == [str(gate)]


def test_issue_close_prints_each_issue_it_unblocks(realm, gate):
    realm.issue("Waiting issue", "--blocked-by", "api:1")
    realm.issue("Waiting task", "--blocked-by", "api:1")

    out = realm.ok("issue", "close", str(gate))

    assert out.splitlines()[1:] == ['api: "Waiting issue" unblocked', 'api: "Waiting task" unblocked']


@pytest.mark.parametrize("other", ["api:2", PULL], ids=["open note", "url"])
def test_issue_close_leaves_out_a_note_with_another_open_blocker(realm, gate, other):
    realm.issue("Other")
    realm.issue("Waiting", "--blocked-by", "api:1", "--blocked-by", other)

    assert realm.ok("issue", "close", str(gate)).splitlines()[1:] == []


def test_issue_close_leaves_out_a_closed_blocked_note(realm, gate):
    realm.ok("issue", "close", str(realm.issue("Waiting", "--blocked-by", "api:1")), "--wontfix")

    assert realm.ok("issue", "close", str(gate)).splitlines()[1:] == []
