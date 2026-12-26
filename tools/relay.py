"""Maintainer-only community review and serialized, opt-in PR delivery."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

import intake
from gallery import check, encode
from prepare_official import git, run, prepare, digest, read_json

UPSTREAM = "nova-ime/nova-plugins"
FORK = "Violet-Ever86/nova-plugins"
STUDIO = "Violet-Ever86/Nova-skin-studio"


def ticket(db, receipt):
    row = db.execute("SELECT * FROM tickets WHERE receipt=?", (receipt,)).fetchone()
    check(row, "Unknown receipt")
    return row


def snapshot(row, root):
    check(row["archive"] and intake.sha(row["archive"]) == row["archive_hash"], "Snapshot unavailable or changed")
    folder = root / row["theme"]
    intake.unpack(row["archive"], folder)
    return folder


def verify_commit(repo, revision, folder):
    """Compare every file, including unindexed credits, to raw Git blobs. No mutable working files."""
    check(re.fullmatch("[0-9a-f]{40}", revision), "Expected a full commit")
    prefix = f"skins/{folder.name}/"
    actual = {}
    for item in git(repo, "ls-tree", "-rz", revision, "--", prefix).split("\0"):
        if item:
            flags, path = item.split("\t", 1)
            mode, kind, oid = flags.split()
            check(mode == "100644" and kind == "blob", "Non-regular gallery entry")
            actual[path] = oid
    expected = {}
    for p in folder.rglob("*"):
        if p.is_file():
            data = p.read_bytes()
            # Git SHA-1 object IDs, independent of local CRLF and clean filters.
            expected[prefix + p.relative_to(folder).as_posix()] = hashlib.sha1(
                b"blob %d\0" % len(data) + data).hexdigest()
    check(actual == expected, "Gallery content differs from the authorized snapshot")


def accept(db, receipt, gallery):
    row = ticket(db, receipt)
    check(row["community"] == "review", "Receipt already reviewed")
    revision = git(gallery, "rev-parse", "refs/heads/gallery")
    with tempfile.TemporaryDirectory() as tmp:
        verify_commit(gallery, revision, snapshot(row, Path(tmp)))
    with db:
        changed = db.execute("""UPDATE tickets SET community='accepted',revision=?
                                WHERE receipt=? AND community='review'""", (revision, receipt))
        check(changed.rowcount == 1, "Already reviewed")
        db.execute("UPDATE jobs SET state='queued' WHERE receipt=? AND state='waiting'", (receipt,))


def reject(db, receipt):
    with db:
        check(db.execute("""UPDATE tickets SET community='rejected', archive=NULL
                         WHERE receipt=? AND community='review'""", (receipt,)).rowcount == 1, "Already reviewed")
        db.execute("UPDATE jobs SET state='closed' WHERE receipt=?", (receipt,))


def api(root, path, *args):
    return json.loads(run(root, "gh", "api", "--hostname", "github.com", path, *args))


def remote(root, repo, branch):
    result = git(root, "ls-remote", f"https://github.com/{repo}.git", "refs/heads/" + branch)
    return result.split()[0] if result else None


def reference(job):
    return "studio/" + job["receipt"] + "/" + job["pid"]


def change(db, job, state, pr=None, commit=None, package=None):
    with db:
        result = db.execute("""UPDATE jobs SET state=?,pr=COALESCE(?,pr),head=COALESCE(?,head),
                               package=COALESCE(?,package) WHERE receipt=? AND pid=? AND state=?""",
                            (state, pr, commit, package, job["receipt"], job["pid"], job["state"]))
        check(result.rowcount == 1, "Queue changed, refresh before continuing")


def bind_pr(db, job, result):
    check(result["base"]["repo"]["full_name"] == UPSTREAM and result["base"]["ref"] == "main" and
          result["head"]["repo"]["full_name"] == FORK and result["head"]["ref"] == reference(job) and
          result["head"]["sha"] == job["head"], "PR does not match the sent commit")
    state = "review" if result["state"] == "open" else "merged" if result.get("merged_at") else "closed"
    change(db, job, state, result["number"])


def deliver(db, job, tree, revision):
    fork = api(tree, "repos/" + FORK)
    check(fork["fork"] and fork["parent"]["full_name"] == UPSTREAM, "Unexpected fork parent")
    branch = reference(job)
    check(not remote(tree, FORK, branch), "Branch already exists")
    git(tree, "commit", "-q", "-m", f"Submit theme {job['pid']} {job['version']}")
    check(remote(tree, UPSTREAM, "main") == revision, "Upstream moved, refresh and rebuild")
    head = git(tree, "rev-parse", "HEAD")
    package = digest(tree / "dist" / (job["pid"] + ".novaplugin"))
    # Persist before either network write. A crashed delivery stays locked until reconciled.
    change(db, job, "sending", commit=head, package=package)
    git(tree, "push", f"https://github.com/{FORK}.git", "HEAD:refs/heads/" + branch)
    result = api(tree, "repos/" + UPSTREAM + "/pulls", "-X", "POST",
                 "-f", "head=" + FORK.split("/")[0] + ":" + branch, "-f", "base=main",
                 "-f", f"title=投稿主题 {job['pid']} {job['version']}",
                 "-f", "body=由星语皮肤工坊经作者授权代投。署名和许可见插件清单。请审核源码和市场索引。")
    bind_pr(db, dict(job, head=head, state="sending"), result)
    print(result["html_url"])


def build(db, job, gallery, upstream, builder, update_from=None, publish=False):
    row = ticket(db, job["receipt"])
    check(row["community"] == "accepted" and job["state"] == "queued", "Not an approved official request")
    check(not db.execute("SELECT 1 FROM jobs WHERE state IN ('sending','review')").fetchone(), "Another PR is pending")
    revision = git(upstream, "rev-parse", "HEAD")
    pid = job["pid"]
    recipe = json.loads(job["recipe"])
    check(recipe["id"] == pid and re.fullmatch(intake.PID, pid) and recipe["version"] == job["version"],
          "Mismatched job")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        folder = snapshot(row, root)
        verify_commit(gallery, row["revision"], folder)
        if publish:
            # Both stale upstream checkouts and unshared/replaced community designs fail closed.
            live = remote(gallery, STUDIO, "gallery")
            check(live and live == git(gallery, "rev-parse", "refs/heads/gallery"), "Sync the gallery first")
            git(gallery, "merge-base", "--is-ancestor", row["revision"], live)
            verify_commit(gallery, live, folder)
            index = json.loads(git(gallery, "show", live + ":catalog.json"))
            check(index["schema"] == 2 and any(t["id"] == row["theme"] and
                  t["manifestSha256"] == digest(folder / "theme.json") for t in index["themes"]),
                  "Wait for the gallery index to include the accepted theme")
            check(remote(upstream, UPSTREAM, "main") == revision, "Refresh the official clone first")
        design = next(k for k, v in read_json(folder / "theme.json")["examples"].items() if v == pid)
        request = root / "recipe.json"
        request.write_bytes(encode(recipe))
        product = root / (pid + ".novaplugin")
        # A headless build never needs the maintainer's GitHub token.
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA",
            "USERPROFILE", "PROGRAMDATA", "PROGRAMFILES", "DOTNET_ROOT", "DOTNET_ROOT_X64"}}
        result = subprocess.run([str(builder.resolve()), "--build-reviewed", str(folder / design), str(request),
                                 str(product)], cwd=root, timeout=120, capture_output=True, env=env)
        check(result.returncode == 0 and digest(product) == recipe["sha256"],
              "Builder failed or output changed; check the version and creator digest")
        output = root / "review"
        output.mkdir()
        prepare(upstream.resolve(), root, recipe, output, revision=revision, relay=True, update_from=update_from)
        tree = output / pid
        print(git(tree, "diff", "--cached", "--stat"))
        if publish:
            check(remote(gallery, STUDIO, "gallery") == live, "Gallery moved during build, review again")
            deliver(db, job, tree, revision)


def sync(db, job, root):
    check(job["state"] in ("review", "sending", "merged"), "No pending delivery")
    path = "repos/" + UPSTREAM + "/pulls"
    if job["state"] == "sending":
        branch = reference(job)
        results = api(root, path, "-X", "GET", "-f", "state=all", "-f",
                      "head=" + FORK.split("/")[0] + ":" + branch)
        if not results:
            head = remote(root, FORK, branch)
            check(not head, "Branch pushed. Verify it and open the missing PR manually, then sync")
            change(db, job, "queued")
            return
        check(len(results) == 1, "Ambiguous PR")
        result = results[0]
    else:
        result = api(root, path + "/" + str(job["pr"]))
    bind_pr(db, job, result)
    if result.get("merged_at"):
        revision = remote(root, UPSTREAM, "main")
        check(revision == git(root, "rev-parse", "HEAD"), "Refresh the official clone to verify listing")
        registry = json.loads(git(root, "show", revision + ":registry.json"))
        if any(p["id"] == job["pid"] and p["type"] == "theme" and p["version"] == job["version"]
               and p["sha256"] == job["package"] and not p.get("download_url") for p in registry["plugins"]):
            change(db, dict(job, state="merged"), "listed")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    actions = parser.add_subparsers(dest="action", required=True)
    actions.add_parser("list")
    for name in ("stage", "accept", "reject", "build", "sync", "cleanup", "cancel"):
        sub = actions.add_parser(name)
        sub.add_argument("receipt")
        if name == "stage":
            sub.add_argument("output", type=Path)
        if name in ("build", "sync", "cleanup", "cancel"):
            sub.add_argument("pid")
        if name in ("accept", "build"):
            sub.add_argument("gallery", type=Path)
        if name in ("build", "sync"):
            sub.add_argument("upstream", type=Path)
        if name == "build":
            sub.add_argument("builder", type=Path)
            sub.add_argument("--update-from")
            sub.add_argument("--publish", action="store_true", help="Push to the shared Fork and create a public PR")
    args = parser.parse_args()
    db = intake.connect(args.database)
    if args.action == "list":
        for row in db.execute("SELECT receipt,theme,archive_hash,community FROM tickets WHERE receipt IS NOT NULL"):
            print(row["theme"], json.dumps(intake.status(db, row)))
        return
    row = ticket(db, args.receipt)
    if args.action == "stage":
        with tempfile.TemporaryDirectory() as tmp:
            folder = snapshot(row, Path(tmp))
            shutil.copytree(folder, args.output / row["theme"])
        # Keep the private instructions out of the tree copied to Gallery.
        recipes = [json.loads(j["recipe"]) for j in db.execute(
            "SELECT recipe FROM jobs WHERE receipt=?", (row["receipt"],))]
        print("Official review (private):", json.dumps(recipes, ensure_ascii=False))
    elif args.action == "accept":
        accept(db, args.receipt, args.gallery)
    elif args.action == "reject":
        reject(db, args.receipt)
    else:
        job = db.execute("SELECT * FROM jobs WHERE receipt=? AND pid=?", (args.receipt, args.pid)).fetchone()
        check(job, "No official consent for this ID")
        if args.action == "build":
            build(db, job, args.gallery, args.upstream, args.builder, args.update_from, args.publish)
        elif args.action == "sync":
            sync(db, job, args.upstream)
        elif args.action == "cancel":
            check(job["state"] == "queued", "Only unsent jobs may be cancelled")
            change(db, job, "closed")
        elif args.action == "cleanup":
            check(job["pr"] and job["state"] in ("closed", "merged", "listed"), "PR still active")
            ref = "refs/heads/" + reference(job)
            git(Path(__file__).resolve().parent, "push", "--force-with-lease=" + ref + ":" + job["head"],
                f"https://github.com/{FORK}.git", ":" + ref)


if __name__ == "__main__":
    main()
