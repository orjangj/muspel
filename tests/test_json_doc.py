"""Every example in docs/json.md, run against the realm of tests/json_fixture.py.

After a deliberate change to the output, rewrite the examples and read the diff:

    PYTHONPATH=src python3 -m tests.test_json_doc --write
"""

import re
import shlex
import sys
import tempfile
import unittest
from pathlib import Path

from tests.json_fixture import build, run

DOC = Path(__file__).resolve().parent.parent / "docs" / "json.md"
EXAMPLE = re.compile(r"^```console\n\$ muspel ([^\n]+)\n(.*?)^```$", re.M | re.S)


def examples(text):
    """(args, documented output) of each console block."""
    return [(m.group(1), m.group(2)) for m in EXAMPLE.finditer(text)]


def output(args):
    """The output of `muspel args` in a fresh fixture realm, with the realm shown as ~/notes."""
    with tempfile.TemporaryDirectory() as tmp:
        tmp = Path(tmp).resolve()
        env = {"XDG_CONFIG_HOME": str(tmp / "config")}
        build(env, tmp / "notes")
        code, out, err = run(env, tmp / "notes", *shlex.split(args))
        assert code == 0, err
        return out.replace(str(tmp / "notes"), "~/notes")


class JsonDocTest(unittest.TestCase):
    def test_doc_example_matches_command_output(self):
        found = examples(DOC.read_text())
        self.assertTrue(found)
        for args, documented in found:
            with self.subTest(args):
                self.assertEqual(output(args), documented, "docs/json.md is out of date; see this module's docstring")

    def test_doc_has_an_example_for_every_json_command(self):
        commands = {args.split(" -")[0] for args, _ in examples(DOC.read_text())}
        names = ["issue list", "issue search", "issue transfer", "todo list", "epic list", "epic from-issue", "list"]
        names += ["draft list", "draft convert"]
        names += ["project list", "realm list", "history", "forge", "burn"]
        for name in names:
            with self.subTest(name):
                self.assertTrue(any(c.startswith(name) for c in commands))


def write():
    """Rewrite each example in docs/json.md with the output of its command."""
    text = EXAMPLE.sub(lambda m: f"```console\n$ muspel {m.group(1)}\n{output(m.group(1))}```", DOC.read_text())
    DOC.write_text(text)


if __name__ == "__main__":
    if "--write" in sys.argv:
        write()
    else:
        unittest.main()
