"""`issue show --at` prints a note as a snapshot held it; `issue restore` brings its text back."""

import datetime
import json
import unittest

from tests.test_command_snapshots import CommandSnapshotTestCase
from tests.test_realm_snapshots import git

NO_SNAPSHOTS = "this realm keeps no snapshots; run `muspel realm init` to start them"


class RefusalTestCase(CommandSnapshotTestCase):
    def refused(self, *args):
        code, _, err = self.run_cli(*args)
        self.assertEqual(code, 2)
        return err


class RestoreTestCase(RefusalTestCase):
    def build(self):
        super().build()
        self.ok("project", "add", "web", "Web app")
        self.issue("First")
        self.issue("Second")

    def restore(self):
        self.first = self.root / "projects" / "api" / "issues" / "1-first.md"
        self.second = self.root / "projects" / "api" / "issues" / "2-second.md"

    def head(self):
        return git(self.root, "rev-parse", "HEAD")

    def add_text(self, path, text):
        path.write_text(path.read_text() + text)
        self.ok("forge")
        return self.head()


class TrailerTest(RestoreTestCase):
    def test_issue_merge_names_the_note_it_merged_into(self):
        self.ok("issue", "merge", "api:2", "--into", "api:1")

        self.assertEqual(git(self.root, "log", "-1", "--format=%(trailers:key=Merged-into,valueonly)"), "api:1")

    def test_issue_transfer_names_the_old_and_new_reference(self):
        self.ok("issue", "transfer", "api:2", "web")

        trailer = git(self.root, "log", "-1", "--format=%(trailers:key=Transferred,valueonly)")
        self.assertEqual(trailer, "api:2 -> web:1")


class ShowAtTest(RestoreTestCase):
    def test_show_at_a_snapshot_prints_the_note_as_it_was(self):
        before = self.add_text(self.first, "\nOld text.\n")
        self.first.write_text(self.first.read_text().replace("Old text.", "New text."))
        self.ok("forge")

        out = self.ok("issue", "show", "api:1", "--at", before[:7])

        self.assertIn("Old text.", out)
        self.assertNotIn("New text.", out)
        self.assertTrue(out.startswith(f"{self.first} at {before[:7]}"))

    def test_show_at_today_prints_the_latest_snapshot(self):
        self.add_text(self.first, "\nToday's text.\n")

        out = self.ok("issue", "show", "api:1", "--at", datetime.date.today().isoformat())

        self.assertIn("Today's text.", out)

    def test_show_at_a_date_before_every_snapshot_fails(self):
        err = self.refused("issue", "show", "api:1", "--at", "2000-01-01")

        self.assertIn("no snapshot on or before 2000-01-01", err)

    def test_show_at_an_unknown_snapshot_fails(self):
        err = self.refused("issue", "show", "api:1", "--at", "deadbeef")

        self.assertIn("no snapshot 'deadbeef'", err)

    def test_show_at_finds_a_deleted_note_by_its_reference(self):
        before = self.head()
        self.ok("issue", "delete", "api:2")

        out = self.ok("issue", "show", "api:2", "--at", before)

        self.assertIn("# Second", out)

    def test_show_at_finds_a_transferred_note_under_its_old_reference(self):
        before = self.head()
        self.ok("issue", "transfer", "api:2", "web")

        out = self.ok("issue", "show", "web:1", "--at", before)

        self.assertTrue(out.startswith(f"{self.second} at"))

    def test_show_at_a_snapshot_before_the_note_existed_fails(self):
        first_snapshot = git(self.root, "rev-list", "--max-parents=0", "HEAD")

        err = self.refused("issue", "show", "api:1", "--at", first_snapshot)

        self.assertIn(f"api:1 is not in snapshot {first_snapshot[:7]}", err)


class RestoreLiveNoteTest(RestoreTestCase):
    def test_restore_writes_the_old_body_and_keeps_the_current_frontmatter(self):
        before = self.add_text(self.first, "\nOld text.\n")
        self.first.write_text(self.first.read_text().replace("Old text.", "New text."))
        self.ok("issue", "close", "api:1")

        self.ok("issue", "restore", "api:1", "--at", before)

        text = self.first.read_text()
        self.assertIn("Old text.", text)
        self.assertNotIn("New text.", text)
        self.assertIn("status: done", text)

    def test_restore_of_a_live_note_needs_at(self):
        err = self.refused("issue", "restore", "api:1")

        self.assertIn("api:1 exists; give --at", err)

    def test_restore_takes_a_snapshot_that_names_where_it_came_from(self):
        before = self.add_text(self.first, "\nOld text.\n")
        self.add_text(self.first, "More.\n")

        self.ok("issue", "restore", "api:1", "--at", before)

        self.assertEqual(git(self.root, "log", "-1", "--format=%s"), "issue restore: api:1")
        trailer = git(self.root, "log", "-1", "--format=%(trailers:key=Restored-from,valueonly)")
        self.assertEqual(trailer, before)
        self.assertEqual(self.status(), "")

    def test_restore_json_lists_the_note(self):
        before = self.add_text(self.first, "\nOld text.\n")
        self.add_text(self.first, "More.\n")

        data = json.loads(self.ok("issue", "restore", "api:1", "--at", before, "--json"))

        self.assertEqual((data["path"], data["written"]), (str(self.first), [str(self.first)]))


class RestoreGoneNoteTest(RestoreTestCase):
    def test_restore_brings_a_deleted_note_back_as_it_was_with_its_evidence(self):
        evidence = self.root / "projects" / "api" / "evidence" / "2-trace" / "notes.md"
        evidence.parent.mkdir(parents=True)
        evidence.write_text("trace notes\n")
        self.ok("issue", "close", "api:2")
        text = self.second.read_text()
        self.ok("forge")
        self.ok("issue", "delete", "api:2")

        self.ok("issue", "restore", "api:2")

        self.assertEqual(self.second.read_text(), text)
        self.assertEqual(evidence.read_text(), "trace notes\n")
        self.assertEqual(self.status(), "")

    def test_restore_refuses_a_merged_note(self):
        self.ok("issue", "merge", "api:2", "--into", "api:1")

        err = self.refused("issue", "restore", "api:2")

        today = datetime.date.today().isoformat()
        self.assertIn(f"api:2 was merged into api:1 on {today}; its text is there", err)
        self.assertFalse(self.second.exists())

    def test_restore_of_a_reference_no_snapshot_holds_fails(self):
        err = self.refused("issue", "restore", "api:9")

        self.assertIn("api:9 is in no snapshot of this realm", err)


class WithoutSnapshotsTest(RefusalTestCase):
    def build(self):
        self.setup_tree()

    def test_show_at_and_restore_need_snapshots(self):
        self.ok("issue", "new", "First", "-p", "api")

        for args in (("issue", "show", "api:1", "--at", "HEAD"), ("issue", "restore", "api:1", "--at", "HEAD")):
            with self.subTest(args=args):
                self.assertIn(NO_SNAPSHOTS, self.refused(*args))


if __name__ == "__main__":
    unittest.main()
