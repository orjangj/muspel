"""Upstream links: the tracker each URL belongs to, its short label, and its state read through the tracker's CLI."""

import json

import pytest

from muspel.upstream import CLOSED, OPEN, fetch_states, kind_of, short_ref

GH_ISSUE = "https://github.com/acme/api/issues/12"
GH_PR = "https://github.com/acme/api/pull/7"
JIRA = "https://acme.atlassian.net/browse/API-18"
JIRA_2 = "https://acme.atlassian.net/browse/API-19"
BB_PR = "https://bitbucket.org/acme/fat/pull-requests/1"
BB_PR_2 = "https://bitbucket.org/acme/fat/pull-requests/2"
GITLAB = "https://gitlab.example.com/acme/api/-/issues/3"
SITE = "acme.atlassian.net"
JIRA_GET = ("twg", "jira", "workitem", "get", "API-18", "--fields", "status", "-o", "json")


class FakeRunner:
    """Answers commands from a table keyed by the argument list; records each call. None: the CLI is missing."""

    def __init__(self, answers):
        self.answers = answers
        self.calls = []

    def __call__(self, args):
        self.calls.append(args)
        return self.answers.get(tuple(args))


def jira_reply(site, items):
    return json.dumps({"request": {"site": site}, "data": {"items": items}})


def jira_item(key, category):
    return {"input": key, "ok": True, "data": {"key": key, "status": {"statusCategory": {"key": category}}}}


@pytest.mark.parametrize(
    ("url", "kind"),
    [(GH_ISSUE, "github"), (GH_PR, "github"), (JIRA, "jira"), (BB_PR, "bitbucket"), (GITLAB, None)],
    ids=["github issue", "github pr", "jira browse url", "bitbucket pr", "other"],
)
def test_kind_of_names_the_tracker(url, kind):
    assert kind_of(url) == kind


@pytest.mark.parametrize(
    ("urls", "expected"),
    [
        ([], ""),
        ([GH_ISSUE], "acme/api#12"),
        ([GH_PR], "acme/api#7"),
        ([JIRA], "API-18"),
        ([BB_PR], "acme/fat#1"),
        (["https://example.com/tickets/77/"], "77"),
        ([GH_ISSUE, JIRA, BB_PR], "acme/api#12 +2"),
    ],
    ids=["none", "github issue", "github pr", "jira key", "bitbucket pr", "other: last path part", "several"],
)
def test_short_ref_labels_the_first_link_and_counts_the_rest(urls, expected):
    assert short_ref(urls) == expected


# fetch_states


def test_fetch_states_no_urls_runs_nothing():
    run = FakeRunner({})

    result = fetch_states([], run=run)

    assert (result.states, result.unknown, run.calls) == ({}, {}, [])


def test_fetch_states_github_reads_state_by_api():
    run = FakeRunner(
        {
            ("gh", "api", "repos/acme/api/issues/12", "--jq", ".state"): (0, "closed\n"),
            ("gh", "api", "repos/acme/api/issues/7", "--jq", ".state"): (0, "open\n"),
        }
    )

    result = fetch_states([GH_ISSUE, GH_PR], run=run)

    assert result.states == {GH_ISSUE: CLOSED, GH_PR: OPEN}


def test_fetch_states_github_failure_is_unknown():
    run = FakeRunner({("gh", "api", "repos/acme/api/issues/12", "--jq", ".state"): (1, "")})

    result = fetch_states([GH_ISSUE], run=run)

    assert (result.states, list(result.unknown)) == ({}, [GH_ISSUE])


def test_fetch_states_jira_batches_keys_and_reads_status_category():
    args = ("twg", "jira", "workitem", "get", "API-18", "API-19", "--fields", "status", "-o", "json")
    run = FakeRunner({args: (0, jira_reply(SITE, [jira_item("API-18", "done"), jira_item("API-19", "new")]))})

    result = fetch_states([JIRA, JIRA_2], run=run)

    assert (result.states, len(run.calls)) == ({JIRA: CLOSED, JIRA_2: OPEN}, 1)


def test_fetch_states_bitbucket_one_pr_reads_bare_object():
    args = ("twg", "bb", "prs", "get", "1", "--repo", "acme/fat", "-o", "json")
    run = FakeRunner({args: (0, json.dumps({"id": 1, "state": "MERGED"}))})

    result = fetch_states([BB_PR], run=run)

    assert result.states == {BB_PR: CLOSED}


def test_fetch_states_bitbucket_several_prs_read_items_despite_exit_code():
    args = ("twg", "bb", "prs", "get", "1", "2", "--repo", "acme/fat", "-o", "json")
    items = [
        {"input": "1", "ok": True, "data": {"id": 1, "state": "OPEN"}},
        {"input": "2", "ok": False, "error": {"message": "Resource not found"}},
    ]
    run = FakeRunner({args: (3, json.dumps({"items": items, "partial": True}))})

    result = fetch_states([BB_PR, BB_PR_2], run=run)

    assert (result.states, list(result.unknown)) == ({BB_PR: OPEN}, [BB_PR_2])


MISSING_ITEM = {"input": "API-18", "ok": False, "error": {"message": "Issue does not exist", "status": 404}}


@pytest.mark.parametrize(
    ("url", "answers", "reason"),
    [
        (GH_ISSUE, {}, "gh"),
        (JIRA, {JIRA_GET: (0, jira_reply(SITE, [MISSING_ITEM]))}, "Issue does not exist"),
        (
            JIRA,
            {JIRA_GET: (0, jira_reply("other.atlassian.net", [jira_item("API-18", "done")]))},
            "other.atlassian.net",
        ),
        (GITLAB, {}, "no supported tracker"),
    ],
    ids=["missing cli", "missing jira item", "jira site other than logged in", "unsupported url"],
)
def test_fetch_states_unknown_state_gives_the_reason(url, answers, reason):
    result = fetch_states([url], run=FakeRunner(answers))

    assert reason in result.unknown[url]
