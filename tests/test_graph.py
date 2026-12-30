"""`muspel graph consumers` and `muspel graph providers`: what a change reaches, and what a participant relies on.

The walk runs in-process on the `graph` fixture: api's repo is used by web and shop, and web provides the `ui`
boundary to end-users. The CLI tests show the table, `--json` and the errors.
"""

import json

import pytest

from muspel.graph import CONSUMERS, PROVIDERS, run, table_rows
from muspel.tree import MuspelError
from tests.conftest import API_REPO, END_USERS, UI

WEB_REPO = "github.com/acme/web"
SUPPORT = "projects/shared/participants/support.md"


def boundary_file(name):
    return f"projects/shared/boundaries/{name}.md"


def walk(realm, name=None, direction=CONSUMERS, depth=None, boundary=None):
    """The `--json` document of a walk, without the CLI."""
    return run(realm.tree, name, boundary, direction, depth)


def reached(realm, name=None, direction=CONSUMERS, depth=None, boundary=None):
    """The participants a walk reaches, each by id with its row of the document."""
    return {row["participant"]: row for row in walk(realm, name, direction, depth, boundary)["reached"]}


def table(out):
    return [line.split() for line in out.splitlines()]


# The command


def test_graph_consumers_of_a_project_lists_its_users_then_what_they_provide(graph):
    code, out, err = graph.run("graph", "consumers", "api")

    assert code == 0
    assert table(out) == [
        ["DEPTH", "PARTICIPANT", "CLASS", "PATH"],
        ["1", "shop", "code", API_REPO, "─api→", "shop"],
        ["1", "web", "code", API_REPO, "─api→", "web"],
        ["2", "end-users", "ui", API_REPO, "─api→", "web", "─ui→", "end-users"],
    ]
    assert err == "api reaches 3 participants\n"


def test_graph_consumers_json_gives_full_edges_and_the_participants(graph):
    doc = graph.json("graph", "consumers", "api")

    assert (doc["start"], doc["direction"], doc["depth_limit"], doc["warnings"]) == (
        {"participant": "api"},
        "consumers",
        None,
        [],
    )
    end_users = doc["reached"][-1]
    assert (end_users["participant"], end_users["depth"], end_users["also_via"]) == ("end-users", 2, [])
    assert end_users["paths"] == [
        [
            {
                "hop": "edge",
                "boundary": "api",
                "class": "code",
                "provider": API_REPO,
                "consumer": "web",
                "source": "uses",
            },
            {
                "hop": "edge",
                "boundary": "ui",
                "class": "ui",
                "provider": "web",
                "consumer": "end-users",
                "source": "boundary",
            },
        ]
    ]
    assert doc["participants"][API_REPO] == {"kind": "repo", "name": "api", "project": "api"}
    assert doc["participants"]["web"] == {"kind": "project", "repos": [WEB_REPO]}
    assert doc["participants"]["end-users"] == {
        "kind": "declared",
        "project": None,
        "file": END_USERS,
        "extends": None,
        "repos": [],
    }


def test_graph_providers_table_reads_from_the_start(graph):
    code, out, err = graph.run("graph", "providers", "end-users")

    assert code == 0
    assert table(out)[1:] == [
        ["1", "web", "ui", "end-users", "←ui─", "web"],
        ["2", "api", "code", "end-users", "←ui─", "web", "←api─", "api"],
        ["2", WEB_REPO, "part", "end-users", "←ui─", "web", "⊃", WEB_REPO],
    ]
    assert err == "end-users relies on 3 participants\n"


def test_graph_consumers_reaching_nothing_prints_no_table_and_exits_zero(graph):
    code, out, err = graph.run("graph", "consumers", "end-users")

    assert (code, out, err) == (0, "", "end-users reaches 0 participants\n")


def test_graph_names_a_warning_on_a_boundary_of_the_walk_in_the_json_and_on_stderr(graph):
    graph.write("projects/web/participants/qa.md", "# QA for web\n")
    graph.boundary(UI, **{"class": "ui", "providers": ["web", "shop"], "consumers": ["end-users", "web:qa"]})

    code, out, err = graph.run("graph", "consumers", "api", "--json")

    warning = "shop and web provide it; web:qa consumes it, shop:qa does not"
    assert code == 0
    assert json.loads(out)["warnings"] == [{"path": UI, "message": warning}]
    assert f"{UI}: warning: {warning}" in err


def test_graph_with_a_short_repo_name_two_repos_share_fails_with_their_urls(graph):
    graph.project("cli", "github.com/acme/tools")
    graph.project("workstation", "github.com/me/tools")

    err = graph.refused("graph", "consumers", "tools")

    assert "matches github.com/acme/tools and github.com/me/tools; use the URL" in err


@pytest.mark.parametrize(
    ("name", "boundary", "error"),
    [("nobody", None, '"nobody" is not a repo, project or participant'), (None, "nothing", 'no boundary "nothing"')],
    ids=["participant", "boundary"],
)
def test_walk_from_an_unknown_start_fails(graph, name, boundary, error):
    with pytest.raises(MuspelError, match=error):
        walk(graph, name, boundary=boundary)


# Consumers


def test_walk_reached_is_sorted_by_depth_then_id(graph):
    doc = walk(graph, "api")

    assert [row["participant"] for row in doc["reached"]] == ["shop", "web", "end-users"]


