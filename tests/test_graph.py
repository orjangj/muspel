"""`muspel graph consumers` and `muspel graph providers`: what a change reaches, and what a participant relies on."""

import json
import unittest

from tests.test_boundaries import END_USERS, BoundaryTestCase

UI = "projects/shared/boundaries/ui.md"
API_REPO = "github.com/acme/api"


class GraphTestCase(BoundaryTestCase):
    """api is used by web and shop; web provides the `ui` boundary to end users."""

    def setUp(self):
        super().setUp()
        self.project("web", "github.com/acme/web", uses=[API_REPO])
        self.project("shop", "github.com/acme/shop", uses=[API_REPO])
        self.boundary(UI, **{"class": "ui", "providers": ["web"], "consumers": ["end-users"]})

    def project(self, name, *repos, uses=()):
        if not (self.root / "projects" / name).is_dir():
            self.assertEqual(self.run_cli("project", "add", name, f"The {name}")[0], 0)
        meta = self.root / "projects" / name / "PROJECT.md"
        repo_lines = "".join(f"  - url: {repo}\n" for repo in repos)
        uses_line = f"uses: [{', '.join(uses)}]\n" if uses else ""
        meta.write_text(f"---\ndescription: The {name}\nrepos:\n{repo_lines}{uses_line}---\n")

    def graph(self, *args):
        code, out, err = self.run_cli("graph", *args)
        return code, out, err

    def json(self, *args):
        code, out, err = self.graph(*args, "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def reached(self, doc):
        return {row["participant"]: row for row in doc["reached"]}


class ConsumersTest(GraphTestCase):
    def test_consumers_of_a_project_lists_its_users_then_what_they_provide(self):
        code, out, err = self.graph("consumers", "api")

        self.assertEqual(code, 0)
        rows = [line.split() for line in out.splitlines()]
        self.assertEqual(rows[0], ["DEPTH", "PARTICIPANT", "CLASS", "PATH"])
        self.assertIn(["1", "shop", "code", API_REPO, "─api→", "shop"], rows)
        self.assertIn(["1", "web", "code", API_REPO, "─api→", "web"], rows)
        self.assertIn(["2", "end-users", "ui", API_REPO, "─api→", "web", "─ui→", "end-users"], rows)
        self.assertEqual(err, "api reaches 3 participants\n")

    def test_consumers_json_gives_full_edges_and_the_participants(self):
        doc = self.json("consumers", "api")

        self.assertEqual(doc["start"], {"participant": "api"})
        self.assertEqual((doc["direction"], doc["depth_limit"]), ("consumers", None))
        end_users = self.reached(doc)["end-users"]
        self.assertEqual((end_users["depth"], end_users["also_via"]), (2, []))
        self.assertEqual(
            end_users["paths"],
            [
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
            ],
        )
        self.assertEqual(doc["participants"][API_REPO], {"kind": "repo", "name": "api", "project": "api"})
        self.assertEqual(doc["participants"]["web"], {"kind": "project", "repos": ["github.com/acme/web"]})
        self.assertEqual(
            doc["participants"]["end-users"],
            {"kind": "declared", "project": None, "file": END_USERS, "extends": None, "repos": []},
        )

    def test_reached_is_sorted_by_depth_then_id(self):
        doc = self.json("consumers", "api")

        self.assertEqual([row["participant"] for row in doc["reached"]], ["shop", "web", "end-users"])

    def test_depth_limit_stops_the_walk(self):
        doc = self.json("consumers", "api", "--depth", "1")

        self.assertEqual(doc["depth_limit"], 1)
        self.assertEqual(sorted(self.reached(doc)), ["shop", "web"])

    def test_a_repo_reaches_its_project_through_a_part_hop(self):
        doc = self.json("consumers", "github.com/acme/web")

        web = self.reached(doc)["web"]
        self.assertEqual(web["paths"], [[{"hop": "part", "part": "github.com/acme/web", "whole": "web"}]])
        self.assertEqual(self.reached(doc)["end-users"]["depth"], 2)

    def test_a_participant_reached_through_two_boundaries_gets_a_path_for_each(self):
        emails = "projects/shared/boundaries/emails.md"
        self.boundary(emails, **{"class": "data", "providers": ["shop"], "consumers": ["end-users"]})

        end_users = self.reached(self.json("consumers", "api"))["end-users"]

        self.assertEqual([path[-1]["boundary"] for path in end_users["paths"]], ["emails", "ui"])
        self.assertEqual(end_users["also_via"], [])

    def test_other_ways_in_through_the_same_boundary_are_named(self):
        self.boundary(UI, **{"class": "ui", "providers": ["web", "shop"], "consumers": ["end-users"]})

        end_users = self.reached(self.json("consumers", "api"))["end-users"]

        self.assertEqual(len(end_users["paths"]), 1)
        self.assertEqual(end_users["also_via"], [{"participant": "web", "boundary": "ui"}])

    def test_the_table_counts_the_other_ways_in_at_the_end_of_the_path(self):
        self.boundary(UI, **{"class": "ui", "providers": ["web", "shop"], "consumers": ["end-users"]})

        _, out, _ = self.graph("consumers", "api")

        rows = [line.split() for line in out.splitlines()]
        self.assertIn(["2", "end-users", "ui", API_REPO, "─api→", "shop", "─ui→", "end-users", "(+1)"], rows)

    def test_table_depth_is_the_length_of_the_path_in_the_row(self):
        status = "projects/shared/boundaries/status.md"
        self.boundary(status, **{"class": "service", "providers": ["api"], "consumers": ["end-users"]})

        _, out, _ = self.graph("consumers", "api")

        rows = [line.split() for line in out.splitlines()[1:]]
        self.assertIn(["1", "end-users", "service", "api", "─status→", "end-users"], rows)
        self.assertIn(["2", "end-users", "ui", API_REPO, "─api→", "web", "─ui→", "end-users"], rows)
        self.assertEqual([row[0] for row in rows], sorted(row[0] for row in rows))

    def test_a_boundary_of_another_class_than_code_ends_the_path(self):
        self.write("projects/shared/participants/support.md", "# Support\n")
        tickets = "projects/shared/boundaries/tickets.md"
        self.boundary(tickets, **{"class": "service", "providers": ["end-users"], "consumers": ["support"]})

        self.assertNotIn("support", self.reached(self.json("consumers", "web")))
        self.assertIn("support", self.reached(self.json("consumers", "end-users")))

    def test_a_code_edge_carries_the_change_on(self):
        doc = self.json("consumers", "api")

        self.assertEqual(self.reached(doc)["end-users"]["depth"], 2)

    def test_a_part_hop_after_the_end_names_the_whole_and_goes_no_further(self):
        self.write("projects/shared/participants/support.md", "# Support\n")
        orders = "projects/shared/boundaries/orders.md"
        self.boundary(orders, **{"class": "protocol", "providers": ["web"], "consumers": ["github.com/acme/shop"]})
        invoices = "projects/shared/boundaries/invoices.md"
        self.boundary(invoices, **{"class": "data", "providers": ["shop"], "consumers": ["support"]})

        reached = self.reached(self.json("consumers", "web"))

        part = {"hop": "part", "part": "github.com/acme/shop", "whole": "shop"}
        self.assertEqual(reached["shop"]["paths"][0][-1], part)
        self.assertNotIn("support", reached)

    def test_a_participant_first_reached_past_the_end_is_walked_on_from_a_later_open_path(self):
        self.write("projects/shared/participants/support.md", "# Support\n")
        status = "projects/shared/boundaries/status.md"
        self.boundary(status, **{"class": "service", "providers": ["github.com/acme/api"], "consumers": ["web"]})
        help_ = "projects/shared/boundaries/help.md"
        self.boundary(help_, **{"class": "data", "providers": ["web"], "consumers": ["support"]})

        reached = self.reached(self.json("consumers", "api"))

        self.assertEqual(reached["support"]["paths"][0][0]["boundary"], "api")

    def test_a_two_way_boundary_ends_the_walk(self):
        sync = "projects/shared/boundaries/sync.md"
        self.boundary(sync, **{"class": "protocol", "providers": ["web", "shop"], "consumers": ["web", "shop"]})

        doc = self.json("consumers", "api")

        self.assertEqual([row["participant"] for row in doc["reached"]], ["shop", "web", "end-users"])

    def test_consumers_of_a_boundary_start_at_its_providers(self):
        doc = self.json("consumers", "--boundary", "ui")

        self.assertEqual(doc["start"], {"boundary": "ui"})
        end_users = self.reached(doc)["end-users"]
        self.assertEqual((end_users["depth"], end_users["paths"][0][0]["provider"]), (1, "web"))
        self.assertNotIn("shop", self.reached(doc))

    def test_nothing_reached_exits_zero(self):
        code, out, err = self.graph("consumers", "end-users")

        self.assertEqual((code, out), (0, ""))
        self.assertEqual(err, "end-users reaches 0 participants\n")


class ProvidersTest(GraphTestCase):
    def test_providers_of_a_project_lists_its_repos_and_what_it_uses(self):
        doc = self.json("providers", "web")

        self.assertEqual(doc["direction"], "providers")
        reached = self.reached(doc)
        self.assertEqual(reached[API_REPO]["paths"][0][0]["source"], "uses")
        self.assertEqual(
            reached["github.com/acme/web"]["paths"],
            [[{"hop": "part", "part": "github.com/acme/web", "whole": "web"}]],
        )

    def test_providers_table_reads_from_the_start(self):
        code, out, err = self.graph("providers", "end-users")

        self.assertEqual(code, 0)
        rows = [line.split() for line in out.splitlines()]
        self.assertIn(["1", "web", "ui", "end-users", "←ui─", "web"], rows)
        self.assertIn(["2", "api", "code", "end-users", "←ui─", "web", "←api─", "api"], rows)
        web_repo = "github.com/acme/web"
        self.assertIn(["2", web_repo, "part", "end-users", "←ui─", "web", "⊃", web_repo], rows)
        self.assertEqual(err.splitlines()[0], "end-users relies on 3 participants")

    def test_providers_cross_one_boundary_of_another_class_next_to_the_start_only(self):
        self.write("projects/shared/participants/support.md", "# Support\n")
        tickets = "projects/shared/boundaries/tickets.md"
        self.boundary(tickets, **{"class": "service", "providers": ["support"], "consumers": ["web"]})

        reached = self.reached(self.json("providers", "end-users"))

        self.assertIn(API_REPO, reached)
        self.assertNotIn("support", reached)

    def test_providers_of_a_project_cross_its_repos_then_one_boundary(self):
        orders = "projects/shared/boundaries/orders.md"
        self.boundary(orders, **{"class": "protocol", "providers": ["web"], "consumers": ["github.com/acme/shop"]})

        reached = self.reached(self.json("providers", "shop"))

        self.assertEqual([hop["hop"] for hop in reached["web"]["paths"][0]], ["part", "edge"])


class GraphErrorsTest(GraphTestCase):
    def test_an_unknown_participant_fails(self):
        code, _, err = self.graph("consumers", "nobody")

        self.assertEqual(code, 2)
        self.assertIn('"nobody" is not a repo, project or participant', err)

    def test_an_unknown_boundary_fails(self):
        code, _, err = self.graph("consumers", "--boundary", "nothing")

        self.assertEqual(code, 2)
        self.assertIn('no boundary "nothing"', err)

    def test_a_short_repo_name_two_repos_share_fails_with_their_urls(self):
        self.project("cli", "github.com/acme/tools")
        self.project("workstation", "github.com/me/tools")

        code, _, err = self.graph("consumers", "tools")

        self.assertEqual(code, 2)
        self.assertIn("matches github.com/acme/tools and github.com/me/tools; use the URL", err)


class GraphWarningsTest(GraphTestCase):
    def test_a_warning_on_a_boundary_of_the_walk_is_in_the_json_and_on_stderr(self):
        self.write("projects/web/participants/qa.md", "# QA for web\n")
        self.boundary(UI, **{"class": "ui", "providers": ["web", "shop"], "consumers": ["end-users", "web:qa"]})

        code, out, err = self.graph("consumers", "api", "--json")

        self.assertEqual(code, 0)
        warning = "shop and web provide it; web:qa consumes it, shop:qa does not"
        self.assertEqual(json.loads(out)["warnings"], [{"path": UI, "message": warning}])
        self.assertIn(f"{UI}: warning: {warning}", err)

    def test_no_warnings_is_an_empty_list(self):
        self.assertEqual(self.json("consumers", "api")["warnings"], [])


if __name__ == "__main__":
    unittest.main()
