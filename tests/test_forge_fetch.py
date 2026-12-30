"""`forge --fetch`: read the state of every linked upstream URL, cache it, and regenerate with it.

The trackers are faked: `states` maps a `gh` command to the state it prints; a command not in it fails, as a missing
CLI does.
"""

import json

import pytest

PR = "https://github.com/acme/api/pull/7"
ISSUE = "https://github.com/acme/api/issues/12"
OTHER = "https://gitlab.example.com/acme/api/-/issues/3"
CLOSED, OPEN, GONE = "closed", "open", None


def gh(url):
    owner, repo, _, number = url.removeprefix("https://github.com/").split("/")
    return ("gh", "api", f"repos/{owner}/{repo}/issues/{number}", "--jq", ".state")


@pytest.fixture
def states(monkeypatch):
    states = {}

    def run(args):
        state = states.get(tuple(args))
        return None if state is None else (0, state + "\n")

    monkeypatch.setattr("muspel.upstream.run_command", run)
    return states


def fetch(realm, states, state, *extra):
    """(exit code, stdout, stderr) of `forge --fetch` with PR in state."""
    states[gh(PR)] = state
    return realm.run("forge", "--fetch", *extra)


@pytest.fixture
def bump(realm):
    """A task Bump pin, blocked by PR."""
    return realm.issue("Bump pin", "--blocked-by", PR)


def test_forge_fetch_without_links_reads_nothing(realm, states):
    _, out, _ = realm.run("forge", "--fetch")

    assert out.splitlines()[0] == "0 links read"


def test_forge_fetch_closed_blocker_reports_it_and_the_unblocked_task(realm, states, bump):
    code, out, _ = fetch(realm, states, CLOSED)

    assert code == 0
    assert f"{PR}: closed" in out
    assert 'api: "Bump pin" unblocked' in out


@pytest.mark.parametrize(
    ("earlier", "state", "listed"),
    [
        ([], CLOSED, False),
        ([], OPEN, True),
        ([CLOSED], OPEN, True),
        ([CLOSED], GONE, False),
    ],
    ids=["closed", "open", "reopened", "cli missing keeps the cached state"],
)
def test_forge_fetch_roadmap_lists_the_blocker_while_it_is_open(realm, states, bump, earlier, state, listed):
    for step in earlier:
        fetch(realm, states, step)

    fetch(realm, states, state)

    assert (PR in realm.roadmap()) is listed


def test_forge_fetch_twice_reports_the_change_once(realm, states, bump):
    fetch(realm, states, CLOSED)

    _, out, _ = fetch(realm, states, CLOSED)

    assert f"{PR}: closed" not in out
    assert "unblocked" not in out


def test_forge_fetch_reopened_blocker_reports_its_new_state(realm, states, bump):
    fetch(realm, states, CLOSED)

    _, out, _ = fetch(realm, states, OPEN)

    assert f"{PR}: open" in out


def test_forge_fetch_keeps_a_closed_blocker_in_the_note_without_a_reminder(realm, states, bump):
    _, out, _ = fetch(realm, states, CLOSED)

    assert "still lists closed" not in out
    assert realm.meta(bump)["blocked_by"] == [PR]


def test_forge_fetch_json_reports_what_it_read(realm, states, bump):
    _, out, _ = fetch(realm, states, CLOSED, "--json")

    fetched = json.loads(out)["fetched"]
    assert (fetched["read"], fetched["changed"]) == (1, [{"url": PR, "state": "closed"}])


def test_forge_fetch_with_check_is_refused(realm, states):
    assert "--fetch writes the cache" in realm.refused("forge", "--fetch", "--check")


def test_refresh_command_is_gone(realm):
    realm.refused("refresh")


def test_forge_fetch_issue_closed_upstream_is_reported(realm, states):
    realm.ok("issue", "edit", str(realm.issue("Filed", scored=False)), "--upstream", ISSUE)
    states[gh(ISSUE)] = CLOSED

    _, out, _ = realm.run("forge", "--fetch")

    assert f'api: "Filed" closed upstream ({ISSUE}), note still open' in out


def test_forge_fetch_unknown_url_is_reported_and_stays_open(realm, states):
    realm.issue("Wait for upstream", "--blocked-by", OTHER)

    code, out, _ = realm.run("forge", "--fetch")

    assert code == 0
    assert f"{OTHER}: unknown (no supported tracker for this URL)" in out
    assert OTHER in realm.roadmap()


def test_forge_fetch_writes_a_cache_that_git_ignores(realm, states, bump):
    fetch(realm, states, CLOSED)

    cache = realm.root / ".cache"
    assert (cache / ".gitignore").read_text() == "*\n"
    assert json.loads((cache / "upstream.json").read_text())["urls"][PR]["state"] == "closed"


def test_forge_fetch_drops_the_cache_entry_of_a_url_no_note_links(realm, states, bump):
    fetch(realm, states, CLOSED)
    realm.ok("issue", "edit", str(bump), "--blocked-by", "")

    fetch(realm, states, CLOSED)

    assert json.loads((realm.root / ".cache" / "upstream.json").read_text())["urls"] == {}


def test_issue_list_json_after_fetch_counts_a_closed_url_blocker_as_done(realm, states, bump):
    fetch(realm, states, CLOSED)

    assert realm.json("issue", "list")["issues"][0]["blocked"] is False
