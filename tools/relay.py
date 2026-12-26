"""Build a reviewed Gallery design locally, or explicitly deliver one official PR. No server or database."""
import argparse
import base64
import json
import os
from pathlib import Path
import re
import subprocess
import tempfile

import gallery
from gallery import check, encode
from prepare_official import git, run, prepare, digest, read_json

UPSTREAM = "nova-ime/nova-plugins"
FORK = "Violet-Ever86/nova-plugins"
STUDIO = "Violet-Ever86/Nova-skin-studio"


def api(root, path, *args):
    return json.loads(run(root, "gh", "api", "--hostname", "github.com", path, *args))


def remote(root, repo, branch):
    result = git(root, "ls-remote", f"https://github.com/{repo}.git", "refs/heads/" + branch)
    return result.split()[0] if result else None


def snapshot(repo, theme, root):
    """Copy public files from a committed, reviewed local Gallery. Never run a script from the submission."""
    check(re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", theme), "Invalid theme ID")
    revision = git(repo, "rev-parse", "refs/heads/gallery")
    check(git(repo, "branch", "--show-current") == "gallery", "Use the gallery worktree")
    folder = root / theme
    folder.mkdir(parents=True)
    prefix = f"skins/{theme}/"
    total = 0
    names = set()
    for item in git(repo, "ls-tree", "-rz", revision, "--", prefix).split("\0"):
        if not item:
            continue
        flags, path = item.split("\t", 1)
        mode, kind, oid = flags.split()
        check(mode == "100644" and kind == "blob" and path.startswith(prefix), "Unexpected Git entry")
        name = path[len(prefix):]
        check(name.casefold() not in names and not re.search(r'[\\:*?"<>|\x00-\x1f]', name) and
              all(p and not p.startswith(".") and not p.endswith((" ", ".")) and
                  not re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", p) for p in name.split("/")),
              "Invalid public path")
        names.add(name.casefold())
        source = repo / path
        check(source.resolve() == source and not source.is_symlink() and source.stat().st_size <= 64 << 20,
              "Invalid local file")
        total += source.stat().st_size
        check(total <= 256 << 20 and len(names) <= 500, "Snapshot too large")
        target = folder / name
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(source.read_bytes())
        check(git(repo, "hash-object", "--no-filters", str(target)) == oid, "File differs from gallery commit")
    gallery.inspect(folder, False, set())
    return revision, folder


def verify_author(pr, metadata):
    receipt = metadata["submission"]
    check(pr.get("merged_at") and pr["base"]["repo"]["full_name"] == STUDIO and pr["base"]["ref"] == "gallery"
          and pr["user"]["id"] == receipt["githubUserId"], "Unmerged, wrong base or account mismatch")


def verify_live(repo, revision, folder, metadata, number):
    check(number and number > 0 and remote(repo, STUDIO, "gallery") == revision, "Sync the published Gallery first")
    pr = api(repo, f"repos/{STUDIO}/pulls/{number}")
    verify_author(pr, metadata)
    head = pr["head"]["sha"]
    check(re.fullmatch("[a-f0-9]{40}", head), "Invalid PR commit")
    # Match the receipt to the author-submitted manifest. Gallery adds files and may reorder examples.
    original = api(repo, f"repos/{STUDIO}/contents/skins/{folder.name}/theme.json?ref={head}")
    check(original["encoding"] == "base64", "Missing original manifest")
    requested = json.loads(base64.b64decode(original["content"]))
    check(requested == {k: v for k, v in metadata.items() if k != "files"}, "PR and reviewed manifest differ")
    tree = api(repo, f"repos/{STUDIO}/git/trees/{head}?recursive=1")
    check(not tree["truncated"], "Cannot verify complete PR tree")
    prefix = f"skins/{folder.name}/"
    blobs = {x["path"][len(prefix):]: x["sha"] for x in tree["tree"] if x["path"].startswith(prefix)
             and x["type"] != "tree" and x["path"] != prefix + "theme.json"}
    check(blobs == {p.relative_to(folder).as_posix(): git(repo, "hash-object", "--no-filters", str(p))
                    for p in folder.rglob("*") if p.is_file() and p != folder / "theme.json"},
          "Reviewed files do not match author submission")
    index = json.loads(git(repo, "show", revision + ":catalog.json"))
    check(index["schema"] == 2 and any(t["id"] == folder.name and t["manifestSha256"] == digest(folder / "theme.json")
          for t in index["themes"]), "Wait for the Gallery index")


def ensure_idle(repo):
    # The shared fork is reserved for the single maintainer's serial queue.
    fork = api(repo, "repos/" + FORK)
    check(fork["fork"] and fork["parent"]["full_name"] == UPSTREAM, "Unexpected fork parent")
    for page in range(1, 101):
        pulls = api(repo, f"repos/{UPSTREAM}/pulls?state=open&base=main&per_page=100&page={page}")
        check(not any((p["head"]["repo"] or {}).get("full_name") == FORK for p in pulls), "Another PR is pending")
        if len(pulls) < 100:
            return
    raise ValueError("Could not confirm the queue is idle")


def deliver(tree, revision, job, number):
    pid = job["id"]
    branch = f"studio/{number}/{pid}"
    ensure_idle(tree)
    check(not remote(tree, FORK, branch), "Existing branch, check for an interrupted submission")
    git(tree, "commit", "-q", "-m", f"Submit theme {pid} {job['version']}")
    check(remote(tree, UPSTREAM, "main") == revision, "Upstream moved, refresh and rebuild")
    git(tree, "push", f"https://github.com/{FORK}.git", "HEAD:refs/heads/" + branch)
    result = api(tree, "repos/" + UPSTREAM + "/pulls", "-X", "POST",
                 "-f", "head=" + FORK.split("/")[0] + ":" + branch, "-f", "base=main",
                 "-f", f"title=投稿主题 {pid} {job['version']}",
                 "-f", f"body=由星语皮肤工坊经作者授权代投。社区审核 https://github.com/{STUDIO}/pull/{number}")
    print(result["html_url"])


def build(repo, theme, pid, upstream, builder, update_from=None, publish=None):
    repo = repo.resolve()
    revision = git(upstream, "rev-parse", "HEAD")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        accepted, folder = snapshot(repo, theme, root / "source")
        metadata = read_json(folder / "theme.json")
        receipt = metadata.get("submission", {})
        check(receipt.get("official") is True and receipt.get("authorized") is True, "No official consent")
        job = next((j for j in receipt["plugins"] if j["id"] == pid), None)
        check(job and re.fullmatch(r"[a-z0-9_-]{1,64}", pid), "No consent for this plugin")
        if publish is not None:
            verify_live(repo, accepted, folder, metadata, publish)
            check(remote(upstream, UPSTREAM, "main") == revision, "Refresh the official clone first")
        design = next(k for k, v in metadata["examples"].items() if v == pid)
        request = root / "recipe.json"
        request.write_bytes(encode(job))
        product = root / (pid + ".novaplugin")
        env = {k: v for k, v in os.environ.items() if k.upper() in {
            "PATH", "SYSTEMROOT", "WINDIR", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA",
            "USERPROFILE", "PROGRAMDATA", "PROGRAMFILES", "DOTNET_ROOT", "DOTNET_ROOT_X64"}}
        result = subprocess.run([str(builder.resolve()), "--build-reviewed", str(folder / design), str(request),
                                 str(product)], cwd=root, timeout=120, capture_output=True, env=env)
        check(result.returncode == 0 and digest(product) == job["sha256"], "Build failed or candidate digest changed")
        output = root / "review"
        output.mkdir()
        prepare(upstream.resolve(), root, job, output, revision=revision, relay=True, update_from=update_from)
        tree = output / pid
        print(git(tree, "diff", "--cached", "--stat"))
        if publish is not None:
            check(remote(repo, STUDIO, "gallery") == accepted, "Gallery moved during build, review again")
            deliver(tree, revision, job, publish)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("gallery", type=Path)
    parser.add_argument("theme")
    parser.add_argument("pid")
    parser.add_argument("upstream", type=Path)
    parser.add_argument("builder", type=Path)
    parser.add_argument("--update-from", help="Current official package SHA-256 after verifying ownership")
    parser.add_argument("--publish", type=int, metavar="COMMUNITY_PR", help="Push the shared fork and open a public PR")
    args = parser.parse_args()
    build(args.gallery, args.theme, args.pid, args.upstream, args.builder, args.update_from, args.publish)


if __name__ == "__main__":
    main()
