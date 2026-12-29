"""Boundaries and participants: declared in project folders, checked by `muspel forge --check`."""

import unittest

from tests.test_cli import CliTestCase

CHECKOUT = "projects/shared/boundaries/checkout.md"
END_USERS = "projects/shared/participants/end-users.md"
WEB_QA = "projects/web/participants/qa.md"


def frontmatter(**fields):
    lines = []
    for key, value in fields.items():
        lines.append(f"{key}: {'[' + ', '.join(value) + ']' if isinstance(value, list) else value}")
    return "---\n" + "\n".join(lines) + "\n---\n"


class BoundaryTestCase(CliTestCase):
    def setUp(self):
        super().setUp()
        self.assertEqual(self.run_cli("realm", "init", "--no-snapshots", str(self.root))[0], 0)
        self.project("api", "github.com/acme/api")
        self.project("web", "github.com/acme/web")
        self.write(END_USERS, "# End users\n\nPeople who use the shop. Tell support.\n")

    def write(self, path, text):
        file = self.root / path
        file.parent.mkdir(parents=True, exist_ok=True)
        file.write_text(text)

    def project(self, name, *repos):
        self.assertEqual(self.run_cli("project", "add", name, f"The {name}")[0], 0)
        meta = self.root / "projects" / name / "PROJECT.md"
        repo_lines = "".join(f"  - url: {repo}\n" for repo in repos)
        meta.write_text(f"---\ndescription: The {name}\nrepos:\n{repo_lines}---\n")

    def boundary(self, path=CHECKOUT, **fields):
        fields.setdefault("class", "service")
        self.write(path, frontmatter(**fields) + "\n# Checkout API\n")

    def check(self):
        self.run_cli("forge")  # current roadmaps, so --check exits on findings alone
        code, out, _ = self.run_cli("forge", "--check")
        return code, [line for line in out.splitlines() if "/boundaries/" in line or "/participants/" in line]


class ZeroBoundariesTest(BoundaryTestCase):
    def test_check_on_a_realm_without_boundaries_reports_nothing_about_them(self):
        self.project("workstation", "github.com/me/dotfiles")
        (self.root / END_USERS).unlink()

        _, lines = self.check()

        self.assertEqual(lines, [])


class ValidBoundaryTest(BoundaryTestCase):
    def test_check_accepts_a_boundary_naming_a_project_and_a_shared_participant(self):
        self.boundary(providers=["api"], consumers=["web", "end-users"])

        code, lines = self.check()

        self.assertEqual((code, lines), (0, []))

    def test_check_accepts_a_repo_by_url_and_by_short_name(self):
        self.boundary(providers=["github.com/acme/api"], consumers=["web", "end-users"])
        self.boundary(
            "projects/shared/boundaries/assets.md", providers=["web"], consumers=["api", "end-users"], spec="docs/x.md"
        )

        _, lines = self.check()

        self.assertEqual(lines, [])

    def test_check_accepts_a_project_participant_and_its_repos_by_short_name(self):
        self.write(WEB_QA, "---\nrepos:\n  - url: github.com/acme/web-e2e\n---\n\n# QA\n")
        self.boundary(providers=["api"], consumers=["web", "web:qa", "web-e2e", "end-users"])

        _, lines = self.check()

        self.assertEqual(lines, [])

    def test_check_warns_on_a_participant_repo_a_project_also_lists(self):
        self.write(WEB_QA, "---\nrepos:\n  - url: github.com/acme/api\n---\n\n# QA\n")
        self.boundary(providers=["api"], consumers=["web:qa", "end-users"])

        code, lines = self.check()

        self.assertEqual(code, 0)
        self.assertEqual(
            lines, [f"{WEB_QA}: warning: repo github.com/acme/api is also listed by api, which owns it in the graph"]
        )

    def test_check_warns_on_a_repo_two_participants_list(self):
        self.write(WEB_QA, "---\nrepos:\n  - url: github.com/acme/e2e\n---\n\n# QA\n")
        ops = "projects/api/participants/ops.md"
        self.write(ops, "---\nrepos:\n  - url: github.com/acme/e2e\n---\n\n# Ops\n")
        self.boundary(providers=["api"], consumers=["web:qa", "api:ops", "end-users"])

        _, lines = self.check()

        self.assertEqual(
            lines,
            [f"{WEB_QA}: warning: repo github.com/acme/e2e is also listed by api:ops, which owns it in the graph"],
        )

    def test_check_resolves_a_project_name_before_a_short_repo_name(self):
        self.project("shop", "github.com/acme/api-gateway", "gitlab.com/other/api")
        self.boundary(providers=["api"], consumers=["web", "end-users"])

        _, lines = self.check()

        self.assertEqual(lines, [])


