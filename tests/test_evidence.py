"""Evidence follows its note: `issue transfer` moves the `<id>-<topic>` folders a note owns, keeping links."""

import json
import subprocess
import unittest

from tests.test_cli import CliTestCase


class TransferEvidenceTest(CliTestCase):
    """api:1 owns evidence/1-retry/run.log; web is the project it moves to, and already has note web:1."""

    def setUp(self):
        super().setUp()
        self.setup_tree()
        self.assertEqual(self.run_cli("project", "add", "web", "Frontend")[0], 0)
        self.web_note = self.new_issue("Cache headers", "web")
        self.note = self.new_issue("Retry webhooks", "api")
        self.log = self.root / "projects" / "api" / "evidence" / "1-retry" / "run.log"
        self.log.parent.mkdir(parents=True)
        self.log.write_text("timeout after 30 s\n")
        self.note.write_text(
            self.note.read_text() + "\n## Evidence\n\n- observed: [run](../evidence/1-retry/run.log)\n"
        )
        self.other = self.new_issue("Alert on retries", "api")
        self.other.write_text(self.other.read_text() + "\nSee [the run](../evidence/1-retry/run.log).\n")

    def new_issue(self, title, project):
        code, out, err = self.run_cli("issue", "new", title, "--type", "task", "-p", project)
        self.assertEqual(code, 0, err)
        return self.root / out.strip()

    def transfer(self):
        code, out, err = self.run_cli("issue", "transfer", str(self.note), "web", "--json")
        self.assertEqual(code, 0, err)
        return json.loads(out)

    def test_transfer_moves_the_evidence_folder_under_the_new_id(self):
        self.transfer()

        moved = self.root / "projects" / "web" / "evidence" / "2-retry" / "run.log"
        self.assertEqual(moved.read_text(), "timeout after 30 s\n")
        self.assertFalse(self.log.parent.exists())

    def test_transfer_keeps_the_moved_note_links_to_its_evidence(self):
        result = self.transfer()

        text = (self.root / result["path"]).read_text()
        self.assertIn("[run](../evidence/2-retry/run.log)", text)

    def test_transfer_rewrites_other_notes_links_to_the_evidence(self):
        self.transfer()

        self.assertIn("[the run](../../web/evidence/2-retry/run.log)", self.other.read_text())

    def test_transfer_lists_the_evidence_files_as_written_and_removed(self):
        result = self.transfer()

        self.assertIn(str(self.root / "projects" / "web" / "evidence" / "2-retry" / "run.log"), result["written"])
        self.assertIn(str(self.log), result["removed"])

    def test_transfer_leaves_out_files_git_ignores_from_written_and_removed(self):
        subprocess.run(["git", "init", "-q", str(self.root)], check=True)
        (self.root / ".gitignore").write_text("*.trace\n")
        trace = self.log.parent / "capture.trace"
        trace.write_text("bytes\n")

        result = self.transfer()

        moved = self.root / "projects" / "web" / "evidence" / "2-retry"
        self.assertTrue((moved / "capture.trace").is_file())
        listed = result["written"] + result["removed"]
        self.assertNotIn(str(moved / "capture.trace"), listed)
        self.assertNotIn(str(trace), listed)
        self.assertIn(str(moved / "run.log"), result["written"])

    def test_transfer_leaves_evidence_without_the_note_id_alone(self):
        shared = self.root / "projects" / "api" / "evidence" / "retry-design" / "notes.md"
        shared.parent.mkdir(parents=True)
        shared.write_text("# Retry design\n")
        other_owner = self.root / "projects" / "api" / "evidence" / "11-other" / "a.log"
        other_owner.parent.mkdir(parents=True)
        other_owner.write_text("x\n")

        self.transfer()

        self.assertTrue(shared.is_file())
        self.assertTrue(other_owner.is_file())

    def test_transfer_keeps_links_inside_a_moved_analysis(self):
        analysis = self.log.parent / "analysis.md"
        analysis.write_text("[log](run.log) backs [the alert](../../issues/3-alert-on-retries.md).\n")

        self.transfer()

        text = (self.root / "projects" / "web" / "evidence" / "2-retry" / "analysis.md").read_text()
        self.assertEqual(text, "[log](run.log) backs [the alert](../../../api/issues/3-alert-on-retries.md).\n")

    def test_merge_into_another_project_keeps_evidence_links(self):
        code, _, err = self.run_cli("issue", "merge", str(self.other), "--into", str(self.web_note))
        self.assertEqual(code, 0, err)

        self.assertIn("[the run](../../api/evidence/1-retry/run.log)", self.web_note.read_text())

    def test_transfer_then_check_reports_no_evidence_warning(self):
        self.transfer()

        _, out, err = self.run_cli("forge", "--check")
        self.assertNotIn("names note", err + out)


if __name__ == "__main__":
    unittest.main()
