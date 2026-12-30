"""`check` finds what is wrong in the realm: errors for notes muspel cannot rank, warnings for notes it can but
should not have to."""

import pytest

from muspel.check import check_tree
from tests.helpers import TODAY

TRACKER_LINKS = [
    "https://github.com/acme/api/issues/12",
    "https://github.com/acme/api/pull/7",
    "https://acme.atlassian.net/browse/API-18",
    "https://bitbucket.org/acme/api/pull-requests/12",
    "https://example.org/tickets/9",
]
BAD_TRACKER_LINKS = [
    ("https://github.com/acme/api/tree/main", "is not a GitHub issue or pull request URL"),
    ("https://acme.atlassian.net/jira/API-18", "is not a Jira issue URL, like https://<site>.atlassian.net/browse/"),
    ("https://bitbucket.org/acme/api/issues/3", "is not a Bitbucket pull request URL, like https://bitbucket.org/"),
]
UNSCORED = {"job_size": None, "risk_reduction": None, "business_value": None}
REPOS_AND_USES = "repos: [github.com/acme/api]\nuses: [github.com/acme/lib]"


@pytest.fixture
def two(realm):
    """realm with projects api and web."""
    realm.ok("project", "add", "web", "Frontend")
    return realm


def write_notes(realm, notes):
    """Write each (project, slug, meta) of notes by hand."""
    for project, slug, meta in notes:
        realm.write_issue(project, slug, **meta)


def project_findings(realm):
    """(level, message) of each finding on api's PROJECT.md."""
    project_file = realm.root / "projects" / "api" / "PROJECT.md"
    return [(f.level, f.message) for f in check_tree(realm.tree, today=TODAY) if f.path == project_file]


# Notes


@pytest.mark.parametrize(
    "notes",
    [
        [("api", "ok", {})],
        [
            ("api", "other", {}),
            ("api", "x", {"body": "See [other](other.md#symptom) and [web](../../web/PROJECT.md).\n"}),
        ],
        [("api", "x", {"body": "Write `[x](gone.md)`.\n\n```md\n[y](gone-too.md)\n```\n"})],
        [("api", "x", {"body": "See [a](https://example.com/gone.md) and [b](../../../../elsewhere/gone.md).\n"})],
        [("api", "task", {"subtype": ""}), ("api", "feature", {"type": "feature", "subtype": None})],
        [("api", "x", {"plan": "backlog", **UNSCORED})],
        [("api", "x", {"projects": ["api"]})],
        [("shared", "none", {"projects": []}), ("shared", "two", {"projects": ["api", "web"]})],
        [("api", "login", {"type": "epic"}), ("api", "x", {"parent": "api:1"})],
        [("api", "x", {"status": "done", "body": "## Outcome\n\nShipped.\n"})],
        [("api", "x", {"status": "wontfix", "since": "2025-12-17"})],
        [
            ("api", "gate", {}),
            ("api", "epic", {"type": "epic"}),
            ("web", "x", {"parent": "api:2", "blocked_by": ["api:1"]}),
        ],
        [("api", "x", {"upstream": TRACKER_LINKS, "blocked_by": TRACKER_LINKS})],
    ],
    ids=[
        "valid issue",
        "link to a note with an anchor",
        "links in code",
        "URL and link outside the realm",
        "feature and task without subtype",
        "unscored draft in the backlog",
        "project issue listing its own project",
        "shared issue with none or two projects",
        "parent epic",
        "done with outcome",
        "closed exactly 365 days ago",
        "parent and blocker refs to another project",
        "well-formed tracker links",
    ],
)
def test_check_note_reports_nothing(two, notes):
    write_notes(two, notes)

    assert two.findings("error") + two.findings("warning") == []