class BoundaryErrorsTest(BoundaryTestCase):
    def test_check_fails_on_a_name_that_is_no_repo_project_or_participant(self):
        self.boundary(providers=["api"], consumers=["web", "end-user"])

        code, lines = self.check()

        self.assertEqual(code, 1)
        self.assertIn(f'{CHECKOUT}: error: consumer "end-user" is not a repo, project or participant', lines)

    def test_check_fails_on_an_unknown_class(self):
        self.boundary(**{"class": "interface", "providers": ["api"], "consumers": ["web", "end-users"]})

        code, lines = self.check()

        self.assertEqual(code, 1)
        self.assertIn(f'{CHECKOUT}: error: class "interface" is not one of code, protocol, service, ui, data', lines)

    def test_check_fails_on_a_missing_class(self):
        self.write(CHECKOUT, frontmatter(providers=["api"], consumers=["web", "end-users"]) + "\n# Checkout\n")

        code, lines = self.check()

        self.assertEqual(code, 1)
        self.assertIn(f"{CHECKOUT}: error: no class; give one of code, protocol, service, ui, data", lines)

    def test_check_fails_on_sides_that_are_not_lists(self):
        self.boundary(providers="api", consumers=["web", "end-users"])

        code, lines = self.check()

        self.assertEqual(code, 1)
        self.assertIn(f"{CHECKOUT}: error: providers 'api' must be a list, like [api]", lines)

    def test_check_fails_on_a_short_repo_name_two_repos_share_where_a_boundary_uses_it(self):
        self.project("shop", "github.com/acme/web-e2e")
        self.write(WEB_QA, "---\nrepos:\n  - url: gitlab.com/other/web-e2e\n---\n\n# QA\n")
        self.boundary(providers=["api"], consumers=["web-e2e", "web:qa", "web", "end-users"])

        code, lines = self.check()

        self.assertEqual(code, 1)
        self.assertIn(
            f'{CHECKOUT}: error: repo "web-e2e" matches github.com/acme/web-e2e and gitlab.com/other/web-e2e; '
            "use the URL",
            lines,
        )

    def test_check_accepts_two_repos_sharing_a_short_name_no_boundary_uses(self):
        self.project("shop", "github.com/acme/tools")
        self.project("workstation", "github.com/me/tools")
        self.boundary(providers=["api"], consumers=["web", "end-users"])

        code, lines = self.check()

        self.assertEqual((code, lines), (0, []))

    def test_check_fails_on_a_shared_participant_named_as_a_project(self):
        self.write("projects/shared/participants/web.md", "# Web\n")
        self.boundary(providers=["api"], consumers=["web", "end-users"])

        code, lines = self.check()

        self.assertEqual(code, 1)
        self.assertIn('projects/shared/participants/web.md: error: "web" is also a project', lines)

    def test_check_fails_on_a_project_participant_with_bad_repos(self):
        self.write(WEB_QA, "---\nrepos: web-e2e\n---\n\n# QA\n")
        self.boundary(providers=["api"], consumers=["web", "web:qa", "end-users"])

        code, lines = self.check()

        self.assertEqual(code, 1)
        self.assertIn(f"{WEB_QA}: error: repos 'web-e2e' must be a list, like [github.com/acme/api]", lines)

    def test_check_warns_on_an_unknown_boundary_key(self):
        self.boundary(providers=["api"], consumers=["web", "end-users"], owner="team")

        code, lines = self.check()

        self.assertEqual(code, 0)
        self.assertEqual(len([line for line in lines if "warning" in line and "owner" in line]), 1)

    def test_check_warns_on_boundaries_outside_the_shared_project(self):
        self.boundary("projects/web/boundaries/assets.md", providers=["web"], consumers=["end-users"])
        self.boundary(providers=["api"], consumers=["web", "end-users"])

        code, lines = self.check()

        self.assertEqual(code, 0)
        self.assertIn(
            "projects/web/boundaries/assets.md: warning: boundaries live in projects/shared/boundaries/; "
            "this file is not read",
            lines,
        )


