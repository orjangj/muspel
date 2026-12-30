"""Which rows `list`, `issue list` and the epic list show, and in which order: --project, --all, --status, --type and
--sort. The text tables print the JSON rows in the same order, so these tests read the JSON."""

import pytest


def titles(realm, *args):
    return [row["title"] for row in realm.json(*args)["issues"]]


@pytest.fixture
def mixed(realm):
    """api: epic Login rework; Gate, Urgent in now, Waiting blocked by Gate, Finished done. web: Other project."""
    realm.ok("project", "add", "web", "Web")
    realm.epic("Login rework")
    gate = realm.issue("Gate")
    realm.ok("issue", "edit", str(realm.issue("Urgent")), "--plan", "now")
    realm.issue("Waiting", "--blocked-by", str(gate))
    realm.ok("issue", "close", str(realm.issue("Finished")))
    realm.issue("Other project", project="web")
    return realm


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("-p", "api"), ["Login rework", "Urgent", "Gate", "Waiting"]),
        (("-p", "api", "--status", "blocked"), ["Waiting"]),
        ((), ["Login rework", "Urgent", "Gate", "Waiting", "Other project"]),
    ],
    ids=["epics then issues by section", "only blocked", "every project"],
)
def test_list_filters_rows(mixed, args, expected):
    assert titles(mixed, "list", *args) == expected


def test_list_all_adds_closed_notes_after_the_open_ones(mixed):
    assert titles(mixed, "list", "-p", "api", "--all") == ["Login rework", "Urgent", "Gate", "Waiting", "Finished"]


def test_list_json_is_versioned(mixed):
    assert mixed.json("list")["version"] == 9


# --type


@pytest.fixture
def typed(realm):
    """Open bug Crash, closed bug Old crash, enhancement Faster search, investigation Why slow, task Rotate keys and
    epic Login rework."""
    realm.issue("Crash", "--evidence", "static", type="bug", scored=False)
    realm.ok("issue", "close", str(realm.issue("Old crash", "--evidence", "static", type="bug", scored=False)))
    realm.issue("Faster search", type="enhancement", scored=False)
    realm.issue("Why slow", type="investigation", scored=False)
    realm.issue("Rotate keys")
    realm.epic("Login rework")
    return realm


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("--type", "bug"), ["Crash"]),
        (("--type", "bug", "--all"), ["Crash", "Old crash"]),
        (("--type", "investigation"), ["Why slow"]),
        (("--type", "bug", "--type", "feature"), ["Crash", "Faster search"]),
    ],
    ids=["type", "type with closed", "subtype", "type repeated"],
)
def test_issue_list_type_keeps_the_rows_of_that_type_or_subtype(typed, args, expected):
    assert sorted(titles(typed, "issue", "list", *args)) == expected


def test_issue_list_unknown_type_is_a_usage_error(typed):
    assert "story" in typed.refused("issue", "list", "--type", "story")


def test_list_type_keeps_only_notes_of_that_type(typed):
    assert titles(typed, "list", "--type", "bug") == ["Crash"]


# --sort


@pytest.fixture
def sortable(realm):
    """Epics Epic B (unscored, due 2027-03-01) and Alpha epic; tasks Low (api, priority 3), Task A (api, due
    2027-01-15, priority 0.5) and High (web, priority 17)."""
    realm.ok("project", "add", "web", "Web")
    realm.epic("Epic B", "--due", "2027-03-01", scored=False)
    realm.epic("Alpha epic")
    realm.issue("Low", "--score", "business_value=1", "--score", "risk_reduction=1", "--score", "job_size=1")
    realm.issue(
        "Task A",
        "--due",
        "2027-01-15",
        "--score",
        "business_value=1",
        "--score",
        "risk_reduction=1",
        "--score",
        "job_size=13",
    )
    realm.issue(
        "High", "--score", "business_value=8", "--score", "risk_reduction=8", "--score", "job_size=1", project="web"
    )
    return realm


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        ((), ["Alpha epic", "Epic B", "Low", "Task A", "High"]),
        (("--sort", "rank"), ["Alpha epic", "Epic B", "Low", "Task A", "High"]),
        (("--sort", "priority"), ["High", "Alpha epic", "Low", "Task A", "Epic B"]),
        (("--sort", "due"), ["Task A", "Epic B", "Alpha epic", "Low", "High"]),
        (("--sort", "title"), ["Alpha epic", "Epic B", "High", "Low", "Task A"]),
    ],
    ids=["default", "rank", "priority", "due", "title"],
)
def test_list_sort_orders_epics_and_issues_together(sortable, args, expected):
    assert titles(sortable, "list", *args) == expected


@pytest.mark.parametrize(
    ("args", "expected"),
    [
        (("issue", "list", "--sort", "title"), ["High", "Low", "Task A"]),
        (("issue", "list", "--sort", "priority"), ["High", "Low", "Task A"]),
        (("issue", "list", "--sort", "due"), ["Task A", "Low", "High"]),
        (("issue", "list", "--type", "epic", "--sort", "title"), ["Alpha epic", "Epic B"]),
        (("issue", "list", "--type", "epic", "--sort", "due"), ["Epic B", "Alpha epic"]),
    ],
    ids=["issue title", "issue priority", "issue due", "epic title", "epic due"],
)
def test_issue_and_epic_list_sort_across_projects(sortable, args, expected):
    assert titles(sortable, *args) == expected


def test_list_sort_unknown_key_is_a_usage_error(sortable):
    assert "invalid choice" in sortable.refused("list", "--sort", "colour")