@pytest.mark.parametrize(
    ("notes", "error"),
    [
        ([("api", "x", {"title": "Red \x1b[31mtitle"})], "title must be one line without control characters"),
        ([("api", "x", {"type": "story"})], "type 'story'"),
        ([("api", "x", {"type": "feature", "subtype": "maintenance"})], "subtype 'maintenance'"),
        ([("api", "x", {"type": "bug", "subtype": "new", "evidence": ["static"]})], "subtype 'new'"),
        ([("api", "x", {"since": "soon"})], "since 'soon'"),
        ([("api", "x", {"created": ""})], "created ''"),
        ([("api", "x", {"type": "bug", "subtype": None})], "a bug needs evidence"),
        ([("api", "x", {"evidence": ["static"]})], "evidence is for bugs only"),
        ([("api", "x", {"type": "bug", "subtype": None, "evidence": ["hunch"]})], "evidence ['hunch'] must be"),
        ([("api", "x", {"risk_reduction": 0})], "risk_reduction '0' must be one of"),
        ([("api", "x", {"risk_reduction": 6})], "risk_reduction '6' must be one of"),
        ([("api", "x", {"risk_reduction": "high"})], "risk_reduction 'high' must be one of"),
        ([("api", "x", UNSCORED)], "a draft stays in the backlog"),
        ([("api", "x", {"plan": None})], "plan"),
        ([("api", "x", {"projects": ["web"]})], "lists only its own project"),
        ([("shared", "x", {"projects": ["api"]})], "belongs in projects/api"),
        ([("shared", "x", {"projects": ["api", "ghost"]})], "unknown project 'ghost'"),
        ([("api", "x", {"parent": "epic.md"})], "parent 'epic.md'"),
        ([("api", "x", {"parent": "web:4"})], "web:4"),
        ([("api", "x", {"blocked_by": ["api:9"]})], "api:9"),
        ([("api", "x", {"blocked_by": ["api:1"]})], "itself"),
        *[([("api", "x", {"upstream": [url]})], f"upstream '{url}' {message}") for url, message in BAD_TRACKER_LINKS],
        *[
            ([("api", "x", {"blocked_by": [url]})], f"blocked_by '{url}' {message}")
            for url, message in BAD_TRACKER_LINKS
        ],
    ],
    ids=[
        "control character in the title",
        "unknown type",
        "subtype the type does not take",
        "bug with a subtype",
        "bad since",
        "empty created",
        "bug without evidence",
        "task with evidence",
        "unknown evidence",
        "score input 0",
        "score input 6",
        "score input not a number",
        "unscored in now",
        "open without plan",
        "project issue listing another project",
        "shared issue with one project",
        "shared issue with an unknown project",
        "parent path to no note",
        "parent ref to no note",
        "blocker ref to no note",
        "blocker ref to itself",
        "upstream GitHub link to no issue",
        "upstream Jira link to no issue",
        "upstream Bitbucket link to no pull request",
        "blocker GitHub link to no issue",
        "blocker Jira link to no issue",
        "blocker Bitbucket link to no pull request",
    ],
)
def test_check_note_is_an_error(two, notes, error):
    write_notes(two, notes)

    assert any(error in m for m in two.findings("error")), two.findings("error")


@pytest.mark.parametrize(
    ("notes", "warning"),
    [
        ([("api", "x", {"body": "See [gone](gone.md).\n"})], "links to gone.md, which does not exist"),
        (
            [("api", "x", {"id": 4, "body": "Log: [run](../evidence/4-retry/run.log).\n"})],
            "links to ../evidence/4-retry/run.log, which does not exist",
        ),
        ([("api", "e", {"type": "epic", "body": "[a](a.md)\n"})], "links to a.md, which does not exist"),
        (
            [("api", "epic", {}), ("api", "x", {"parent": "epic.md"})],
            "muspel issue edit projects/api/issues/epic.md --type epic",
        ),
        ([("api", "x", {"status": "done"})], "no ## Outcome"),
        ([("api", "x", {"status": "wontfix", "since": "2025-12-01"})], "expired"),
        (
            [("api", "gate", {"id": 4}), ("api", "x", {"id": 5, "blocked_by": ["gate.md"]})],
            "blocked_by 'gate.md' is a path; write its ref api:4",
        ),
        (
            [("api", "epic", {"id": 4, "type": "epic"}), ("api", "x", {"id": 5, "parent": "epic.md"})],
            "parent 'epic.md' is a path; write its ref api:4",
        ),
    ],
    ids=[
        "link to no note",
        "link to no evidence file",
        "epic link to no note",
        "parent that is not an epic",
        "done without outcome",
        "closed over 365 days ago",
        "blocker given by path",
        "parent given by path",
    ],
)
def test_check_note_is_a_warning(two, notes, warning):
    write_notes(two, notes)

    assert any(warning in m for m in two.findings("warning")), two.findings("warning")


def test_check_note_without_frontmatter_is_a_warning(realm):
    (realm.root / "projects" / "api" / "issues").mkdir(parents=True, exist_ok=True)
    (realm.root / "projects" / "api" / "issues" / "old.md").write_text("# Old\n")

    assert any("no frontmatter" in m for m in realm.findings("warning"))


# Evidence and references


