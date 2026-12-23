"""One command reads and parses each note once, and still sees a note that changed during the run."""

import unittest
from unittest import mock

import muspel.tree
from muspel.tree import Tree
from tests.test_cli import CliTestCase


class ParseOnceTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.ok("issue", "new", "Checkout", "--type", "epic", "-p", "api")
        self.ok("issue", "new", "-p", "api", "First", "--type", "task")
        self.ok("issue", "new", "-p", "api", "Second", "--type", "task", "--blocked-by", "api:2")
        self.ok("issue", "new", "-p", "api", "Renew cert", "--type", "task", "--due", "2027-01-15")
        self.ok("issue", "new", "-p", "api", "An idea")

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def note(self, stem):
        return next(self.root.glob(f"projects/api/*/{stem}.md"))

    def test_list_parses_no_file_twice(self):
        texts = []
        parse_note = muspel.tree.parse_note

        def spy(text):
            texts.append(text)
            return parse_note(text)

        with mock.patch.object(muspel.tree, "parse_note", spy):
            self.ok("list", "--json")

        self.assertEqual(len(texts), len(set(texts)))
        self.assertGreaterEqual(len(texts), len(list(self.root.glob("projects/*/*/*.md"))))

    def test_list_loads_each_kind_of_note_once(self):
        calls = {}
        for kind in ("issues", "epics", "drafts"):
            calls[kind] = mock.patch.object(Tree, kind, autospec=True, side_effect=getattr(Tree, kind))
        mocks = {kind: patch.start() for kind, patch in calls.items()}
        self.addCleanup(mock.patch.stopall)

        self.ok("list", "--json")

        self.assertEqual({kind: m.call_count for kind, m in mocks.items()}, {k: 1 for k in mocks})

    def test_a_note_written_during_the_run_is_parsed_again(self):
        tree = Tree(self.root)
        tree.issues()
        path = self.note("2-first")
        path.write_text(path.read_text().replace("# First", "# First, renamed"))

        titles = sorted(i.title for i in tree.issues())

        self.assertEqual(titles, ["An idea", "First, renamed", "Renew cert", "Second"])  # a draft is an issue

    def test_changing_a_returned_note_does_not_change_the_next_read(self):
        tree = Tree(self.root)
        first = next(i for i in tree.issues() if i.title == "Second")
        blocked_by = list(first.meta["blocked_by"])
        first.meta["blocked_by"].append("api:9")
        first.meta["plan"] = "now"

        again = next(i for i in tree.issues() if i.title == "Second")

        self.assertEqual((again.meta["blocked_by"], again.meta["plan"]), (blocked_by, "backlog"))


if __name__ == "__main__":
    unittest.main()
