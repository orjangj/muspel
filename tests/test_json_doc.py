"""Every example in docs/json.md, run against the realm of tests/json_fixture.py.

After a deliberate change to the output, rewrite the examples and read the diff:

    PYTHONPATH=src python3 -m tests.test_json_doc --write
"""

import re
import shlex
import shutil
import sys
import tempfile
from pathlib import Path

import pytest

from tests.json_fixture import build, run

DOC = Path(__file__).resolve().parent.parent / "docs" / "json.md"
EXAMPLE = re.compile(r"^```console\n\$ muspel ([^\n]+)\n(.*?)^```$", re.M | re.S)
JSON_COMMANDS = [
    "issue list",
    "issue search",
    "issue transfer",
    "issue edit",
    "list",
    "project list",
    "history",
    "forge",
    "graph consumers",
]


def examples(text):
    """(args, documented output) of each console block."""
    return [(m.group(1), m.group(2)) for m in EXAMPLE.finditer(text)]


def output(args, fixture):
    """The output of `muspel args` in a copy of the fixture folder, with the realm shown as ~/notes."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        shutil.copytree(fixture, tmp, dirs_exist_ok=True)
        env = {"XDG_CONFIG_HOME": str(tmp / "config")}
        code, out, err = run(env, tmp / "notes", *shlex.split(args))
        assert code == 0, err
        return out.replace(str(tmp / "notes"), "~/notes")


def built(folder):
    """folder, holding the fixture realm in notes/ and its user config in config/."""
    build({"XDG_CONFIG_HOME": str(folder / "config")}, folder / "notes")
    return folder


@pytest.fixture(scope="module")
def fixture(tmp_path_factory):
    return built(tmp_path_factory.mktemp("fixture"))


@pytest.mark.parametrize(
    ("args", "documented"), examples(DOC.read_text()), ids=[a for a, _ in examples(DOC.read_text())]
)
def test_doc_example_matches_command_output(args, documented, fixture):
    assert output(args, fixture) == documented, "docs/json.md is out of date; see this module's docstring"


@pytest.mark.parametrize("name", JSON_COMMANDS)
def test_doc_has_an_example_for_every_json_command(name):
    commands = {args.split(" -")[0] for args, _ in examples(DOC.read_text())}
    assert any(c.startswith(name) for c in commands)


def write():
    """Rewrite each example in docs/json.md with the output of its command."""
    with tempfile.TemporaryDirectory() as tmp:
        fixture = built(Path(tmp).resolve())
        text = EXAMPLE.sub(
            lambda m: f"```console\n$ muspel {m.group(1)}\n{output(m.group(1), fixture)}```", DOC.read_text()
        )
    DOC.write_text(text)


if __name__ == "__main__":
    if "--write" in sys.argv:
        write()
    else:
        sys.exit(pytest.main([__file__]))