def test_check_link_to_an_existing_reference_reports_nothing(realm):
    datasheet = realm.root / "projects" / "shared" / "references" / "sensor-rev2.pdf"
    datasheet.parent.mkdir(parents=True)
    datasheet.write_bytes(b"%PDF")
    realm.write_issue("api", "x", body="See [datasheet](../../shared/references/sensor-rev2.pdf), p. 4.\n")

    assert realm.findings("error") + realm.findings("warning") == []


@pytest.mark.parametrize("folder", ["4-retry", "sensor-drift"], ids=["named after the note", "without an id"])
def test_check_evidence_folder_reports_nothing(realm, folder):
    realm.write_issue("api", "x", id=4)
    (realm.root / "projects" / "api" / "evidence" / folder).mkdir(parents=True)

    assert realm.findings("error") + realm.findings("warning") == []


def test_check_evidence_folder_named_after_no_note_is_a_warning(realm):
    realm.write_issue("api", "x", id=4)
    (realm.root / "projects" / "api" / "evidence" / "9-gone").mkdir(parents=True)

    warnings = realm.findings("warning")

    assert len(warnings) == 1
    assert "names note 9, which api does not have" in warnings[0]


# Projects and their repos


def test_check_project_folder_without_project_file_is_a_warning(realm):
    folder = realm.root / "projects" / "old"
    (folder / "issues").mkdir(parents=True)
    (folder / "ROADMAP.md").write_text("---\ndescription: Old\n---\n")

    assert any("no PROJECT.md; not a project" in m for m in realm.findings("warning"))


@pytest.mark.parametrize(
    ("repos", "upstream"),
    [
        ("repos: [github.com/acme/api]", "https://github.com/acme/api/issues/3"),
        (REPOS_AND_USES, "https://github.com/acme/lib/pull/7"),
    ],
    ids=["owned repo", "used repo"],
)
def test_check_upstream_link_to_a_repo_the_project_has_or_uses_reports_nothing(realm, repos, upstream):
    realm.edit_text(realm.root / "projects" / "api" / "PROJECT.md", "repos: []", repos)
    realm.write_issue("api", "x", upstream=upstream)

    assert realm.findings("error") + realm.findings("warning") == []


def test_check_upstream_link_to_a_repo_neither_owned_nor_used_is_a_warning(realm):
    realm.edit_text(realm.root / "projects" / "api" / "PROJECT.md", "repos: []", REPOS_AND_USES)
    realm.write_issue("api", "x", upstream="https://github.com/acme/web/issues/3")

    warnings = realm.findings("warning")

    assert "upstream link to github.com/acme/web, not a repo this project has or uses" in " ".join(warnings)


def test_check_repos_items_with_url_report_nothing(realm):
    repos = "repos:\n  - url: github.com/acme/api\n  - url: gitlab.com/acme/tools"
    realm.edit_text(realm.root / "projects" / "api" / "PROJECT.md", "repos: []", repos)

    assert project_findings(realm) == []


@pytest.mark.parametrize(
    ("block", "level", "message"),
    [
        ("repos: github.com/acme/api", "error", "repos 'github.com/acme/api' must be a list"),
        ("repos:\n  - name: api", "error", "repos item {'name': 'api'} has no url"),
        ("repos:\n    tracker: self", "error", "bad frontmatter line: 'tracker: self'"),
        ("repos: [acme/api]", "warning", "repo 'acme/api' does not start with a host name like github.com"),
        (
            "repos:\n  - urll: github.com/acme/api\n    url: github.com/acme/api",
            "warning",
            "repos item: unknown key 'urll'; did you mean url?",
        ),
        ("repos: []\nrepo: github.com/acme/api", "warning", "unknown key 'repo'; did you mean repos?"),
        ("repos: []\nuses: github.com/acme/lib", "error", "uses 'github.com/acme/lib' must be a list"),
        ("repos: []\nuses: [acme/lib]", "error", "uses entry 'acme/lib' must be host/path"),
    ],
    ids=[
        "repos not a list",
        "repos item without url",
        "bad frontmatter line",
        "repo without host",
        "repos item key close to url",
        "project key close to repos",
        "uses not a list",
        "uses entry without host",
    ],
)
def test_check_project_file_finding(realm, block, level, message):
    realm.edit_text(realm.root / "projects" / "api" / "PROJECT.md", "repos: []", block)

    findings = project_findings(realm)

    assert any(f == level and m.startswith(message) for f, m in findings), findings