def test_walk_with_a_depth_limit_stops_there(graph):
    doc = walk(graph, "api", depth=1)

    assert doc["depth_limit"] == 1
    assert [row["participant"] for row in doc["reached"]] == ["shop", "web"]


def test_walk_from_a_repo_reaches_its_project_through_a_part_hop(graph):
    found = reached(graph, WEB_REPO)

    assert found["web"]["paths"] == [[{"hop": "part", "part": WEB_REPO, "whole": "web"}]]
    assert found["end-users"]["depth"] == 2


def test_walk_gives_a_participant_reached_through_two_boundaries_a_path_for_each(graph):
    graph.boundary(boundary_file("emails"), **{"class": "data", "providers": ["shop"], "consumers": ["end-users"]})

    end_users = reached(graph, "api")["end-users"]

    assert [path[-1]["boundary"] for path in end_users["paths"]] == ["emails", "ui"]
    assert end_users["also_via"] == []


def test_walk_names_the_other_ways_in_through_the_same_boundary(graph):
    graph.boundary(UI, **{"class": "ui", "providers": ["web", "shop"], "consumers": ["end-users"]})

    end_users = reached(graph, "api")["end-users"]

    assert len(end_users["paths"]) == 1
    assert end_users["also_via"] == [{"participant": "web", "boundary": "ui"}]


def test_walk_ends_a_path_at_a_boundary_of_another_class_than_code(graph):
    graph.write(SUPPORT, "# Support\n")
    graph.boundary(boundary_file("tickets"), providers=["end-users"], consumers=["support"])

    assert "support" not in reached(graph, "web")
    assert "support" in reached(graph, "end-users")


def test_walk_takes_a_part_hop_after_the_end_and_goes_no_further(graph):
    graph.write(SUPPORT, "# Support\n")
    orders = {"class": "protocol", "providers": ["web"], "consumers": ["github.com/acme/shop"]}
    graph.boundary(boundary_file("orders"), **orders)
    graph.boundary(boundary_file("invoices"), **{"class": "data", "providers": ["shop"], "consumers": ["support"]})

    found = reached(graph, "web")

    assert found["shop"]["paths"][0][-1] == {"hop": "part", "part": "github.com/acme/shop", "whole": "shop"}
    assert "support" not in found


def test_walk_goes_on_from_a_participant_first_reached_past_the_end_along_a_later_open_path(graph):
    graph.write(SUPPORT, "# Support\n")
    graph.boundary(boundary_file("status"), providers=[API_REPO], consumers=["web"])
    graph.boundary(boundary_file("help"), **{"class": "data", "providers": ["web"], "consumers": ["support"]})

    found = reached(graph, "api")

    assert found["support"]["paths"][0][0]["boundary"] == "api"


def test_walk_ends_at_a_two_way_boundary(graph):
    sync = {"class": "protocol", "providers": ["web", "shop"], "consumers": ["web", "shop"]}
    graph.boundary(boundary_file("sync"), **sync)

    doc = walk(graph, "api")

    assert [row["participant"] for row in doc["reached"]] == ["shop", "web", "end-users"]


def test_walk_from_a_boundary_starts_at_its_providers(graph):
    doc = walk(graph, boundary="ui")

    assert doc["start"] == {"boundary": "ui"}
    assert [(row["participant"], row["depth"]) for row in doc["reached"]] == [("end-users", 1)]
    assert doc["reached"][0]["paths"][0][0]["provider"] == "web"


# Providers


def test_walk_providers_of_a_project_lists_its_repos_and_what_it_uses(graph):
    found = reached(graph, "web", PROVIDERS)

    assert found[API_REPO]["paths"][0][0]["source"] == "uses"
    assert found[WEB_REPO]["paths"] == [[{"hop": "part", "part": WEB_REPO, "whole": "web"}]]


def test_walk_providers_cross_one_boundary_of_another_class_next_to_the_start_only(graph):
    graph.write(SUPPORT, "# Support\n")
    graph.boundary(boundary_file("tickets"), providers=["support"], consumers=["web"])

    found = reached(graph, "end-users", PROVIDERS)

    assert API_REPO in found
    assert "support" not in found


def test_walk_providers_of_a_project_cross_its_repos_then_one_boundary(graph):
    orders = {"class": "protocol", "providers": ["web"], "consumers": ["github.com/acme/shop"]}
    graph.boundary(boundary_file("orders"), **orders)

    found = reached(graph, "shop", PROVIDERS)

    assert [hop["hop"] for hop in found["web"]["paths"][0]] == ["part", "edge"]


# The table


def test_table_counts_the_other_ways_in_at_the_end_of_the_path(graph):
    graph.boundary(UI, **{"class": "ui", "providers": ["web", "shop"], "consumers": ["end-users"]})

    rows = table_rows(walk(graph, "api"))

    assert rows[-1] == [2, "end-users", "ui", f"{API_REPO} ─api→ shop ─ui→ end-users (+1)"]


def test_table_depth_is_the_length_of_the_path_in_the_row(graph):
    graph.boundary(boundary_file("status"), providers=["api"], consumers=["end-users"])

    rows = table_rows(walk(graph, "api"))

    assert [row[0] for row in rows] == [1, 1, 1, 2]
    assert [1, "end-users", "service", "api ─status→ end-users"] in rows
    assert [2, "end-users", "ui", f"{API_REPO} ─api→ web ─ui→ end-users"] in rows
