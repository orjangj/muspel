"""Every `--json` document names the realm it read, as an absolute path."""

import json
import unittest

from tests.test_cli import CliTestCase


class JsonRealmTest(CliTestCase):
    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.ok("project", "add", "web", "Web shop")
        self.ok("epic", "new", "-p", "api", "Checkout")
        for title in ("First", "Second", "Third", "Fourth", "Fifth"):
            self.ok("issue", "new", "-p", "api", "task", title)
        self.ok("issue", "close", "api:6")
        self.ok("todo", "new", "Renew cert", "-p", "api")
        self.ok("draft", "new", "-p", "api", "An idea")
        self.ok("draft", "new", "-p", "api", "Another idea")

    def ok(self, *args):
        code, out, err = self.run_cli(*args)
        self.assertEqual(code, 0, err)
        return out

    def realm_of(self, *args):
        code, out, err = self.run_cli(*args, "--json")
        self.assertIn(code, (0, 1), err)
        return json.loads(out).get("realm")

    def test_every_kind_of_document_names_the_realm(self):
        commands = [
            ("list",),
            ("issue", "list"),
            ("issue", "search", "First"),
            ("todo", "list"),
            ("epic", "list"),
            ("draft", "list"),
            ("project", "list"),
            ("history",),
            ("forge", "--check"),
            ("issue", "edit", "api:2", "--title", "First, renamed"),
            ("todo", "edit", "api:7", "--title", "Renew certs"),
            ("draft", "edit", "api:8", "--title", "An idea, renamed"),
            ("epic", "edit", "api:1", "--title", "Checkout flow"),
            ("issue", "transfer", "api:3", "web"),
            ("issue", "merge", "api:4", "--into", "api:5"),
            ("draft", "convert", "api:9", "feature"),
            ("epic", "from-issue", "api:5"),
            ("issue", "delete", "api:2"),
        ]
        for command in commands:
            with self.subTest(command=command):
                self.assertEqual(self.realm_of(*command), str(self.root))


if __name__ == "__main__":
    unittest.main()
