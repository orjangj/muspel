"""Session start in a provider names the boundaries it provides and their direct consumers."""

import pytest

from muspel.graph import direct_consumers
from tests.conftest import API_REPO

HEADING = "Boundaries: a change here reaches"
RULE = "Before you choose a fix direction for a change here, follow Change impact analysis in the muspel skill."


@pytest.mark.parametrize(
    ("project", "repo", "expected"),
    [
        ("api", API_REPO, [("api", "code", ["shop", "web"])]),
        ("web", "github.com/acme/web", [("ui", "ui", ["end-users"])]),
        ("shop", "github.com/acme/shop", []),
    ],
    ids=["used-repo", "provider-project", "on-no-boundary"],
)
def test_direct_consumers_lists_each_boundary_provided_with_its_consumers(graph, project, repo, expected):
    found = direct_consumers(graph.tree, project, repo)

    assert found == expected


def test_direct_consumers_of_a_repo_only_uses_names_lists_its_users(graph):
    graph.project("web", "github.com/acme/web", uses=["github.com/acme/lib", API_REPO])

    found = direct_consumers(graph.tree, None, "github.com/acme/lib")

    assert found == [("lib", "code", ["web"])]


def test_session_start_in_a_provider_names_its_boundaries_then_the_impact_rule(graph):
    code, out = graph.session_start(graph.checkout("web"))

    lines = out.splitlines()
    assert code == 0
    assert lines[lines.index(HEADING) :][:3] == [HEADING, "- ui (ui): end-users", RULE]


def test_session_start_in_a_repo_on_no_boundary_says_nothing_about_boundaries(graph):
    code, out = graph.session_start(graph.checkout("shop"))

    assert code == 0
    assert HEADING not in out
    assert RULE not in out
