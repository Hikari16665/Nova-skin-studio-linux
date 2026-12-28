"""Drive the public Gallery -> shared fork -> official market queue from trusted main."""
import argparse
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(Path("engine/tools").resolve()))
import relay
from gallery import check, encode
from prepare_official import digest, git, prepare, read_json

REPO = relay.STUDIO
APPROVED = ROOT / "approved.json"
GALLERY = Path("gallery").resolve()
UPSTREAM = Path("official").resolve()
PACKAGES = Path("candidates").resolve()
ID = r"[a-z0-9_-]{1,64}"
SHA = r"[0-9a-f]{40}"


def summary(message):
    print(message)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as out:
            print(message, file=out)


def api(path, *args):
    return relay.api(ROOT, "repos/" + path, *args)


def results(path):
    for page in range(1, 101):
        records = api(f"{path}&per_page=100&page={page}")
        yield from records
        if len(records) < 100:
            return
    raise ValueError("Incomplete GitHub history")


def label(number, state):
    # Only replace labels owned by this automation. Retain human triage and other metadata.
    owned = {"accepted", "staged", "review", "returned", "listed", "manual", "changes"}
    check(state in owned, "Invalid state")
    path = f"{REPO}/issues/{number}/labels"
    labels = {x["name"] for x in api(path)}
    target = "studio:" + state
    if target not in labels:
        api(path, "-X", "POST", "-f", "labels[]=" + target)
    for old in sorted(labels & {"studio:" + s for s in owned} - {target}):
        api(path + "/" + old, "-X", "DELETE")


