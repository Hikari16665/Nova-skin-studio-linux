"""Offline checks for the GitHub community PR to official PR handoff."""
import base64
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import gallery
import relay
from prepare_official import git


class RelayTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.job = dict(id="demo", version="1.0.0", sha256="a"*64, readme=None, minimum=None)
        self.receipt = dict(schema=2, authorized=True, official=True, communitySha256="b"*64,
                            githubUserId=23, plugins=[self.job])
        self.meta = dict(submission=self.receipt)
        self.entries = [dict(id="demo", version="1.0.0")]
        self.pr = dict(merged_at="today", user=dict(id=23), head=dict(sha="d"*40), changed_files=1,
                       base=dict(ref="gallery", repo=dict(full_name=relay.STUDIO)))

    def test_consent_scope(self):
        gallery.check_submission(self.meta, self.entries)
        gallery.check_submission(dict(submission=dict(self.receipt, official=False, plugins=[])), self.entries)
        for changes in [dict(authorized=False), dict(official=False), dict(githubUserId=True), dict(plugins=[]),
                        dict(plugins=[self.job]*2), dict(plugins=[dict(self.job, version="2")])]:
            with self.assertRaises(ValueError):
                gallery.check_submission(dict(submission=dict(self.receipt, **changes)), self.entries)

    def test_one_plugin_from_series(self):
        entries = self.entries + [dict(id="other", version="2.0.0")]
        job = dict(self.job, description="Single case", preserveResolution=True)
        gallery.check_submission(dict(submission=dict(self.receipt, plugins=[job])), entries)
        for jobs in [[job, job], [dict(job, id="unknown")], [dict(job, id="other")],
                     [dict(job, preserveResolution=1)], [dict(job, description="one\ntwo")],
                     [dict(job, unexpected=True)], [None]]:
            with self.subTest(jobs=jobs), self.assertRaises(ValueError):
                gallery.check_submission(dict(submission=dict(self.receipt, plugins=jobs)), entries)
        with patch.object(relay, "snapshot", return_value=("revision", self.root)), \
             patch.object(relay, "read_json", return_value=self.meta), patch.object(relay, "git"), \
             self.assertRaisesRegex(ValueError, "No consent for this plugin"):
            relay.build(self.root, "demo", "other", self.root, self.root)

    def test_pr_identity(self):
        relay.verify_author(self.pr, self.meta)
        for changes in [dict(merged_at=None), dict(user=dict(id=22)), dict(base=dict(self.pr["base"], ref="main"))]:
            with self.assertRaises(ValueError):
                relay.verify_author(dict(self.pr, **changes), self.meta)

    def test_approved_contents(self):
        content = base64.b64encode(gallery.encode(self.meta)).decode()
        with patch.object(relay, "remote", return_value="revision"), \
             patch.object(relay, "api", side_effect=[self.pr, [dict(filename=f"skins/{self.root.name}/theme.json")],
                 dict(encoding="base64", content=content),
                 dict(truncated=False, tree=[dict(path=f"skins/{self.root.name}/new", sha="d"*40, type="blob")])]):
            with self.assertRaisesRegex(ValueError, "files do not match"):
                relay.verify_live(self.root, "revision", self.root, self.meta, 4)

    def test_unrelated_pr_cannot_prove_consent(self):
        for path in ["skins/unrelated/theme.json", f"skins/{self.root.name}/README.md"]:
            with patch.object(relay, "remote", return_value="revision"), \
                 patch.object(relay, "api", side_effect=[self.pr, [dict(filename=path)]]), \
                 self.assertRaisesRegex(ValueError, "this theme only"):
                relay.verify_live(self.root, "revision", self.root, self.meta, 4)

    def test_private_files_and_changed_snapshot(self):
        git(self.root, "init", "-b", "gallery")
        folder = self.root / "skins/demo"
        folder.mkdir(parents=True)
        (folder / "theme.json").write_bytes(b"{}")
        git(self.root, "add", "skins")
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "theme")
        (folder / "theme.json").write_bytes(b"changed")
        with self.assertRaisesRegex(ValueError, "differs"):
            relay.snapshot(self.root.resolve(), "demo", self.root / "stage")
        with self.assertRaises(ValueError):
            relay.snapshot(self.root.resolve(), "../demo", self.root / "stage")

    def test_pending_job(self):
        fork = dict(fork=True, parent=dict(full_name=relay.UPSTREAM))
        pull = dict(head=dict(repo=dict(full_name=relay.FORK)))
        with patch.object(relay, "api", side_effect=[fork, [pull]]), self.assertRaises(ValueError):
            relay.ensure_idle(self.root)
        with patch.object(relay, "api", return_value=dict(fork=False)), self.assertRaises(ValueError):
            relay.ensure_idle(self.root)

    def test_stage_only(self):
        fork = dict(fork=True, parent=dict(full_name=relay.UPSTREAM))
        with patch.object(relay, "api", side_effect=[fork]) as api, \
             patch.object(relay, "remote", side_effect=[None, "a"*40, "b"*40]), \
             patch.object(relay, "git", return_value="b"*40) as command:
            relay.deliver(self.root, "a"*40, self.job, 10, publish=False)
            self.assertEqual(command.call_args.args[1:], ("push", "https://github.com/" + relay.FORK + ".git",
                                                        "HEAD:refs/heads/studio/10/demo/aaaaaaaaaaaa"))
            api.assert_called_once_with(self.root, "repos/" + relay.FORK)

    def test_only_publish_verified_fork(self):
        fork = dict(fork=True, parent=dict(full_name=relay.UPSTREAM))
        rev, head = "a"*40, "b"*40
        for remote, staged, error in [(None, "", "Stage and review"), (head, "changed", "different parent")]:
            with patch.object(relay, "api", side_effect=[fork, []]), patch.object(relay, "remote", return_value=remote), \
                 patch.object(relay, "git", return_value=staged), self.assertRaisesRegex(ValueError, error):
                relay.deliver(self.root, rev, self.job, 10, publish=True)
        with patch.object(relay, "api", side_effect=[fork, [], [], dict(html_url="mock")]) as api, \
             patch.object(relay, "remote", side_effect=[head, head, rev]), \
             patch.object(relay, "git"), patch.object(relay, "verify_staged") as verify:
            relay.deliver(self.root, rev, self.job, 10, publish=True)
            verify.assert_called_once_with(self.root, rev, head)
            self.assertIn("head=Violet-Ever86:studio/10/demo/aaaaaaaaaaaa", api.call_args.args)

    def test_restaging_only_tolerates_registry_clock(self):
        git(self.root, "init", "-b", "main")
        def commit():
            git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid",
                "commit", "-qm", "Local", "--allow-empty")
            return git(self.root, "rev-parse", "HEAD")
        base = commit()
        registry = self.root / "registry.json"
        data = dict(updated_at="2026-12-28T01:00:00Z", plugins=[self.job])
        registry.write_bytes(gallery.encode(data))
        git(self.root, "add", "registry.json")
        head = commit()
        git(self.root, "fetch", "-q", ".", "main")
        registry.write_bytes(gallery.encode(dict(data, updated_at="2026-12-28T02:00:00Z")))
        git(self.root, "add", "registry.json")
        relay.verify_staged(self.root, base, head)
        registry.write_bytes(gallery.encode(dict(data, plugins=[])))
        git(self.root, "add", "registry.json")
        with self.assertRaisesRegex(ValueError, "differs"):
            relay.verify_staged(self.root, base, head)


if __name__ == "__main__":
    unittest.main()
