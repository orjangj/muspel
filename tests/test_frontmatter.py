"""The frontmatter block as text: split from the body, parsed, dumped, and its keys changed in place."""

import pytest

from muspel import frontmatter

TRACKER = "https://acme.atlassian.net/browse/API"
REPOS = [{"url": "github.com/acme/api", "tracker": "self"}, {"url": "gitlab.com/acme/web"}]
BODY = "\n# Title\n\nBody text.\n"


def note(front):
    return f"---\n{front}---\n{BODY}"


# split


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("# Title\n", (None, "# Title\n")),
        ("---\ntype: bug\n---\n# T\n", ("type: bug\n", "# T\n")),
        ("---\ntype: bug\n# T\n", ("type: bug\n# T\n", "")),
    ],
    ids=["none", "closed", "unclosed"],
)
def test_split_returns_the_block_and_the_rest(text, expected):
    assert frontmatter.split(text) == expected


@pytest.mark.parametrize(
    ("text", "expected"),
    [("# Title\n", ""), ("---\ntype: bug\n---\n# T\n", "---\ntype: bug\n---\n")],
    ids=["none", "closed"],
)
def test_head_returns_the_block_with_its_lines(text, expected):
    assert frontmatter.head(text) == expected


# parse


def test_parse_without_frontmatter_returns_none_and_the_whole_text():
    assert frontmatter.parse("# Just a note\n") == (None, "# Just a note\n")


def test_parse_one_key_returns_it_and_the_rest():
    assert frontmatter.parse(note("type: bug\n")) == ({"type": "bug"}, BODY)


@pytest.mark.parametrize(
    ("front", "key", "expected"),
    [
        ("id: 7\n", "id", 7),
        ("title: 'a: b'\n", "title", "a: b"),
        ("projects: [api, web]   # a comment\n", "projects", ["api", "web"]),
        ("plan: now\nscore:\n  business_value: 3\n  job_size: 2\n", "score", {"business_value": 3, "job_size": 2}),
        ("projects: []\n", "projects", []),
        ("projects:\n  - api\n  - web\n", "projects", ["api", "web"]),
        ("repos:\n  - url: github.com/acme/api\n    tracker: self\n  - url: gitlab.com/acme/web\n", "repos", REPOS),
        (
            f"repos:\n  - url: github.com/acme/api\n    tracker: {TRACKER}\n",
            "repos",
            [{"url": "github.com/acme/api", "tracker": TRACKER}],
        ),
    ],
    ids=[
        "number",
        "quoted string",
        "flow list with a comment",
        "mapping",
        "empty list",
        "block list of scalars",
        "block list of mappings",
        "value with a url keeps its colon",
    ],
)
def test_parse_value_reads_as_its_type(front, key, expected):
    meta, _ = frontmatter.parse(note(front))

    assert meta[key] == expected


def test_parse_skips_comment_and_blank_lines():
    meta, _ = frontmatter.parse(note("# why\ntype: bug\n\nplan: now\n"))

    assert meta == {"type": "bug", "plan": "now"}


@pytest.mark.parametrize(
    "text",
    [
        "---\ntype: bug\n# Title\n",
        "---\ntype: bug\n  - stray\n---\n# T\n",
        "---\nrepos:\n    tracker: self\n---\n# T\n",
        "---\nno colon here\n---\n# T\n",
    ],
    ids=["unclosed", "indented line under a key with a value", "mapping line before the first item", "no colon"],
)
def test_parse_malformed_frontmatter_reports_an_error(text):
    meta, _ = frontmatter.parse(text)

    assert "__error__" in meta


# dump


@pytest.mark.parametrize(
    ("meta", "expected"),
    [
        ({"type": "task", "upstream": ""}, "---\ntype: task\nupstream:\n---\n"),
        ({"projects": ["a", "b"]}, "---\nprojects: [a, b]\n---\n"),
        (
            {"plan": "now", "score": {"business_value": 3, "job_size": 2}},
            "---\nplan: now\nscore:\n  business_value: 3\n  job_size: 2\n---\n",
        ),
        (
            {"repos": [{"url": "github.com/acme/api", "tracker": "self"}]},
            "---\nrepos:\n  - url: github.com/acme/api\n    tracker: self\n---\n",
        ),
        (
            {"repos": [{"url": "github.com/acme/api", "tracker": "self"}, "github.com/acme/web"]},
            "---\nrepos:\n  - url: github.com/acme/api\n    tracker: self\n  - github.com/acme/web\n---\n",
        ),
    ],
    ids=["scalars", "list", "mapping", "list of mappings", "list of mappings and scalars"],
)
def test_dump_writes_each_key(meta, expected):
    assert frontmatter.dump(meta) == expected


@pytest.mark.parametrize(
    "meta",
    [
        {"type": "task", "projects": ["a", "b"], "job_size": 3, "upstream": ""},
        {"plan": "now", "score": {"business_value": 3, "job_size": 2}},
        {"repos": REPOS},
        {"repos": [*REPOS, "github.com/acme/shop"]},
    ],
    ids=["scalars and a list", "mapping", "list of mappings", "list of mappings and scalars"],
)
def test_dump_round_trips_through_parse(meta):
    parsed, _ = frontmatter.parse(frontmatter.dump(meta) + BODY)

    assert parsed == meta


# set_keys


FRONT = "# kept comment\ntype: bug\nprojects:\n  - api\n  - web\nplan: now\nextra: kept\n"


def test_set_keys_replaces_one_key_and_keeps_every_other_line():
    text = frontmatter.set_keys(note(FRONT), {"plan": "next"})

    assert text == note(FRONT.replace("plan: now", "plan: next"))


def test_set_keys_replaces_a_key_with_its_block():
    text = frontmatter.set_keys(note(FRONT), {"projects": []})

    assert text == note("# kept comment\ntype: bug\nprojects: []\nplan: now\nextra: kept\n")


def test_set_keys_appends_a_missing_key():
    text = frontmatter.set_keys(note("type: bug\n"), {"plan": "now"})

    assert text == note("type: bug\nplan: now\n")


def test_set_keys_removes_a_key_with_its_block():
    text = frontmatter.set_keys(note(FRONT), {}, remove=["projects"])

    assert text == note("# kept comment\ntype: bug\nplan: now\nextra: kept\n")


def test_set_keys_adds_a_first_key_at_the_top():
    text = frontmatter.set_keys(note("type: bug\n"), {"id": 7}, first=["id"])

    assert text == note("id: 7\ntype: bug\n")


def test_set_keys_replaces_a_first_key_in_place():
    text = frontmatter.set_keys(note("type: bug\nid: 3\n"), {"id": 7}, first=["id"])

    assert text == note("type: bug\nid: 7\n")


def test_set_keys_without_frontmatter_raises():
    with pytest.raises(ValueError, match="no frontmatter"):
        frontmatter.set_keys("# Title\n", {"plan": "now"})
