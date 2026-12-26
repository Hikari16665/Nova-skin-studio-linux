"""No GitHub access, application credentials or desktop build required."""
import io
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import unittest
from unittest.mock import patch
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import intake
import relay
from gallery import encode
from prepare_official import git


class RelayTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.db = intake.connect(":memory:")
        self.addCleanup(self.db.close)
        self.token = intake.issue(self.db, "sample")
        self.design = "examples/作品/design.json"
        self.meta = dict(title="作品", description="说明", author="作者", version="1.0.0",
                         license="MIT", source="原创", allowRemix=True, examples={self.design: "demo"})
        self.files = {
            "theme.json": encode(self.meta),
            self.design: encode(dict(schema=1, version="1.0.0", images={}, mirrors=[],
                                     doc=dict(id="demo", title="作品", author="作者", license="MIT", layers=[]))),
            "examples/作品/preview.png": (Path(__file__).parent / "fixtures/grid-lamp/source/lamp.png").read_bytes()
        }
        self.recipe = dict(id="demo", version="1.0.0", sha256="a"*64, readme=None, minimum=None)

    def request(self, **options):
        stream = io.BytesIO()
        with zipfile.ZipFile(stream, "w") as z:
            for name, data in self.files.items():
                z.writestr(name, data)
        archive = stream.getvalue()
        header = dict(schema=2, authorized=True, official=True, communitySha256=intake.sha(archive), plugins=[self.recipe])
        data = encode(dict(header, **options))
        return len(data).to_bytes(4, "big") + data + archive

    def submit(self, **options):
        return intake.receive(self.db, self.token, self.request(**options))["receipt"]

    def commit(self):
        git(self.root, "add", "skins")
        git(self.root, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "theme")

    def gallery(self, receipt):
        git(self.root, "init", "-b", "gallery")
        (self.root / "skins").mkdir()
        theme = relay.snapshot(relay.ticket(self.db, receipt), self.root / "skins")
        self.commit()
        return theme

    def test_consent_scope_and_hash(self):
        for changes in [dict(authorized=False), dict(communitySha256="0"*64), dict(official=False),
                        dict(plugins=[]), dict(plugins=[self.recipe]*2),
                        dict(plugins=[dict(self.recipe, version="2.0")])]:
            with self.assertRaises(ValueError):
                self.submit(**changes)
        receipt = self.submit(official=False, plugins=[])
        self.gallery(receipt)
        relay.accept(self.db, receipt, self.root)
        self.assertFalse(self.db.execute("SELECT * FROM jobs").fetchall())

    def test_materials_only(self):
        self.files = {"theme.json": encode(dict(self.meta, examples={})),
                      "materials/花.png": self.files["examples/作品/preview.png"]}
        with self.assertRaises(ValueError):
            self.submit()
        self.submit(official=False, plugins=[])

    def test_reject_untrusted_files(self):
        for name in ("../x", "materials/../x.png", "materials/.git/config", "examples/p.novaplugin",
                     "examples/a.official/design.json", "materials/con.png", "materials/x.png:secret"):
            with self.subTest(name=name), self.assertRaises(ValueError):
                self.files[name] = b"unknown"
                self.submit()
            del self.files[name]
        self.files["theme.json"] = encode(dict(self.meta, reviews={"demo": 42}))
        with self.assertRaises(ValueError):
            self.submit()

    def test_retries_and_expiry(self):
        request = self.request()
        with self.assertRaises(PermissionError):
            intake.receive(self.db, "invalid", request)
        result = intake.receive(self.db, self.token, request)
        self.assertEqual(result, intake.receive(self.db, self.token, request))
        with self.assertRaises(intake.Conflict):
            self.submit(official=False, plugins=[])
        relay.reject(self.db, result["receipt"])
        self.assertEqual(intake.receive(self.db, self.token, request)["plugins"][0]["state"], "closed")
        second = intake.issue(self.db, "sample")
        self.db.execute("UPDATE tickets SET expires=0")
        with self.assertRaises(PermissionError):
            intake.receive(self.db, second, request)

    def test_modified_gallery_commit(self):
        receipt = self.submit()
        theme = self.gallery(receipt)
        (theme / "README.md").write_text("changed")
        self.commit()
        with self.assertRaisesRegex(ValueError, "differs"):
            relay.accept(self.db, receipt, self.root)
        self.assertEqual(relay.ticket(self.db, receipt)["community"], "review")

    def test_duplicate_id_and_parallel_delivery(self):
        receipt = self.submit()
        self.gallery(receipt)
        relay.accept(self.db, receipt, self.root)
        self.token = intake.issue(self.db, "sample")
        other = self.submit()
        with self.assertRaises(sqlite3.IntegrityError):
            relay.accept(self.db, other, self.root)
        self.assertEqual(relay.ticket(self.db, other)["community"], "review")
        job = self.db.execute("SELECT * FROM jobs WHERE state='queued'").fetchone()
        relay.change(self.db, job, "sending")
        with self.assertRaises(sqlite3.IntegrityError):
            self.db.execute("UPDATE jobs SET pid='second', state='review' WHERE receipt=?", (other,))

    def test_fork_and_pr_binding(self):
        receipt = self.submit()
        self.gallery(receipt)
        relay.accept(self.db, receipt, self.root)
        job = self.db.execute("SELECT * FROM jobs").fetchone()
        with patch.object(relay, "api", return_value={"fork": False}), self.assertRaises(ValueError):
            relay.deliver(self.db, job, self.root, "a"*40)
        head = "1"*40
        result = dict(number=99, state="open", html_url="mock",
                      base=dict(repo=dict(full_name=relay.UPSTREAM), ref="main"),
                      head=dict(repo=dict(full_name=relay.FORK), ref=relay.reference(job), sha=head))
        with patch.object(relay, "api", side_effect=[dict(fork=True, parent=dict(full_name=relay.UPSTREAM)), result]), \
             patch.object(relay, "remote", side_effect=[None, "a"*40]), patch.object(relay, "digest", return_value="c"*64), \
             patch.object(relay, "git", return_value=head) as command:
            relay.deliver(self.db, job, self.root, "a"*40)
            self.assertEqual(command.call_args.args[1:3], ("push", "https://github.com/" + relay.FORK + ".git"))
        job = self.db.execute("SELECT * FROM jobs").fetchone()
        self.assertEqual((job["state"], job["pr"]), ("review", 99))
        with self.assertRaises(ValueError):
            relay.bind_pr(self.db, job, dict(result, head=dict(result["head"], sha="0"*40)))
        result.update(state="closed", merged_at="now")
        registry = dict(plugins=[dict(id="demo", type="theme", version="1.0.0", sha256="c"*64)])
        with patch.object(relay, "api", return_value=result), patch.object(relay, "remote", return_value=head), \
             patch.object(relay, "git", side_effect=[head, json.dumps(registry)]):
            relay.sync(self.db, job, self.root)
        self.assertEqual(self.db.execute("SELECT state FROM jobs").fetchone()[0], "listed")


if __name__ == "__main__":
    unittest.main()
