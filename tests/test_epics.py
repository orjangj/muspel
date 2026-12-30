"""Epics: written with `issue new --type epic`, parents of issues, ranked in the roadmaps' Epics tables."""

import json

import pytest

from tests.conftest import section

# Writing an epic


def test_epic_new_writes_an_open_note_with_its_due_date_in_the_issues_folder(realm):
    path = realm.epic("Login rework", "--due", "2027-01-31")

    assert path.parent == realm.root / "projects" / "api" / "issues"
    assert (realm.meta(path)["status"], str(realm.meta(path)["due"])) == ("open", "2027-01-31")


def test_epic_new_writes_goal_then_done_when(realm):
    text = realm.epic("Login rework").read_text()

    assert text.index("## Goal\n") < text.index("## Done when\n")


def test_epic_new_bad_due_fails_and_writes_nothing(realm):
    err = realm.refused("issue", "new", "Login rework", "--type", "epic", "-p", "api", "--due", "soon")

    assert "due" in err
    assert list((realm.root / "projects" / "api" / "issues").glob("*.md")) == []


def test_check_passes_an_epic(realm):
    realm.epic("Login rework")

    assert realm.check()[1]["errors"] == 0


def test_check_warns_on_an_unknown_key_in_an_epic(realm):
    path = realm.epic("Login rework")
    realm.edit_text(path, "status: open", "status: open\ncolour: red")

    code, result = realm.check()

    assert code == 0
    assert "unknown key 'colour'" in json.dumps(result)


def test_check_warns_on_a_done_epic_without_outcome(realm):
    path = realm.epic("Login rework")
    realm.edit_text(path, "status: open", "status: done")

    assert "done but no ## Outcome section" in realm.run("forge", "--check")[1]


def test_epic_edit_due_changes_it(realm):
    path = realm.epic("Login rework")

    realm.ok("issue", "edit", str(path), "--due", "2027-02-01")

    assert str(realm.meta(path)["due"]) == "2027-02-01"


def test_epic_close_with_an_open_child_closes_and_names_the_child(realm):
    epic = realm.epic("Login rework")
    realm.issue("Hash passwords", "--parent", str(epic))

    out = realm.ok("issue", "close", str(epic))

    assert realm.meta(epic)["status"] == "done"
    assert 'api: "Hash passwords" is still open' in out


# Parents


@pytest.mark.parametrize("by", ["path", "rank"])
def test_issue_parent_takes_an_epic_by_path_or_rank_and_stores_its_reference(realm, by):
    epic = realm.epic("Login rework")
    realm.ok("forge")
    issue = realm.issue("Hash passwords")

    realm.ok("issue", "edit", str(issue), "--parent", {"path": str(epic), "rank": "api:epics:1"}[by])

    assert realm.meta(issue)["parent"] == "api:1"


def test_issue_parent_that_is_an_issue_is_a_warning_naming_type_epic(realm):
    parent = realm.issue("Old epic")
    realm.issue("Child", "--parent", str(parent))

    code, result = realm.check()

    assert code == 0
    assert any("--type epic" in f["message"] for f in result["findings"] if f["level"] == "warning")


def test_transfer_keeps_the_epic_parent(realm):
    realm.ok("project", "add", "web", "Frontend")
    epic = realm.epic("Login rework")
    issue = realm.issue("Hash passwords", "--parent", str(epic))

    moved = realm.ok("issue", "transfer", str(issue), "web")

    assert realm.meta(moved)["parent"] == "api:1"


# Roadmaps and history


def test_roadmap_without_epics_has_no_epics_section(realm):
    realm.issue("Plain")
    realm.ok("issue", "close", str(realm.epic("Closed")))

    realm.ok("forge")

    assert "## Epics" not in realm.roadmap()


def test_roadmap_epics_section_follows_backlog_with_due_and_done_count(realm):
    epic = realm.epic("Login rework", "--due", "2027-01-31")
    done = realm.issue("Hash passwords", "--parent", str(epic))
    realm.issue("Rate limit", "--parent", str(epic))
    realm.issue("Review", "--parent", str(epic))
    realm.ok("issue", "close", str(done))

    realm.ok("forge")

    text = realm.roadmap()
    epics = section(text, "Epics")
    assert text.index("## Backlog") < text.index("## Epics")
    assert "| # | ID | Epic | P | Due | Done |" in epics
    assert f"| 1 | api:1 | [Login rework](issues/{epic.name}) | 8 | 2027-01-31 | 1/3 |" in epics  # 2 + 3 + 3
    assert f"[Login rework](issues/{epic.name})" in section(text, "Backlog")


