import datetime
import json
import subprocess
import unittest
from unittest import mock

from muspel.model import parse_note
from muspel.ops import link_repo, list_json, new_issue, prune, slugify, which_project
from muspel.render import generate
from muspel.repo import checkout_repo, remote_id
from muspel.tree import MuspelError, Tree, add_project, init_tree, read_user_config
from tests.helpers import TreeTestCase

TODAY = datetime.date(2026, 12, 17)


class RemoteIdTest(unittest.TestCase):
    def test_remote_id_github_forms_return_host_and_path(self):
        for url in [
            "git@github.com:acme/api.git",
            "https://github.com/acme/api",
            "https://github.com/acme/api.git",
            "ssh://git@github.com/acme/api.git",
        ]:
            with self.subTest(url=url):
                self.assertEqual(remote_id(url), "github.com/acme/api")

    def test_remote_id_other_hosts_return_host_and_path(self):
        for url, expected in [
            ("git@gitlab.com:acme/api.git", "gitlab.com/acme/api"),
            ("https://user@Git.Example.com:8443/team/sub/fw.git", "git.example.com/team/sub/fw"),
            ("ssh://git@host.example:2222/team/fw/", "host.example/team/fw"),
            ("git@bitbucket.org:acme/api.git", "bitbucket.org/acme/api"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(remote_id(url), expected)

    def test_remote_id_ssh_only_host_returns_web_host(self):
        for url, expected in [
            ("git@ssh.bitbucket.org:acme/api.git", "bitbucket.org/acme/api"),
            ("ssh://git@altssh.bitbucket.org:443/acme/api.git", "bitbucket.org/acme/api"),
            ("ssh://git@ssh.github.com:443/acme/api.git", "github.com/acme/api"),
            ("ssh://git@altssh.gitlab.com:443/acme/api.git", "gitlab.com/acme/api"),
        ]:
            with self.subTest(url=url):
                self.assertEqual(remote_id(url), expected)

    def test_remote_id_ssh_alias_is_stored_as_written(self):
        self.assertEqual(remote_id("git@github-work:acme/api.git"), "github-work/acme/api")

    def test_remote_id_local_remote_returns_none(self):
        for url in ["/srv/git/fw.git", "file:///srv/git/fw.git", "../fw.git"]:
            with self.subTest(url=url):
                self.assertIsNone(remote_id(url))


class NoGitTest(unittest.TestCase):
    def test_checkout_repo_without_git_installed_returns_none(self):
        with mock.patch("muspel.repo.subprocess.run", side_effect=FileNotFoundError("git")):
            self.assertEqual(checkout_repo("."), (None, None))


class SlugifyTest(unittest.TestCase):
    MAX_LEN = 80

    def test_slugify_empty_title_returns_issue(self):
        self.assertEqual(slugify("--"), "issue")

    def test_slugify_short_title_returns_whole_slug(self):
        self.assertEqual(slugify("Fix the --json output"), "fix-the-json-output")

    def test_slugify_short_title_ending_in_a_stop_word_is_kept(self):
        self.assertEqual(slugify("Pick a host and"), "pick-a-host-and")

    def test_slugify_slug_of_exactly_max_length_is_kept(self):
        title = "a" * 39 + " " + "b" * 40
        self.assertEqual(slugify(title), "a" * 39 + "-" + "b" * 40)

    def test_slugify_long_title_ends_at_a_word_boundary(self):
        slug = slugify("project add --repo leaves the project behind when the link fails and the repo is unknown to it")
        self.assertEqual(slug, "project-add-repo-leaves-the-project-behind-when-the-link-fails-and-the-repo-is")

    def test_slugify_cut_drops_trailing_stop_words(self):
        self.assertEqual(slugify("x" * 70 + " for the shop and the web"), "x" * 70)

    def test_slugify_single_word_longer_than_max_is_cut_at_max(self):
        self.assertEqual(slugify("x" * 90), "x" * self.MAX_LEN)


class RepoTestCase(TreeTestCase):
    def make_checkout(self, name, remote, remote_name="origin"):
        path = self.tmp / name
        path.mkdir()
        subprocess.run(["git", "init", "-q", str(path)], check=True)
        if remote:
            subprocess.run(["git", "-C", str(path), "remote", "add", remote_name, remote], check=True)
        return path


class LinkAndWhichTest(RepoTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.checkout = self.make_checkout("api-checkout", "git@github.com:acme/api.git")

    def test_link_repo_stores_owner_name_in_project_file(self):
        link_repo(self.tree, "api", self.checkout)

        self.assertEqual(self.tree.project_meta("api")["repos"], ["github.com/acme/api"])

    def test_link_repo_keeps_project_file_body(self):
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        project_file.write_text(project_file.read_text() + "\nHand text.\n")

        link_repo(self.tree, "api", self.checkout)

        self.assertIn("Hand text.", project_file.read_text())

    def test_link_repo_twice_is_idempotent(self):
        link_repo(self.tree, "api", self.checkout)
        link_repo(self.tree, "api", self.checkout)

        self.assertEqual(self.tree.project_meta("api")["repos"], ["github.com/acme/api"])

    def test_link_repo_keeps_trackers_of_linked_repos(self):
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        project_file.write_text(
            project_file.read_text().replace("repos: []", "repos:\n  - url: github.com/acme/web\n    tracker: self")
        )

        link_repo(self.tree, "api", self.checkout)

        meta = self.tree.project_meta("api")
        self.assertEqual(
            (meta["repos"], meta["trackers"]),
            (["github.com/acme/web", "github.com/acme/api"], {"github.com/acme/web": "self"}),
        )

    def test_link_repo_owned_by_other_project_raises(self):
        self.add("web")
        link_repo(self.tree, "web", self.checkout)

        with self.assertRaises(MuspelError):
            link_repo(self.tree, "api", self.checkout)

    def test_which_project_inside_linked_checkout_returns_project(self):
        link_repo(self.tree, "api", self.checkout)
        sub = self.checkout / "src"
        sub.mkdir()

        self.assertEqual(which_project(self.tree, sub), "api")

    def test_which_project_unlinked_checkout_returns_none(self):
        self.assertIsNone(which_project(self.tree, self.checkout))

    def test_which_project_outside_git_returns_none(self):
        self.assertIsNone(which_project(self.tree, self.tmp))


class LinkOtherHostsAndPathsTest(RepoTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")

    def link(self, project, target):
        return link_repo(self.tree, project, target, config_home=self.config_home)

    def test_link_repo_other_host_stores_host_and_path(self):
        checkout = self.make_checkout("gl", "git@gitlab.com:acme/api.git")

        self.link("api", checkout)

        self.assertEqual(self.tree.project_meta("api")["repos"], ["gitlab.com/acme/api"])

    def test_link_repo_sole_remote_not_named_origin_is_used(self):
        checkout = self.make_checkout("up", "git@github.com:acme/api.git", remote_name="upstream")

        self.link("api", checkout)

        self.assertEqual(self.tree.project_meta("api")["repos"], ["github.com/acme/api"])

    def test_link_repo_several_remotes_without_origin_raises(self):
        checkout = self.make_checkout("two", "git@github.com:acme/api.git", remote_name="a")
        subprocess.run(["git", "-C", str(checkout), "remote", "add", "b", "git@github.com:x/api.git"], check=True)

        with self.assertRaises(MuspelError) as ctx:
            self.link("api", checkout)

        self.assertIn("origin", str(ctx.exception))

    def test_link_repo_checkout_without_remote_links_its_top_by_path(self):
        checkout = self.make_checkout("local", None)
        sub = checkout / "src"
        sub.mkdir()

        self.link("api", sub)

        self.assertEqual(self.tree.project_meta("api")["repos"], [])
        self.assertEqual(which_project(self.tree, sub, config_home=self.config_home), "api")
        self.assertIn(checkout.resolve(), read_user_config(self.config_home).links)

    def test_link_repo_plain_folder_links_by_path(self):
        folder = self.tmp / "plain"
        (folder / "deep").mkdir(parents=True)

        self.link("api", folder)

        self.assertEqual(which_project(self.tree, folder / "deep", config_home=self.config_home), "api")

    def test_link_repo_path_linked_to_other_project_raises(self):
        folder = self.tmp / "plain"
        folder.mkdir()
        self.link("web", folder)

        with self.assertRaises(MuspelError):
            self.link("api", folder)

    def test_link_repo_missing_folder_raises(self):
        with self.assertRaises(MuspelError):
            self.link("api", self.tmp / "nope")

    def test_link_repo_remote_added_later_moves_link_into_tree(self):
        checkout = self.make_checkout("local", None)
        self.link("api", checkout)
        subprocess.run(
            ["git", "-C", str(checkout), "remote", "add", "origin", "git@github.com:acme/api.git"], check=True
        )

        self.link("api", checkout)

        self.assertEqual(self.tree.project_meta("api")["repos"], ["github.com/acme/api"])
        self.assertEqual(read_user_config(self.config_home).links, {})

    def test_which_project_path_link_to_other_tree_returns_none(self):
        folder = self.tmp / "plain"
        folder.mkdir()
        other = init_tree(self.tmp / "other", config_home=self.config_home)
        add_project(Tree(other), "api", "x")
        link_repo(Tree(other), "api", folder, config_home=self.config_home)

        self.assertIsNone(which_project(self.tree, folder, config_home=self.config_home))


class NewIssueTest(RepoTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")

    def new(self, *args, **kwargs):
        path = new_issue(self.tree, *args, today=TODAY, **kwargs)
        meta, title, body = parse_note(path.read_text())
        return path, meta, title, body

    def test_new_issue_writes_open_unscored_backlog_note(self):
        path, meta, title, _ = self.new("api", "task", "Upgrade the driver")

        self.assertEqual(path.name, "1-upgrade-the-driver.md")
        self.assertEqual(title, "Upgrade the driver")
        self.assertEqual(
            (meta["status"], meta["plan"], meta["since"], meta["created"]),
            ("open", "backlog", "2026-12-17", "2026-12-17"),
        )
        self.assertEqual(meta["score"], "")

    def test_new_issue_subtype_word_sets_type_and_subtype(self):
        _, meta, _, _ = self.new("api", "investigation", "Why")

        self.assertEqual((meta["type"], meta["subtype"]), ("task", "investigation"))

    def test_new_issue_bug_starts_assumed_with_bug_sections(self):
        _, meta, _, body = self.new("api", "bug", "It hangs")

        self.assertEqual(meta["evidence"], ["assumed"])
        self.assertIn("## Mechanism", body)

    def test_new_issue_feature_ends_with_done_when_section(self):
        _, _, _, body = self.new("api", "feature", "Export roadmaps")

        self.assertTrue(body.rstrip().endswith("## Done when"))

    def test_new_issue_shared_lists_no_projects(self):
        _, meta, _, _ = self.new("shared", "task", "Both")

        self.assertEqual(meta["projects"], [])

    def test_new_issue_same_title_gets_suffix(self):
        self.new("api", "task", "Same")

        path, _, _, _ = self.new("api", "task", "Same")

        self.assertEqual(path.name, "2-same.md")

    def test_new_issue_unknown_type_raises(self):
        with self.assertRaises(MuspelError):
            self.new("api", "story", "x")

    def test_new_issue_unknown_project_raises(self):
        with self.assertRaises(MuspelError):
            self.new("ghost", "task", "x")

    def test_new_issue_explicit_template_wins(self):
        template = self.tmp / "t.md"
        template.write_text("## Mine\n")

        _, _, _, body = self.new("api", "task", "x", template=template)

        self.assertIn("## Mine", body)

    def test_new_issue_repo_template_beats_toml_template(self):
        checkout = self.make_checkout("api-checkout", "git@github.com:acme/api.git")
        link_repo(self.tree, "api", checkout)
        (checkout / ".github" / "ISSUE_TEMPLATE").mkdir(parents=True)
        (checkout / ".github" / "ISSUE_TEMPLATE" / "bug_report.md").write_text(
            "---\nname: Bug report\n---\n## From repo\n"
        )
        (self.root / "muspel.toml").write_text('[templates]\nbug = "bug.md"\n')
        (self.root / "bug.md").write_text("## From toml\n")
        self.tree._config = None

        _, _, _, body = self.new("api", "bug", "x", cwd=checkout)

        self.assertIn("## From repo", body)
        self.assertNotIn("name: Bug report", body)

    def test_new_issue_toml_template_beats_builtin(self):
        (self.root / "muspel.toml").write_text('[templates]\ntask = "task.md"\n')
        (self.root / "task.md").write_text("## From toml\n")
        self.tree._config = None

        _, _, _, body = self.new("api", "task", "x")

        self.assertIn("## From toml", body)

    def test_new_issue_passes_check(self):
        from muspel.check import check_tree

        self.new("api", "maintenance", "x")

        errors = [f for f in check_tree(self.tree, today=TODAY) if f.level == "error"]

        self.assertEqual(errors, [])


class PruneTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.old = self.write_issue("api", "old", status="done", since="2025-01-01")
        self.linker = self.write_issue("api", "linker", body="See [old](old.md).\n")

    def test_prune_dry_run_lists_without_deleting(self):
        result = prune(self.tree, today=TODAY, dry_run=True)

        self.assertEqual([r.path for r in result], [self.old])
        self.assertTrue(self.old.exists())

    def test_prune_deletes_expired_and_reports_linkers(self):
        result = prune(self.tree, today=TODAY)

        self.assertFalse(self.old.exists())
        self.assertEqual(result[0].linked_from, [self.linker])

    def test_prune_keeps_open_and_recent_notes(self):
        recent = self.write_issue("api", "recent", status="done", since="2026-12-01")

        prune(self.tree, today=TODAY)

        self.assertTrue(recent.exists())
        self.assertTrue(self.linker.exists())


class ListJsonTest(TreeTestCase):
    def test_list_json_filters_and_versions(self):
        self.add("api")
        self.write_issue("api", "a", plan="now")
        self.write_issue("api", "b", plan="next")
        generate(self.tree, today=TODAY)

        data = json.loads(list_json(self.tree, plan="now"))

        self.assertEqual(data["version"], 5)
        self.assertEqual([i["path"] for i in data["issues"]], ["projects/api/issues/a.md"])
        self.assertEqual(data["issues"][0]["priority"], 3.0)

    def write_open_done_wontfix(self):
        self.add("api")
        self.write_issue("api", "open")
        self.write_issue("api", "done", status="done")
        self.write_issue("api", "dropped", status="wontfix")

    def listed(self, **kwargs):
        return [i["path"].rsplit("/", 1)[1] for i in json.loads(list_json(self.tree, **kwargs))["issues"]]

    def test_list_json_by_default_lists_only_open_issues(self):
        self.write_open_done_wontfix()
        self.assertEqual(self.listed(), ["open.md"])

    def test_list_json_all_lists_closed_issues_too(self):
        self.write_open_done_wontfix()
        self.assertEqual(sorted(self.listed(include_closed=True)), ["done.md", "dropped.md", "open.md"])

    def test_list_json_status_done_lists_only_done_issues(self):
        self.write_open_done_wontfix()
        self.assertEqual(self.listed(status="done"), ["done.md"])

    def bug_json(self, repos, project="api", **meta):
        """repos: `host/path` names, or (name, tracker) pairs."""
        self.add("api")
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        items = [{"url": r[0], "tracker": r[1]} if isinstance(r, tuple) else {"url": r} for r in repos]
        block = "repos:\n" + "".join(
            f"  - url: {i['url']}\n" + (f"    tracker: {i['tracker']}\n" if "tracker" in i else "") for i in items
        )
        project_file.write_text(project_file.read_text().replace("repos: []\n", block if items else "repos: []\n"))
        self.write_issue(project, "b", type="bug", evidence=["reproduced"], **meta)
        return json.loads(list_json(self.tree))["issues"][0]

    def test_list_json_bug_in_repo_with_tracker_self_files_to_that_repo(self):
        issue = self.bug_json([("github.com/acme/api", "self"), ("gitlab.com/acme/tools", "self")])

        self.assertEqual((issue["ready_to_file"], issue["file_to"]), (True, ["github.com/acme/api"]))

    def test_list_json_bug_in_repo_without_tracker_is_not_ready_to_file(self):
        issue = self.bug_json(["github.com/acme/api"])

        self.assertEqual((issue["ready_to_file"], issue["file_to"]), (False, []))

    def test_list_json_bug_in_repo_with_tracker_none_is_not_ready_to_file(self):
        issue = self.bug_json([("github.com/acme/api", "none")])

        self.assertEqual((issue["ready_to_file"], issue["file_to"]), (False, []))

    def test_list_json_bug_in_repo_with_github_tracker_files_to_tracker(self):
        issue = self.bug_json([("github.com/acme/api", "https://github.com/acme/issues/")])

        self.assertEqual((issue["ready_to_file"], issue["file_to"]), (True, ["github.com/acme/issues"]))

    def test_list_json_bug_in_repo_with_jira_tracker_is_not_ready_to_file(self):
        issue = self.bug_json([("github.com/acme/api", "acme.atlassian.net/browse/API")])

        self.assertEqual((issue["ready_to_file"], issue["file_to"]), (False, []))

    def test_list_json_repos_sharing_one_tracker_list_it_once(self):
        issue = self.bug_json(
            [("github.com/acme/api", "github.com/acme/issues"), ("github.com/acme/web", "github.com/acme/issues")]
        )

        self.assertEqual(issue["file_to"], ["github.com/acme/issues"])

    def test_list_json_bug_in_project_not_on_github_is_not_ready_to_file(self):
        issue = self.bug_json([("gitlab.com/acme/api", "self")])

        self.assertEqual((issue["ready_to_file"], issue["file_to"]), (False, []))

    def test_list_json_bug_in_project_without_repos_is_not_ready_to_file(self):
        issue = self.bug_json([])

        self.assertEqual((issue["ready_to_file"], issue["file_to"]), (False, []))

    def test_list_json_shared_bug_files_to_repos_of_its_projects(self):
        self.add("web")
        issue = self.bug_json([("github.com/acme/api", "self")], project="shared", projects=["api", "web"])

        self.assertEqual((issue["ready_to_file"], issue["file_to"]), (True, ["github.com/acme/api"]))


if __name__ == "__main__":
    unittest.main()


class SetFieldsTest(TreeTestCase):
    def test_set_fields_changes_values_and_keeps_order_and_body(self):
        from muspel.ops import set_fields

        self.add("api")
        path = self.write_issue("api", "x", body="Body stays.\n")

        set_fields(path, {"status": "done", "plan": "next"})

        meta, _, body = parse_note(path.read_text())
        self.assertEqual((meta["status"], meta["plan"]), ("done", "next"))
        self.assertEqual(list(meta)[:3], ["id", "type", "subtype"])
        self.assertIn("Body stays.", body)

    def test_set_fields_missing_key_is_added(self):
        from muspel.ops import set_fields

        self.add("api")
        path = self.write_issue("api", "x", plan=None)

        set_fields(path, {"plan": "now"})

        self.assertEqual(parse_note(path.read_text())[0]["plan"], "now")

    def test_set_fields_block_value_replaces_old_block_and_keeps_next_key(self):
        from muspel.ops import set_fields

        self.add("api")
        path = self.write_issue("api", "x", upstream="https://github.com/o/r/issues/1")

        set_fields(path, {"score": {"business_value": 8, "job_size": 1}})

        meta = parse_note(path.read_text())[0]
        self.assertEqual(meta["score"], {"business_value": 8, "job_size": 1})
        self.assertEqual(meta["upstream"], "https://github.com/o/r/issues/1")

    def test_set_fields_empty_value_removes_old_block(self):
        from muspel.ops import set_fields

        self.add("api")
        path = self.write_issue("api", "x")

        set_fields(path, {"score": ""})

        self.assertNotIn("job_size", path.read_text())
        self.assertEqual(parse_note(path.read_text())[0]["score"], "")


class EditIssueTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.path = self.write_issue(
            "api", "x", job_size=None, risk_reduction=None, business_value=None, time_criticality=None
        )

    def edit(self, **kwargs):
        from muspel.ops import edit_issue

        edit_issue(self.tree, self.issue(), today=TODAY, **kwargs)
        return parse_note(self.path.read_text())[0]

    def issue(self, path=None):
        from muspel.ops import resolve_issue

        return resolve_issue(self.tree, str(path or self.path), self.root)

    def test_edit_issue_sets_all_scores(self):
        meta = self.edit(scores={"business_value": 3, "risk_reduction": 5, "job_size": 2})

        self.assertEqual(meta["score"], {"business_value": 3, "risk_reduction": 5, "job_size": 2})

    def test_edit_issue_partial_scores_raise_and_write_nothing(self):
        before = self.path.read_text()

        with self.assertRaises(MuspelError):
            self.edit(scores={"risk_reduction": 5})

        self.assertEqual(self.path.read_text(), before)

    def test_edit_issue_evidence_on_task_raises(self):
        with self.assertRaises(MuspelError):
            self.edit(updates={"evidence": ["static"]})

    def test_edit_issue_add_evidence_appends_once(self):
        bug = self.write_issue("api", "bug", type="bug", subtype=None, evidence=["static"])
        from muspel.ops import edit_issue

        edit_issue(self.tree, self.issue(bug), today=TODAY, add_evidence=["observed", "static"])

        self.assertEqual(parse_note(bug.read_text())[0]["evidence"], ["static", "observed"])

    def test_edit_issue_parent_writes_relative_path(self):
        self.add("web")
        epic = self.write_issue("web", "epic")
        shared = self.write_issue("shared", "both", projects=["api", "web"])
        from muspel.ops import edit_issue

        edit_issue(self.tree, self.issue(shared), today=TODAY, parent=str(epic))

        self.assertEqual(parse_note(shared.read_text())[0]["parent"], "../../web/issues/epic.md")

    def test_edit_issue_bad_github_url_raises(self):
        with self.assertRaises(MuspelError):
            self.edit(updates={"upstream": "not a url"})

    def test_edit_issue_existing_error_does_not_block_edit(self):
        self.path.write_text(self.path.read_text().replace("since: 2026-12-01", "since: soon"))

        meta = self.edit(scores={"business_value": 1, "risk_reduction": 1, "job_size": 1})

        self.assertEqual(meta["score"]["job_size"], 1)


class TransferIssueTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        self.add("web")
        self.note = self.write_issue("api", "x", body="See [other](other.md).\n")
        self.other = self.write_issue("api", "other", body="Back to [x](x.md).\n")
        self.child = self.write_issue("api", "child", parent="x.md")

    def transfer(self, project, projects=None):
        from muspel.ops import resolve_issue, transfer_issue

        issue = resolve_issue(self.tree, str(self.note), self.root)
        return transfer_issue(self.tree, issue, project, projects=projects)

    def test_transfer_moves_note_to_project(self):
        new = self.transfer("web")

        self.assertEqual(new, self.root / "projects" / "web" / "issues" / "1-x.md")
        self.assertFalse(self.note.exists())

    def test_transfer_rewrites_inbound_links_and_parents(self):
        self.transfer("web")

        self.assertIn("[x](../../web/issues/1-x.md)", self.other.read_text())
        self.assertEqual(parse_note(self.child.read_text())[0]["parent"], "../../web/issues/1-x.md")

    def test_transfer_rewrites_links_inside_moved_note(self):
        new = self.transfer("web")

        self.assertIn("[other](../../api/issues/other.md)", new.read_text())

    def test_transfer_to_shared_sets_projects(self):
        new = self.transfer("shared", projects=["api", "web"])

        self.assertEqual(parse_note(new.read_text())[0]["projects"], ["api", "web"])

    def test_transfer_out_of_shared_drops_projects(self):
        new = self.transfer("shared", projects=["api", "web"])
        from muspel.ops import resolve_issue, transfer_issue

        back = transfer_issue(self.tree, resolve_issue(self.tree, str(new), self.root), "web")

        self.assertNotIn("projects", parse_note(back.read_text())[0])

    def test_transfer_same_project_raises(self):
        with self.assertRaises(MuspelError):
            self.transfer("api")

    def test_transfer_name_taken_gets_suffix(self):
        self.write_issue("web", "x")
        taken = self.root / "projects" / "web" / "issues" / "2-x.md"
        taken.write_text(taken.parent.joinpath("x.md").read_text())

        self.assertEqual(self.transfer("web").name, "2-x-2.md")


class SearchTest(TreeTestCase):
    def test_search_matches_title_and_body_case_insensitive(self):
        from muspel.ops import search_issues

        self.add("api")
        self.write_issue("api", "a", title="Login times out")
        self.write_issue("api", "b", title="Other", body="The LOGIN page is slow.\n")
        self.write_issue("api", "c", title="Unrelated")

        found = search_issues(self.tree, "login")

        self.assertEqual(sorted(i.path.stem for i in found), ["a", "b"])


class ControlCharacterTest(TreeTestCase):
    """Text a command writes into a note must hold no control character: a newline would start a new line."""

    TODAY = datetime.date(2026, 12, 18)

    def setUp(self):
        super().setUp()
        self.add("api")

    def notes(self):
        return sorted(p.name for p in self.root.glob("projects/api/*/*.md"))

    def test_new_issue_title_with_newline_is_refused_and_writes_no_note(self):
        with self.assertRaisesRegex(MuspelError, "title must be one line without control characters"):
            new_issue(self.tree, "api", "bug", "Title one\nstatus: done", self.TODAY)
        self.assertEqual(self.notes(), [])

    def test_new_issue_title_with_escape_character_is_refused(self):
        with self.assertRaisesRegex(MuspelError, "title must be one line"):
            new_issue(self.tree, "api", "bug", "Red \x1b[31mtitle", self.TODAY)

    def test_new_todo_title_with_carriage_return_is_refused_and_writes_no_note(self):
        from muspel.ops import new_todo

        with self.assertRaisesRegex(MuspelError, "title must be one line"):
            new_todo(self.tree, "api", "Review\rnow", self.TODAY)
        self.assertEqual(self.notes(), [])

    def test_new_epic_title_with_newline_is_refused_and_writes_no_note(self):
        from muspel.ops import new_epic

        with self.assertRaisesRegex(MuspelError, "title must be one line"):
            new_epic(self.tree, "api", "Rework\nstatus: done", self.TODAY)
        self.assertEqual(self.notes(), [])

    def test_new_issue_blocker_url_with_newline_is_refused_and_writes_no_note(self):
        with self.assertRaisesRegex(MuspelError, "blocked_by must be one line"):
            new_issue(self.tree, "api", "task", "Wait", self.TODAY, blocked_by=["https://x.org/1\nstatus: done"])
        self.assertEqual(self.notes(), [])

    def test_new_issue_title_with_line_separator_is_refused(self):
        with self.assertRaisesRegex(MuspelError, "title must be one line"):
            new_issue(self.tree, "api", "bug", "Title one\u2028status: done", self.TODAY)

    def test_new_issue_title_with_unicode_text_is_kept(self):
        title = "Måle CO₂ \u2013 ved 85 %RH"
        path = new_issue(self.tree, "api", "task", title, self.TODAY)
        self.assertEqual(parse_note(path.read_text())[1], title)


class ProjectUsesTest(TreeTestCase):
    def setUp(self):
        super().setUp()
        self.add("api")
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        uses = "repos: [github.com/acme/api]\nuses: [github.com/acme/lib]"
        project_file.write_text(project_file.read_text().replace("repos: []", uses))

    def test_project_meta_reads_uses_as_repo_ids(self):
        self.assertEqual(self.tree.project_meta("api")["uses"], ["github.com/acme/lib"])

    def test_edit_project_keeps_uses(self):
        from muspel.ops import edit_project

        edit_project(self.tree, "api", "New description")

        self.assertEqual(self.tree.project_meta("api")["uses"], ["github.com/acme/lib"])

    def test_used_repo_is_not_a_filing_target(self):
        project_file = self.root / "projects" / "api" / "PROJECT.md"
        tracked = "repos:\n  - url: github.com/acme/api\n    tracker: self\n"
        project_file.write_text(project_file.read_text().replace("repos: [github.com/acme/api]\n", tracked))
        self.write_issue("api", "b", type="bug", evidence=["reproduced"])

        self.assertEqual(json.loads(list_json(self.tree))["issues"][0]["file_to"], ["github.com/acme/api"])
