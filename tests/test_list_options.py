"""List fields: `upstream`, `blocked_by` and `evidence` hold lists; a repeated option sets the list, and `--append`
and `--remove` change it."""

import pytest

ISSUE = "https://github.com/acme/api/issues/41"
PR = "https://github.com/acme/api/pull/57"
BACKPORT = "https://github.com/acme/api/pull/63"


@pytest.fixture
def task(realm):
    """realm with task api:1."""
    realm.issue("Retry failed webhooks")
    return realm


def row(realm, ref="api:1"):
    """The `issue list --all --json` row of ref."""
    return next(r for r in realm.json("issue", "list", "--all")["issues"] if r["ref"] == ref)


def test_issue_list_upstream_single_url_reads_as_a_list(task):
    task.edit_text(task.note("api:1"), "upstream: []\n", f"upstream: {ISSUE}\n")

    assert row(task)["upstream"] == [ISSUE]


def test_issue_edit_upstream_repeated_sets_the_list(task):
    task.ok("issue", "edit", "api:1", "--upstream", ISSUE, "--upstream", PR)

    assert row(task)["upstream"] == [ISSUE, PR]


def test_issue_edit_append_adds_to_the_list(task):
    task.ok("issue", "edit", "api:1", "--upstream", ISSUE)

    task.ok("issue", "edit", "api:1", "--append", "--upstream", PR, "--upstream", BACKPORT)

    assert row(task)["upstream"] == [ISSUE, PR, BACKPORT]


def test_issue_edit_append_applies_to_every_list_option_in_the_call(task):
    task.issue("Upgrade the driver")
    task.ok("issue", "edit", "api:1", "--upstream", ISSUE)

    task.ok("issue", "edit", "api:1", "--append", "--upstream", PR, "--blocked-by", "api:2")

    assert (row(task)["upstream"], row(task)["blocked_by"]) == ([ISSUE, PR], ["api:2"])


def test_issue_edit_append_without_a_list_option_is_a_usage_error(task):
    assert "--append" in task.refused("issue", "edit", "api:1", "--append", "--plan", "now")


def test_issue_edit_remove_drops_from_the_list(task):
    task.ok("issue", "edit", "api:1", "--upstream", ISSUE, "--upstream", PR)

    task.ok("issue", "edit", "api:1", "--remove", "--upstream", ISSUE)

    assert row(task)["upstream"] == [PR]


def test_issue_edit_remove_value_not_in_the_list_is_a_usage_error_naming_the_values(task):
    task.ok("issue", "edit", "api:1", "--upstream", ISSUE)

    err = task.refused("issue", "edit", "api:1", "--remove", "--upstream", PR)

    assert ISSUE in err


def test_issue_edit_remove_drops_a_blocker_given_by_ref(task):
    task.issue("Upgrade the driver")
    task.issue("Pin the client")
    task.ok("issue", "edit", "api:1", "--blocked-by", "api:2", "--blocked-by", "api:3")

    task.ok("issue", "edit", "api:1", "--remove", "--blocked-by", "api:2")

    assert row(task)["blocked_by"] == ["api:3"]
