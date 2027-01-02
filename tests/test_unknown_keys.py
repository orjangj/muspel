"""A frontmatter key muspel does not know is a warning, and an error only with --strict. In a note, the next muspel
write drops it and warns that it did; PROJECT.md keeps it."""

import json

import pytest

from muspel.model import KEYS, format_meta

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
    [
        ("aliases", "unknown key 'aliases', which the next muspel write drops"),
        ("blocked-by", "unknown key 'blocked-by', which the next muspel write drops; did you mean blocked_by?"),
    ],
    ids=["unknown key", "key close to a muspel key"],
)
def test_check_unknown_key_in_a_note_is_a_warning_that_the_next_write_drops_it(realm, key, warning):
    realm.write_issue("api", "x", **{key: ["webhooks"]})

    assert (realm.findings("error"), realm.findings("warning")) == ([], [warning])


def test_check_unknown_score_input_is_a_warning_that_the_next_write_drops_it(realm):
    realm.write_issue("api", "x", time_criticality=8)

    assert realm.findings("warning") == [
        "score has an unknown input 'time_criticality'; wsjf takes business_value, risk_reduction and job_size; "
        "the next muspel write drops it"
    ]


def test_forge_strict_with_an_unknown_key_in_a_note_fails(task):
    task.edit_text(task.note("api:1"), "status: open", f"status: open\n{ALIASES}")

    assert task.run("forge", "--strict")[0] == 1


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


# Writing a note

NOTE_META = {"status": "open", "aliases": ["x"], "id": 3, "score": {"job_size": 2, "time_criticality": 8}}


def test_format_meta_writes_every_key_of_the_format_in_order():
    meta, _ = format_meta(NOTE_META)

    assert list(meta) == KEYS


def test_format_meta_drops_unknown_keys_and_score_inputs_and_names_them():
    meta, dropped = format_meta(NOTE_META)

    assert (meta["score"], dropped) == ({"job_size": 2}, ["aliases", "score.time_criticality"])


def test_format_meta_drops_the_score_inputs_an_epic_does_not_take():
    meta, dropped = format_meta({"type": "epic", "score": {"business_value": 3, "job_size": 2}})

    assert (meta["score"], dropped) == ({"business_value": 3}, ["score.job_size"])


def test_issue_edit_drops_an_unknown_key_from_the_note_and_warns(task):
    task.edit_text(task.note("api:1"), "status: open", f"status: open\n{ALIASES}")

    code, _, err = task.run("issue", "edit", "api:1", "--plan", "now")

    assert (code, "aliases" in task.note("api:1").read_text()) == (0, False)
    assert "warning: dropped key 'aliases' from api:1; it is not part of the format" in err


def test_issue_edit_drops_an_unknown_score_input(task):
    task.edit_text(task.note("api:1"), "score:\n", "score:\n  time_criticality: 8\n")

    task.run("issue", "edit", "api:1", "--plan", "now")

    assert "time_criticality" not in task.note("api:1").read_text()


def test_issue_edit_json_lists_the_dropped_keys(task):
    task.edit_text(task.note("api:1"), "status: open", f"status: open\n{ALIASES}")

    _, out, _ = task.run("issue", "edit", "api:1", "--plan", "now", "--json")

    assert json.loads(out)["dropped"] == [{"ref": "api:1", "key": "aliases"}]


# Other commands leave the key out of their output


def test_forge_with_an_unknown_key_writes_the_roadmap(task):
    task.edit_text(task.note("api:1"), "status: open", f"status: open\n{ALIASES}")

    task.ok("forge")

    assert "Retry failed webhooks" in task.roadmap()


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
