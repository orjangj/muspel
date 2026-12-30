"""Boundaries and participants: declared in project folders, checked by `muspel forge --check`."""

import pytest

from muspel.boundaries import findings, load
from tests.conftest import END_USERS

CHECKOUT = "projects/shared/boundaries/checkout.md"
WEB_QA = "projects/web/participants/qa.md"
API_QA = "projects/api/participants/qa.md"


def found(realm):
    """`path: level: message` of each finding on the boundaries and participants, from the declarations alone."""
    return [
        f"{path.relative_to(realm.root)}: {level}: {message}" for path, level, message in findings(load(realm.tree))
    ]


# Declarations that pass


def test_findings_of_a_realm_without_boundaries_or_participants_are_empty(realm):
    realm.project("api", "github.com/acme/api")

    assert found(realm) == []


@pytest.mark.parametrize(
    "providers",
    [["api"], ["github.com/acme/api"], ["web-e2e"]],
    ids=["project", "repo-url", "repo-short-name"],
)
def test_findings_accept_a_provider_named_as_a_project_or_a_repo(participants, providers):
    participants.project("shop", "github.com/acme/web-e2e")
    participants.boundary(CHECKOUT, providers=providers, consumers=["web", "end-users"])

    assert found(participants) == []


def test_findings_accept_a_project_participant_and_its_repos_by_short_name(participants):
    participants.write(WEB_QA, "---\nrepos:\n  - url: github.com/acme/web-e2e\n---\n\n# QA\n")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web", "web:qa", "web-e2e", "end-users"])

    assert found(participants) == []


def test_findings_resolve_a_project_name_before_a_short_repo_name(participants):
    participants.project("shop", "github.com/acme/api-gateway", "gitlab.com/other/api")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web", "end-users"])

    assert found(participants) == []


def test_findings_accept_two_repos_sharing_a_short_name_no_boundary_uses(participants):
    participants.project("shop", "github.com/acme/tools")
    participants.project("workstation", "github.com/me/tools")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web", "end-users"])

    assert found(participants) == []


def test_findings_count_a_shared_participant_used_through_a_project_extension(participants):
    participants.write("projects/shared/participants/qa.md", "# QA\n")
    participants.write(WEB_QA, "# QA for web\n")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web:qa", "end-users"])

    assert found(participants) == []


def test_findings_are_quiet_when_every_sibling_provider_has_the_project_consumer(participants):
    participants.write(WEB_QA, "# QA for web\n")
    participants.write(API_QA, "# QA for api\n")
    participants.boundary(CHECKOUT, providers=["web", "api"], consumers=["web:qa", "api:qa", "end-users"])

    assert found(participants) == []


# Problems in one boundary file

CLASSES = "code, protocol, service, ui, data"


@pytest.mark.parametrize(
    ("fields", "finding"),
    [
        (
            {"providers": ["api"], "consumers": ["web", "end-user"]},
            'error: consumer "end-user" is not a repo, project or participant',
        ),
        (
            {"class": "interface", "providers": ["api"], "consumers": ["web", "end-users"]},
            f'error: class "interface" is not one of {CLASSES}',
        ),
        (
            {"class": None, "providers": ["api"], "consumers": ["web", "end-users"]},
            f"error: no class; give one of {CLASSES}",
        ),
        ({"providers": "api", "consumers": ["web", "end-users"]}, "error: providers 'api' must be a list, like [api]"),
        ({"providers": ["api"], "consumers": ["web", "end-users"], "owner": "team"}, "warning: unknown key 'owner'"),
        ({"providers": ["api"], "consumers": []}, "warning: no consumers"),
        ({"consumers": ["web", "end-users"]}, "warning: no providers"),
    ],
    ids=["unknown-name", "unknown-class", "no-class", "side-not-a-list", "unknown-key", "no-consumers", "no-providers"],
)
def test_findings_on_a_boundary_name_its_problem(participants, fields, finding):
    participants.boundary(CHECKOUT, **fields)

    assert f"{CHECKOUT}: {finding}" in found(participants)


