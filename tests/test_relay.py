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
        self.pr = dict(merged_at="today", user=dict(id=23), head=dict(sha="d"*40),
                       base=dict(ref="gallery", repo=dict(full_name=relay.STUDIO)))

    def test_consent_scope(self):
        gallery.check_submission(self.meta, self.entries)
        gallery.check_submission(dict(submission=dict(self.receipt, official=False, plugins=[])), self.entries)
        for changes in [dict(authorized=False), dict(official=False), dict(githubUserId=True), dict(plugins=[]),
                        dict(plugins=[self.job]*2), dict(plugins=[dict(self.job, version="2")])]:
            with self.assertRaises(ValueError):
                gallery.check_submission(dict(submission=dict(self.receipt, **changes)), self.entries)

    def test_pr_identity(self):
        relay.verify_author(self.pr, self.meta)
        for changes in [dict(merged_at=None), dict(user=dict(id=22)), dict(base=dict(self.pr["base"], ref="main"))]:
            with self.assertRaises(ValueError):
                relay.verify_author(dict(self.pr, **changes), self.meta)

    def test_approved_contents(self):
        content = base64.b64encode(gallery.encode(self.meta)).decode()
        with patch.object(relay, "remote", return_value="revision"), \
             patch.object(relay, "api", side_effect=[self.pr, dict(encoding="base64", content=content),
                 dict(truncated=False, tree=[dict(path=f"skins/{self.root.name}/new", sha="d"*40, type="blob")])]):
            with self.assertRaisesRegex(ValueError, "files do not match"):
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

    def test_explicit_publish(self):
        fork = dict(fork=True, parent=dict(full_name=relay.UPSTREAM))
        with patch.object(relay, "api", side_effect=[fork, [], dict(html_url="mock")]) as api, \
             patch.object(relay, "remote", side_effect=[None, "a"*40]), patch.object(relay, "git") as command:
            relay.deliver(self.root, "a"*40, self.job, 10)
            self.assertEqual(command.call_args.args[1:], ("push", "https://github.com/" + relay.FORK + ".git",
                                                        "HEAD:refs/heads/studio/10/demo"))
            self.assertIn("head=Violet-Ever86:studio/10/demo", api.call_args.args)


if __name__ == "__main__":
    unittest.main()
