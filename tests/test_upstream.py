import json
import unittest

from muspel.upstream import CLOSED, OPEN, fetch_states, kind_of, short_ref

GH_ISSUE = "https://github.com/acme/api/issues/12"
GH_PR = "https://github.com/acme/api/pull/7"
JIRA = "https://acme.atlassian.net/browse/API-18"
JIRA_2 = "https://acme.atlassian.net/browse/API-19"
BB_PR = "https://bitbucket.org/acme/fat/pull-requests/1"
BB_PR_2 = "https://bitbucket.org/acme/fat/pull-requests/2"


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


class KindOfTest(unittest.TestCase):
    def test_kind_of_github_issue_and_pr_are_github(self):
        self.assertEqual([kind_of(GH_ISSUE), kind_of(GH_PR)], ["github", "github"])

    def test_kind_of_jira_browse_url_is_jira(self):
        self.assertEqual(kind_of(JIRA), "jira")

    def test_kind_of_bitbucket_pr_is_bitbucket(self):
        self.assertEqual(kind_of(BB_PR), "bitbucket")

    def test_kind_of_other_url_is_none(self):
        self.assertIsNone(kind_of("https://gitlab.example.com/acme/api/-/issues/3"))


class ShortRefTest(unittest.TestCase):
    def test_short_ref_no_links_is_empty(self):
        self.assertEqual(short_ref([]), "")

    def test_short_ref_github_issue_and_pr_are_owner_repo_number(self):
        self.assertEqual([short_ref([GH_ISSUE]), short_ref([GH_PR])], ["acme/api#12", "acme/api#7"])

    def test_short_ref_jira_is_the_key(self):
        self.assertEqual(short_ref([JIRA]), "API-18")

    def test_short_ref_bitbucket_pr_is_owner_repo_number(self):
        self.assertEqual(short_ref([BB_PR]), "acme/fat#1")

    def test_short_ref_other_url_is_its_last_path_part(self):
        self.assertEqual(short_ref(["https://example.com/tickets/77/"]), "77")

    def test_short_ref_several_links_counts_the_rest(self):
        self.assertEqual(short_ref([GH_ISSUE, JIRA, BB_PR]), "acme/api#12 +2")


class FetchStatesTest(unittest.TestCase):
    def test_fetch_states_no_urls_runs_nothing(self):
        run = FakeRunner({})

        result = fetch_states([], run=run)

        self.assertEqual((result.states, result.unknown, run.calls), ({}, {}, []))

    def test_fetch_states_github_reads_state_by_api(self):
        run = FakeRunner(
            {
                ("gh", "api", "repos/acme/api/issues/12", "--jq", ".state"): (0, "closed\n"),
                ("gh", "api", "repos/acme/api/issues/7", "--jq", ".state"): (0, "open\n"),
            }
        )

        result = fetch_states([GH_ISSUE, GH_PR], run=run)

        self.assertEqual(result.states, {GH_ISSUE: CLOSED, GH_PR: OPEN})

    def test_fetch_states_github_failure_is_unknown(self):
        run = FakeRunner({("gh", "api", "repos/acme/api/issues/12", "--jq", ".state"): (1, "")})

        result = fetch_states([GH_ISSUE], run=run)

        self.assertEqual((result.states, list(result.unknown)), ({}, [GH_ISSUE]))

    def test_fetch_states_missing_cli_is_unknown_with_reason(self):
        result = fetch_states([GH_ISSUE], run=FakeRunner({}))

        self.assertIn("gh", result.unknown[GH_ISSUE])

    def test_fetch_states_jira_batches_keys_and_reads_status_category(self):
        args = ("twg", "jira", "workitem", "get", "API-18", "API-19", "--fields", "status", "-o", "json")
        reply = jira_reply("acme.atlassian.net", [jira_item("API-18", "done"), jira_item("API-19", "new")])
        run = FakeRunner({args: (0, reply)})

        result = fetch_states([JIRA, JIRA_2], run=run)

        self.assertEqual((result.states, len(run.calls)), ({JIRA: CLOSED, JIRA_2: OPEN}, 1))

    def test_fetch_states_jira_missing_item_is_unknown(self):
        args = ("twg", "jira", "workitem", "get", "API-18", "--fields", "status", "-o", "json")
        failed = {"input": "API-18", "ok": False, "error": {"message": "Issue does not exist", "status": 404}}
        run = FakeRunner({args: (0, jira_reply("acme.atlassian.net", [failed]))})

        result = fetch_states([JIRA], run=run)

        self.assertIn("Issue does not exist", result.unknown[JIRA])

    def test_fetch_states_jira_other_site_than_logged_in_is_unknown(self):
        args = ("twg", "jira", "workitem", "get", "API-18", "--fields", "status", "-o", "json")
        run = FakeRunner({args: (0, jira_reply("other.atlassian.net", [jira_item("API-18", "done")]))})

        result = fetch_states([JIRA], run=run)

        self.assertIn("other.atlassian.net", result.unknown[JIRA])

    def test_fetch_states_bitbucket_one_pr_reads_bare_object(self):
        args = ("twg", "bb", "prs", "get", "1", "--repo", "acme/fat", "-o", "json")
        run = FakeRunner({args: (0, json.dumps({"id": 1, "state": "MERGED"}))})

        result = fetch_states([BB_PR], run=run)

        self.assertEqual(result.states, {BB_PR: CLOSED})

    def test_fetch_states_bitbucket_several_prs_read_items_despite_exit_code(self):
        args = ("twg", "bb", "prs", "get", "1", "2", "--repo", "acme/fat", "-o", "json")
        items = [
            {"input": "1", "ok": True, "data": {"id": 1, "state": "OPEN"}},
            {"input": "2", "ok": False, "error": {"message": "Resource not found"}},
        ]
        run = FakeRunner({args: (3, json.dumps({"items": items, "partial": True}))})

        result = fetch_states([BB_PR, BB_PR_2], run=run)

        self.assertEqual((result.states, list(result.unknown)), ({BB_PR: OPEN}, [BB_PR_2]))

    def test_fetch_states_unsupported_url_is_unknown(self):
        url = "https://gitlab.example.com/acme/api/-/issues/3"

        result = fetch_states([url], run=FakeRunner({}))

        self.assertIn("no supported tracker", result.unknown[url])


if __name__ == "__main__":
    unittest.main()