class MissingConsumerWarningsTest(BoundaryTestCase):
    def test_w1_warns_on_a_boundary_without_consumers(self):
        self.boundary(providers=["api"], consumers=[])
        self.boundary("projects/shared/boundaries/assets.md", providers=["web"], consumers=["end-users"])

        code, lines = self.check()

        self.assertEqual(code, 0)
        self.assertEqual(lines, [f"{CHECKOUT}: warning: no consumers"])

    def test_w1_warns_on_a_boundary_without_providers(self):
        self.write(CHECKOUT, frontmatter(**{"class": "service", "consumers": ["web", "end-users"]}) + "\n# C\n")

        code, lines = self.check()

        self.assertEqual(code, 0)
        self.assertEqual(lines, [f"{CHECKOUT}: warning: no providers"])

    def test_w2_warns_on_a_shared_participant_on_no_boundary(self):
        self.boundary(providers=["api"], consumers=["web"])

        code, lines = self.check()

        self.assertEqual(code, 0)
        self.assertEqual(lines, [f"{END_USERS}: warning: on no boundary"])

    def test_w2_counts_a_shared_participant_used_through_a_project_extension(self):
        self.write("projects/shared/participants/qa.md", "# QA\n")
        self.write(WEB_QA, "# QA for web\n")
        self.boundary(providers=["api"], consumers=["web:qa", "end-users"])

        _, lines = self.check()

        self.assertEqual(lines, [])

    def test_w2_warns_on_a_project_participant_on_no_boundary(self):
        self.write(WEB_QA, "# QA for web\n")
        self.boundary(providers=["api"], consumers=["web", "end-users"])

        _, lines = self.check()

        self.assertEqual(lines, [f"{WEB_QA}: warning: on no boundary"])

    def test_w3_warns_when_a_sibling_provider_lacks_a_project_consumer(self):
        self.write(WEB_QA, "# QA for web\n")
        self.boundary(providers=["web", "api"], consumers=["web:qa", "end-users"])

        code, lines = self.check()

        self.assertEqual(code, 0)
        self.assertEqual(lines, [f"{CHECKOUT}: warning: api and web provide it; web:qa consumes it, api:qa does not"])

    def test_w3_is_quiet_when_every_provider_has_the_consumer(self):
        self.write(WEB_QA, "# QA for web\n")
        self.write("projects/api/participants/qa.md", "# QA for api\n")
        self.boundary(providers=["web", "api"], consumers=["web:qa", "api:qa", "end-users"])

        _, lines = self.check()

        self.assertEqual(lines, [])


class PostEditHookTest(BoundaryTestCase):
    def test_post_edit_reports_an_error_in_the_edited_boundary(self):
        self.boundary(providers=["api"], consumers=["web", "end-user"])
        code, err = self.hook("post-edit", {"tool_input": {"file_path": str(self.root / CHECKOUT)}})

        self.assertEqual(code, 2)
        self.assertIn('consumer "end-user" is not a repo, project or participant', err)


if __name__ == "__main__":
    unittest.main()
