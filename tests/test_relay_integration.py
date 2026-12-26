"""Opt-in loopback round trip with built Windows editor and a disposable gallery."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from threading import Thread
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
import intake
import relay
from prepare_official import git


@unittest.skipUnless(os.getenv("STUDIO_TEST_THEME"), "Provide a local project plugin to exercise the Windows client")
class RelayIntegration(unittest.TestCase):
    def test_round_trip(self):
        plugin = Path(os.environ["STUDIO_TEST_THEME"]).resolve()
        studio = Path(os.getenv("STUDIO_TEST_BUILDER", ROOT / "windows/bin/Release/net10.0-windows/win-x64/NovaSkinStudio.exe"))
        upstream = ROOT / "out/official-pr-base"
        with tempfile.TemporaryDirectory() as tmp:
            work = Path(tmp)
            database = work / "queue.db"
            db = intake.connect(database)
            self.addCleanup(db.close)
            code = intake.issue(db, "relay-test")
            with intake.Server(("127.0.0.1", 0), intake.Handler) as server:
                def serve():
                    server.db = intake.connect(database)
                    try:
                        server.serve_forever()
                    finally:
                        server.db.close()
                thread = Thread(target=serve, daemon=True)
                thread.start()
                try:
                    subprocess.run(["dotnet", "run", "--project", "tests/windows", "-c", "Release", "--no-build",
                                    "--", "--test-relay", f"http://127.0.0.1:{server.server_port}/v1/submissions", str(plugin)],
                                   env=dict(os.environ, STUDIO_TEST_CODE=code), cwd=ROOT, check=True, timeout=120)
                finally:
                    server.shutdown()
                    thread.join()
            row = db.execute("SELECT * FROM tickets").fetchone()
            gallery = work / "gallery"
            (gallery / "skins").mkdir(parents=True)
            relay.snapshot(row, gallery / "skins")
            git(gallery, "init", "-b", "gallery")
            git(gallery, "add", "skins")
            git(gallery, "-c", "user.name=Test", "-c", "user.email=test@example.invalid", "commit", "-qm", "Review")
            relay.accept(db, row["receipt"], gallery)
            job = db.execute("SELECT * FROM jobs").fetchone()
            self.assertEqual(job["state"], "queued")
            relay.build(db, job, gallery, upstream, studio)
            self.assertEqual(db.execute("SELECT state FROM jobs").fetchone()[0], "queued")
            db.close()


if __name__ == "__main__":
    unittest.main()
