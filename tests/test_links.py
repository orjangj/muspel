"""Links in note text: muspel supports URLs and paths, absolute or relative, and reads and rewrites only paths to
targets inside the realm. Everything else, and every link in code, stays as written."""

from pathlib import Path

import pytest

from muspel import links

ROOT = Path("/realm")
API = ROOT / "projects" / "api" / "issues"
WEB = ROOT / "projects" / "web" / "issues"
NOTE = API / "1-x.md"


# relative


def test_relative_writes_a_path_from_base():
    assert links.relative(WEB / "2-y.md", API) == "../../web/issues/2-y.md"


# targets


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("[x](1-x.md)", [("1-x.md", NOTE)]),
        ("[x](1-x.md#steps)", [("1-x.md", NOTE)]),
        ("[x](../../web/issues/2-y.md)", [("../../web/issues/2-y.md", WEB / "2-y.md")]),
        ("[x](/realm/projects/api/issues/1-x.md)", [("/realm/projects/api/issues/1-x.md", NOTE)]),
    ],
    ids=["relative", "relative with an anchor", "relative to another folder", "absolute"],
)
def test_targets_reads_a_path_inside_the_realm(text, expected):
    assert links.targets(text, API, ROOT) == expected


@pytest.mark.parametrize(
    "text",
    [
        "[x](https://github.com/acme/api/issues/1)",
        "[x](../../../../outside.md)",
        "`[x](1-x.md)`",
        "```\n[x](1-x.md)\n```",
    ],
    ids=["url", "outside the realm", "inline code", "code block"],
)
def test_targets_leaves_out_a_url_a_target_outside_the_realm_and_code(text):
    assert links.targets(text, API, ROOT) == []


# rewrite


def move(mapping):
    return lambda path, label: (mapping.get(path, path), label)


def test_rewrite_points_a_relative_link_at_the_new_place_and_keeps_its_anchor():
    text = links.rewrite("See [x](1-x.md#steps).", API, ROOT, move({NOTE: WEB / "1-x.md"}))

    assert text == "See [x](../../web/issues/1-x.md#steps)."


def test_rewrite_keeps_an_absolute_link_absolute():
    text = links.rewrite(f"[x]({NOTE})", API, ROOT, move({NOTE: WEB / "1-x.md"}))

    assert text == f"[x]({WEB / '1-x.md'})"


def test_rewrite_changes_a_label_the_swap_changes():
    def relabel(path, label):
        return path, "web:1" if label == "api:1" else label

    assert links.rewrite("[api:1](1-x.md) [other](1-x.md)", API, ROOT, relabel) == "[web:1](1-x.md) [other](1-x.md)"


def test_rewrite_writes_a_text_the_swap_returns_as_the_target():
    text = links.rewrite("[x](1-x.md)", API, ROOT, lambda path, label: ("#merged-from-x", label))

    assert text == "[x](#merged-from-x)"


def test_rewrite_with_base_writes_relative_links_from_base():
    text = links.rewrite("[x](1-x.md) [y](../../web/issues/2-y.md)", API, ROOT, move({}), base=WEB)

    assert text == "[x](../../api/issues/1-x.md) [y](2-y.md)"


@pytest.mark.parametrize(
    "text",
    [
        "[x](https://github.com/acme/api/issues/1)",
        "[x](../../../../outside.md)",
        "`[x](1-x.md)`",
        "```\n[x](1-x.md)\n```",
    ],
    ids=["url", "outside the realm", "inline code", "code block"],
)
def test_rewrite_leaves_a_url_a_target_outside_the_realm_and_code_as_written(text):
    assert links.rewrite(text, API, ROOT, move({NOTE: WEB / "1-x.md"}), base=WEB) == text


# markdown_files


def test_markdown_files_skips_git_and_the_names_given(tmp_path):
    for name in ["a.md", "ROADMAP.md", "projects/api/issues/1-x.md", ".git/x.md", "notes.txt"]:
        (tmp_path / name).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / name).write_text("")

    found = links.markdown_files(tmp_path, skip=("ROADMAP.md",))

    assert [p.relative_to(tmp_path).as_posix() for p in found] == ["a.md", "projects/api/issues/1-x.md"]