def test_roadmap_epics_dated_first_then_by_title(realm):
    for title, due in (("Zeta", None), ("Beta", "2027-03-01"), ("Alpha", None), ("Gamma", "2027-02-01")):
        realm.epic(title, *(("--due", due) if due else ()))

    realm.ok("forge")

    rows = [line for line in section(realm.roadmap(), "Epics").splitlines() if line.startswith("| ") and "[" in line]
    assert [row.split("[")[1].split("]")[0] for row in rows] == ["Gamma", "Beta", "Alpha", "Zeta"]


def test_global_roadmap_lists_epics_with_their_project(realm):
    realm.epic("Login rework")

    realm.ok("forge")

    assert "| # | ID | Epic | Project | P | Due | Done |" in section(realm.roadmap(None), "Epics")


def test_forge_adding_an_epic_reports_no_rank_move(realm):
    realm.issue("Plain")
    realm.ok("forge")
    realm.epic("Login rework")

    assert "->" not in realm.ok("forge")


def test_history_groups_a_closed_issue_under_its_epic(realm):
    epic = realm.epic("Login rework")
    realm.ok("issue", "close", str(realm.issue("Hash passwords", "--parent", str(epic))))

    assert realm.json("history")["issues"][0]["epic"] == "Login rework"


# issue edit --type epic


@pytest.fixture
def sensor(realm):
    """api:1 Sensor bugs, an issue: parent of api:2 CO2 drift and api:3 Triage, linked from api:4."""
    old = realm.issue("Sensor bugs")
    child = realm.issue("CO2 drift")
    realm.ok("issue", "edit", str(child), "--parent", str(old))
    helper = realm.issue("Triage", "--parent", str(old))
    linker = realm.issue("Links to it")
    linker.write_text(linker.read_text() + f"\nSee [the bugs]({old.name}).\n")
    return old, child, helper, linker


def test_edit_type_epic_turns_the_issue_into_an_epic_in_place(realm, sensor):
    old, child, helper, linker = sensor
    parents = (realm.meta(child)["parent"], realm.meta(helper)["parent"])

    out = realm.ok("issue", "edit", str(old), "--type", "epic")

    assert out == str(old)
    assert "# Sensor bugs" in old.read_text()
    assert (realm.meta(old)["type"], realm.meta(old)["status"]) == ("epic", "open")
    assert (realm.meta(child)["parent"], realm.meta(helper)["parent"]) == parents
    assert f"]({old.name})" in linker.read_text()
    code, result = realm.check()
    assert code == 0
    assert "from-issue" not in json.dumps(result)


def test_edit_type_epic_of_a_closed_issue_gives_a_closed_epic(realm, sensor):
    old = sensor[0]
    realm.ok("issue", "close", str(old))

    realm.ok("issue", "edit", str(old), "--type", "epic")

    assert realm.meta(old)["status"] == "done"


def test_edit_type_epic_of_an_issue_with_a_parent_fails(realm, sensor):
    old = sensor[0]
    realm.ok("issue", "edit", str(old), "--parent", str(realm.epic("Top")))

    assert "parent" in realm.refused("issue", "edit", str(old), "--type", "epic")
    assert realm.meta(old)["type"] == "task"


# Transferring an epic


@pytest.fixture
def epic_with_child(realm):
    realm.ok("project", "add", "web", "Frontend")
    epic = realm.epic("Login rework")
    return epic, realm.issue("Hash passwords", "--parent", str(epic))


def test_transfer_epic_moves_it_with_its_text_and_repoints_its_children(realm, epic_with_child):
    epic, child = epic_with_child

    result = realm.json("issue", "transfer", str(epic), "web")

    new = realm.root / "projects" / "web" / "issues" / "1-login-rework.md"
    assert (result["path"], result["removed"]) == (str(new), [str(epic)])
    assert realm.meta(new)["type"] == "epic"
    assert "# Login rework" in new.read_text()
    assert realm.meta(child)["parent"] == "web:1"


def test_transfer_epic_into_shared_sets_its_projects(realm, epic_with_child):
    result = realm.json("issue", "transfer", str(epic_with_child[0]), "shared", "--projects", "api,web")

    assert realm.meta(result["path"])["projects"] == ["api", "web"]


# Listing epics and their children


@pytest.fixture
def login(realm):
    """api:1 Login rework, an epic: open child api:2 Hash passwords, closed child api:4 Old step; api:3 Unrelated."""
    epic = realm.epic("Login rework")
    realm.issue("Hash passwords", "--parent", str(epic))
    realm.issue("Unrelated")
    realm.ok("issue", "close", str(realm.issue("Old step", "--parent", str(epic))))
    realm.ok("forge")
    return epic


def titles(rows):
    return [row["title"] for row in rows]