def manifest(theme):
    check(re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", theme), "Invalid theme")
    return read_json(GALLERY / "skins" / theme / "theme.json")


def approved():
    data = read_json(APPROVED)
    check(data["schema"] == 1, "Invalid release list")
    seen = set()
    for record in data["approved"]:
        key = record["id"], record["version"]
        check(type(record["pr"]) is int and record["pr"] > 0 and re.fullmatch(ID, key[0]) and
              re.fullmatch(r"v?[0-9][a-zA-Z0-9.-]{0,63}", key[1]) and key not in seen, "Invalid or duplicate release")
        seen.add(key)
    return data["approved"]


def merged_number(sha):
    check(re.fullmatch(SHA, sha), "Missing gallery commit")
    pulls = api(f"{REPO}/commits/{sha}/pulls")
    numbers = [p["number"] for p in pulls if p["merged_at"] and p["base"]["ref"] == "gallery"
               and p["base"]["repo"]["full_name"] == REPO and p["merge_commit_sha"] == sha]
    check(len(numbers) <= 1, "Ambiguous merge")
    return numbers[0] if numbers else None


def stage_plan(number):
    if not number:
        number = merged_number(os.environ["MERGED_SHA"])
    if not number:
        summary("Direct gallery update, no submission PR to stage.")
        return []
    pr = api(f"{REPO}/pulls/{number}")
    check(pr["merged_at"] and pr["base"]["ref"] == "gallery" and pr["base"]["repo"]["full_name"] == REPO,
          "Expected a merged Gallery PR")
    files = list(results(f"{REPO}/pulls/{number}/files?"))
    matches = [m[1] for f in files if (m := re.fullmatch(r"skins/([^/]+)/theme\.json", f["filename"]))]
    if not matches:
        return []
    check(len(matches) == 1, "Review multi-theme changes manually")
    theme = matches[0]
    meta = manifest(theme)
    if not meta.get("submission", {}).get("official"):
        label(number, "accepted")
        summary(f"#{number} · community only")
        return []
    relay.verify_author(pr, meta)
    return [dict(pr=number, theme=theme, id=job["id"]) for job in meta["submission"]["plugins"]]


def publish_plan(check_only):
    # Approval order is the queue order. Closed requests never go back into the queue.
    pending = None
    history = [p for p in results(f"{relay.UPSTREAM}/pulls?state=all&base=main")
               if (p["head"]["repo"] or {}).get("full_name", "").casefold() == relay.FORK.casefold()]
    index = read_json(UPSTREAM / "registry.json")["plugins"]
    upstream = git(UPSTREAM, "rev-parse", "HEAD")
    statuses = {}
    for entry in approved():
        pid, number = entry["id"], entry["pr"]
        previous = next((p for p in history if relay.duplicate_submission(ROOT, p, entry)), None)
        if previous:
            listed = any(p["id"] == pid and p["version"] == entry["version"] for p in index)
            state = "review" if previous["state"] == "open" else "listed" if listed else "returned"
            summary(f"#{number} · {pid} · [{state}]({previous['html_url']})")
        elif entry["upstream"] != upstream:
            summary(f"#{number} · {pid} · official base changed, restage and approve a new commit.")
            state = "manual"
        else:
            state = "staged"
            if pending is None:
                pending = {k: entry[k] for k in ("pr", "theme", "id")}
        statuses.setdefault(number, set()).add(state)
    if not check_only:
        for number, states in statuses.items():
            label(number, next(s for s in ("returned", "manual", "review", "staged", "listed") if s in states))
    if not pending:
        return []
    try:
        relay.ensure_idle(ROOT)
    except ValueError as exc:
        if str(exc) not in ("Another PR is pending", "Daily studio submission limit reached"):
            raise
        summary(str(exc))
        return []
    return [pending]


def work_items():
    records = json.loads(os.environ["WORK_ITEMS"])
    check(isinstance(records, list) and 0 < len(records) <= 250, "Invalid work list")
    for item in records:
        pid, theme, number = item["id"], item["theme"], item["pr"]
        check(re.fullmatch(ID, pid) and type(number) is int and number > 0, "Invalid candidate")
        meta = manifest(theme)
        receipt = meta["submission"]
        check(receipt["authorized"] is True and receipt["official"] is True, "No author consent")
        job, = [j for j in receipt["plugins"] if j["id"] == pid]
        yield number, theme, meta, job


def rebuild():
    # The Windows runner has no delivery secret. Pass only the exact authorized binary to Linux.
    builder = Path("builder/NovaSkinStudio.exe").resolve()
    PACKAGES.mkdir()
    for number, theme, meta, job in work_items():
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            _, folder = relay.snapshot(GALLERY, theme, root / "source")
            check(read_json(folder / "theme.json") == meta, "Changed manifest")
            design, = [k for k, v in meta["examples"].items() if v == job["id"]]
            path = root / "recipe.json"
            path.write_bytes(encode(job))
            output = PACKAGES / (job["id"] + ".novaplugin")
            subprocess.run([builder, "--build-reviewed", folder / design, path, output],
                           cwd=root, check=True, timeout=120, capture_output=True)
            check(digest(output) == job["sha256"], "Receipt digest mismatch")
            summary(f"#{number} · {job['id']} · verified {job['sha256']}")


def deliver(mode):
    release = mode != "stage"
    revision = git(UPSTREAM, "rev-parse", "HEAD")
    records = list(work_items())
    check(not release or len(records) == 1, "Only one release per run")
    for number, theme, meta, job in records:
        with tempfile.TemporaryDirectory() as temp:
            scratch = Path(temp)
            accepted, folder = relay.snapshot(GALLERY, theme, scratch / "source")
            check(read_json(folder / "theme.json") == meta, "Changed manifest")
            head = relay.verify_live(GALLERY, accepted, folder, meta, number)
            check(relay.remote(UPSTREAM, relay.UPSTREAM, "main") == revision, "Official base moved")
            output = scratch / "review"
            output.mkdir()
            # prepare validates the digest before calling pinned official scripts, then limits the staged diff.
            prepare(UPSTREAM, PACKAGES, job, output, revision=revision, relay=True)
            check(relay.remote(GALLERY, REPO, "gallery") == accepted, "Gallery moved")
            check(relay.remote(ROOT, REPO, "main") == os.environ["GITHUB_SHA"], "Release policy changed")
            relay.deliver(output / job["id"], revision, job, number, publish=release, check_only=mode == "check",
                          approval=APPROVED, metadata=meta, pr_head=head)
            if not release:
                branch = f"studio/{number}/{job['id']}/{revision[:12]}"
                fork_head = relay.remote(ROOT, relay.FORK, branch)
                record = dict(pr=number, theme=theme, id=job["id"], version=job["version"], sha256=job["sha256"],
                              prHead=head, upstream=revision, forkHead=fork_head)
                summary(f"#{number} · [Fork](https://github.com/{relay.FORK}/tree/{branch})")
                summary("~~~json\n" + json.dumps(record, indent=2) + "\n~~~")
    if mode != "check":
        label(records[0][0], "review" if release else "staged")


def main():
    p = argparse.ArgumentParser()
    p.add_argument("action", choices=["plan", "build", "deliver"])
    p.add_argument("--mode", choices=["check", "stage", "publish"], default="check")
    args = p.parse_args()
    if args.action == "plan":
        records = stage_plan(int(os.environ.get("PR") or 0)) if args.mode == "stage" else publish_plan(args.mode == "check")
        for item in records:
            check(re.fullmatch(ID, item["id"]) and re.fullmatch(ID, item["theme"]), "Invalid queue record")
        with open(os.environ["GITHUB_OUTPUT"], "a", encoding="utf8") as out:
            print("items=" + json.dumps(records, separators=(",", ":")), file=out)
        summary(f"{args.mode} · {len(records)} candidate(s)")
    elif args.action == "build":
        rebuild()
    else:
        deliver(args.mode)


if __name__ == "__main__":
    main()
