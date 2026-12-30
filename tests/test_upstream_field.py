"""`upstream`: the list of links to a note's issues and pull requests on a tracker, shown in the roadmap."""

import pytest

PR = "https://github.com/acme/api/pull/7"
JIRA = "https://acme.atlassian.net/browse/API-18"


def test_issue_edit_upstream_sets_the_link_shown_in_the_upstream_column(realm):
    path = realm.issue("A")
    realm.ok("issue", "edit", str(path), "--upstream", PR)

    realm.ok("forge")

    assert realm.meta(path)["upstream"] == [PR]
    assert "| Upstream |" in realm.roadmap()
    assert f"[#7]({PR})" in realm.roadmap()


def test_jira_upstream_passes_check_and_is_labelled_by_its_key(realm):
    realm.ok("issue", "edit", str(realm.issue("A")), "--upstream", JIRA)

    code, _ = realm.check()

    assert code == 0
    assert f"[API-18]({JIRA})" in realm.roadmap()


@pytest.mark.parametrize(
    ("written", "rewritten"),
    [(f"upstream: {PR}\n", f"upstream: [{PR}]\n"), ("upstream:\n", "upstream: []\n")],
    ids=["single url", "empty"],
)
def test_forge_writes_upstream_as_a_list(realm, written, rewritten):
    path = realm.issue("A")
    realm.edit_text(path, "upstream: []\n", written)

    realm.ok("forge")

    assert rewritten in path.read_text()


def test_forge_check_leaves_a_single_url_as_written(realm):
    path = realm.issue("A")
    realm.edit_text(path, "upstream: []\n", f"upstream: {PR}\n")

    realm.run("forge", "--check")

    assert f"upstream: {PR}\n" in path.read_text()


def test_check_upstream_that_is_not_a_url_is_an_error(realm):
    realm.edit_text(realm.issue("A"), "upstream: []\n", "upstream: [issue 7]\n")

    errors = realm.findings("error")

    assert any("upstream 'issue 7'" in m for m in errors), errors
