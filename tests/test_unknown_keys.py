"""A frontmatter key muspel does not know is a warning, never an error: muspel ignores it and leaves it in the file."""

import pytest

ALIASES = "aliases: [webhooks]"
COLOUR = "colour: red"


@pytest.fixture
def task(realm):
    """realm with task api:1."""
    realm.issue("Retry failed webhooks")
    return realm


def project_file(realm):
    return realm.root / "projects" / "api" / "PROJECT.md"


# check


@pytest.mark.parametrize(
    ("key", "warning"),
    [("aliases", "unknown key 'aliases'"), ("blocked-by", "unknown key 'blocked-by'; did you mean blocked_by?")],
    ids=["unknown key", "key close to a muspel key"],
)
def test_check_unknown_key_in_a_note_is_only_a_warning(realm, key, warning):
    realm.write_issue("api", "x", **{key: ["webhooks"]})

    assert (realm.findings("error"), realm.findings("warning")) == ([], [warning])


@pytest.mark.parametrize(
    ("old", "new", "warning"),
    [
        ("description: Backend API", f"description: Backend API\n{COLOUR}", "unknown key 'colour'"),
        (
            "repos: []",
            "repos:\n  - url: github.com/acme/api\n    tracker: self",
            "repos item: unknown key 'tracker'",
        ),
    ],
    ids=["project key", "key in a repos item"],
)
def test_check_unknown_key_in_a_project_is_only_a_warning(realm, old, new, warning):
    realm.edit_text(project_file(realm), old, new)

    errors, warnings = realm.findings("error"), realm.findings("warning")

    assert errors == []
    assert any(m.startswith(warning) for m in warnings), warnings


# Commands keep the key and leave it out of their output


def test_forge_with_an_unknown_key_writes_the_roadmap(task):
    task.edit_text(task.note("api:1"), "status: open", f"status: open\n{ALIASES}")

    task.ok("forge")

    assert "Retry failed webhooks" in task.roadmap()


def test_issue_edit_keeps_an_unknown_key_in_the_note(task):
    task.edit_text(task.note("api:1"), "status: open", f"status: open\n{ALIASES}")

    task.ok("issue", "edit", "api:1", "--plan", "now")

    assert f"{ALIASES}\n" in task.note("api:1").read_text()


def test_project_edit_keeps_an_unknown_key_and_the_id_counter_in_the_project_file(task):
    task.edit_text(project_file(task), "description: Backend API", f"description: Backend API\n{COLOUR}")

    task.ok("project", "edit", "api", "--description", "Shop API")

    assert f"{COLOUR}\n" in project_file(task).read_text()
    assert "next_id: 2\n" in project_file(task).read_text()


def test_project_edit_keeps_comments_and_repo_items_muspel_does_not_read(task):
    front = (
        "# owned by the api team\ndescription: Backend API\n"
        "repos:\n  - url: github.com/acme/api\n    note: main\n  - name: mirror\n"
    )
    written = project_file(task).read_text().replace("description: Backend API\nrepos: []\n", front)
    project_file(task).write_text(written)

    task.ok("project", "edit", "api", "--description", "Shop API")

    assert project_file(task).read_text() == written.replace("description: Backend API", "description: Shop API")


def test_issue_list_json_leaves_out_an_unknown_key(task):
    task.edit_text(task.note("api:1"), "status: open", f"status: open\n{ALIASES}")

    row = task.json("issue", "list")["issues"][0]

    assert "aliases" not in row