def test_findings_on_a_short_repo_name_two_repos_share_where_a_boundary_uses_it_is_an_error(participants):
    participants.project("shop", "github.com/acme/web-e2e")
    participants.write(WEB_QA, "---\nrepos:\n  - url: gitlab.com/other/web-e2e\n---\n\n# QA\n")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web-e2e", "web:qa", "web", "end-users"])

    assert found(participants) == [
        f'{CHECKOUT}: error: repo "web-e2e" matches github.com/acme/web-e2e and gitlab.com/other/web-e2e; use the URL'
    ]


def test_findings_warn_when_a_sibling_provider_lacks_a_project_consumer(participants):
    participants.write(WEB_QA, "# QA for web\n")
    participants.boundary(CHECKOUT, providers=["web", "api"], consumers=["web:qa", "end-users"])

    assert found(participants) == [f"{CHECKOUT}: warning: api and web provide it; web:qa consumes it, api:qa does not"]


def test_findings_warn_on_a_boundary_outside_the_shared_project_and_do_not_read_it(participants):
    participants.boundary("projects/web/boundaries/assets.md", providers=["web"], consumers=["end-usr"])
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web", "end-users"])

    assert found(participants) == [
        "projects/web/boundaries/assets.md: warning: boundaries live in projects/shared/boundaries/; "
        "this file is not read"
    ]


# Problems in participant files


def test_findings_warn_on_a_participant_repo_a_project_also_lists(participants):
    participants.write(WEB_QA, "---\nrepos:\n  - url: github.com/acme/api\n---\n\n# QA\n")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web:qa", "end-users"])

    assert found(participants) == [
        f"{WEB_QA}: warning: repo github.com/acme/api is also listed by api, which owns it in the graph"
    ]


def test_findings_warn_on_a_repo_two_participants_list(participants):
    participants.write(WEB_QA, "---\nrepos:\n  - url: github.com/acme/e2e\n---\n\n# QA\n")
    participants.write("projects/api/participants/ops.md", "---\nrepos:\n  - url: github.com/acme/e2e\n---\n\n# Ops\n")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web:qa", "api:ops", "end-users"])

    assert found(participants) == [
        f"{WEB_QA}: warning: repo github.com/acme/e2e is also listed by api:ops, which owns it in the graph"
    ]


def test_findings_on_a_shared_participant_named_as_a_project_are_an_error(participants):
    participants.write("projects/shared/participants/web.md", "# Web\n")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web", "end-users"])

    assert 'projects/shared/participants/web.md: error: "web" is also a project' in found(participants)


def test_findings_on_a_project_participant_with_repos_not_a_list_are_an_error(participants):
    participants.write(WEB_QA, "---\nrepos: web-e2e\n---\n\n# QA\n")
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web", "web:qa", "end-users"])

    assert f"{WEB_QA}: error: repos 'web-e2e' must be a list, like [github.com/acme/api]" in found(participants)


@pytest.mark.parametrize(
    ("consumers", "participant"),
    [(["web", "web:qa"], END_USERS), (["web", "end-users"], WEB_QA)],
    ids=["shared", "project"],
)
def test_findings_warn_on_a_participant_on_no_boundary(participants, consumers, participant):
    participants.write(WEB_QA, "# QA for web\n")
    participants.boundary(CHECKOUT, providers=["api"], consumers=consumers)

    assert found(participants) == [f"{participant}: warning: on no boundary"]


# Through check and the hook


def test_check_reports_a_boundary_error(participants):
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web", "end-user"])

    errors = participants.findings("error")

    assert errors == ['consumer "end-user" is not a repo, project or participant']


def test_post_edit_of_a_boundary_with_an_error_exits_two_with_it(participants):
    participants.boundary(CHECKOUT, providers=["api"], consumers=["web", "end-user"])

    code, err = participants.hook("post-edit", {"tool_input": {"file_path": str(participants.root / CHECKOUT)}})

    assert code == 2
    assert 'consumer "end-user" is not a repo, project or participant' in err