def epic_row(realm, *args):
    return realm.json("issue", "list", "--type", "epic", *args)["issues"][0]


def test_issue_show_epic_by_rank(realm, login):
    assert "# Login rework" in realm.ok("issue", "show", "api:epics:1")


def test_epic_list_json_counts_children_and_has_no_children_key(realm, login):
    row = epic_row(realm)

    assert (row["title"], row["done"], row["total"]) == ("Login rework", 1, 2)
    assert "children" not in row


def test_epic_list_hides_closed_epics_unless_all(realm, login):
    realm.ok("issue", "close", str(realm.epic("Closed one")))

    shown = titles(realm.json("issue", "list", "--type", "epic")["issues"])
    every = titles(realm.json("issue", "list", "--type", "epic", "--all")["issues"])

    assert (shown, sorted(every)) == (["Login rework"], ["Closed one", "Login rework"])


@pytest.mark.parametrize(
    ("args", "expected"),
    [((), ["Hash passwords"]), (("--all",), ["Hash passwords", "Old step"])],
    ids=["open children", "all children"],
)
def test_issue_list_parent_lists_the_children_of_the_epic(realm, login, args, expected):
    assert sorted(titles(realm.json("issue", "list", "--parent", "api:epics:1", *args)["issues"])) == expected


def test_issue_list_parent_that_is_not_an_epic_is_an_error(realm, login):
    code, _, err = realm.run("issue", "list", "--parent", "api:backlog:1")

    assert code != 0
    assert "not an epic note" in err


@pytest.mark.parametrize(
    ("args", "expected"),
    [((), [("issue", "Hash passwords")]), (("--all",), [("issue", "Hash passwords"), ("issue", "Old step")])],
    ids=["open children", "all children"],
)
def test_epic_list_children_json_lists_the_children(realm, login, args, expected):
    assert [(c["kind"], c["title"]) for c in epic_row(realm, "--children", *args)["children"]] == expected


def test_epic_list_children_by_section_then_priority(realm, login):
    realm.ok("issue", "edit", str(realm.issue("Later step", "--parent", str(login))), "--plan", "now")

    assert titles(epic_row(realm, "--children")["children"])[:2] == ["Later step", "Hash passwords"]


def test_epic_list_children_text_indents_children_under_the_epic(realm, login):
    lines = realm.ok("issue", "list", "--type", "epic", "--children").splitlines()

    assert [line.split()[0] for line in lines[1:]] == ["api:1", "api:2"]
    assert "  Login rework" in lines[1]
    assert "    Hash passwords" in lines[2]


# Blocked issues: an open issue with an open blocker shows `blocked` in the tables; JSON keeps `open`.


@pytest.fixture
def gate(realm):
    """api:1 Gate, and api:2 Waiting, blocked by it."""
    gate = realm.issue("Gate")
    realm.issue("Waiting", "--blocked-by", str(gate))
    return gate


def statuses(realm, *args):
    """{TITLE cell: STATUS cell} of a table; a cell runs from its column's header to the next one."""
    header, *lines = realm.ok(*args).splitlines()
    starts = [i for i, c in enumerate(header) if c != " " and (i == 0 or header[i - 1] == " ")]

    def cell(line, name):
        start = header.index(name)
        end = next((s for s in starts if s > start), None)
        return line[start:end].strip()

    return {cell(line, "TITLE"): cell(line, "STATUS") for line in lines}


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), {"Gate": "open", "Waiting": "blocked"}),
        (("--status", "blocked"), {"Waiting": "blocked"}),
        (("--status", "open"), {"Gate": "open", "Waiting": "blocked"}),
    ],
    ids=["all open", "only blocked", "open includes blocked"],
)
def test_issue_list_shows_blocked_status(realm, gate, args, expected):
    assert statuses(realm, "issue", "list", *args) == expected


def test_issue_list_json_keeps_open_status_and_a_blocked_flag(realm, gate):
    rows = {r["title"]: (r["status"], r["blocked"]) for r in realm.json("issue", "list")["issues"]}

    assert rows["Waiting"] == ("open", True)


def test_issue_is_open_again_once_its_blocker_closes(realm, gate):
    realm.ok("issue", "close", str(gate))

    assert statuses(realm, "issue", "list") == {"Waiting": "open"}


def test_epic_list_children_shows_a_blocked_child(realm, gate):
    epic = realm.epic("Rework")
    realm.issue("Child", "--parent", str(epic), "--blocked-by", str(gate))

    row = epic_row(realm, "--children")

    assert [(c["status"], c["blocked"]) for c in row["children"]] == [("open", True)]
    assert "blocked" in realm.ok("issue", "list", "--type", "epic", "--children").splitlines()[2].split()
