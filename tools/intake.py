"""Private, invite-only Studio intake. This process needs no Git or GitHub credentials."""
import argparse
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import io
import json
from pathlib import Path
import re
import secrets
import sqlite3
import tempfile
import time
import zipfile

import gallery
from gallery import check

MIB = 1 << 20
MAX_BODY = 132 * MIB + 4
PID = r"[a-z0-9_-]{1,64}"
VERSION = r"v?[0-9]+(?:\.[0-9]+)*(?:-(?:alpha|beta|rc)(?:\.?[0-9]+)?)?"
HASH = r"[0-9a-f]{64}"


def sha(data):
    return hashlib.sha256(data).hexdigest()


def connect(path):
    db = sqlite3.connect(path, timeout=10)
    db.row_factory = sqlite3.Row
    db.executescript("""
        CREATE TABLE IF NOT EXISTS tickets(
          token TEXT PRIMARY KEY, theme TEXT NOT NULL, expires INTEGER NOT NULL,
          receipt TEXT UNIQUE, request_hash TEXT, archive_hash TEXT, archive BLOB,
          community TEXT, revision TEXT);
        CREATE TABLE IF NOT EXISTS jobs(
          receipt TEXT NOT NULL, pid TEXT NOT NULL, version TEXT NOT NULL, recipe TEXT NOT NULL,
          state TEXT NOT NULL, pr INTEGER, head TEXT, package TEXT, PRIMARY KEY(receipt,pid));
        CREATE UNIQUE INDEX IF NOT EXISTS active_id ON jobs(pid)
          WHERE state IN ('queued','sending','review','merged');
        CREATE UNIQUE INDEX IF NOT EXISTS one_review ON jobs((1))
          WHERE state IN ('sending','review');
    """)
    return db


def issue(db, theme):
    check(re.fullmatch("[a-z0-9][a-z0-9_-]{0,63}", theme), "Invalid theme ID")
    token = secrets.token_hex(32)
    with db:
        db.execute("INSERT INTO tickets(token,theme,expires) VALUES(?,?,?)",
                   (sha(token.encode()), theme, int(time.time()) + 86400))
    return token


def safe_name(name):
    check(len(name) <= 1024 and not re.search(r'[\\:*?"<>|\x00-\x1f]', name), "Invalid file name")
    for part in name.rstrip("/").split("/"):
        check(0 < len(part) <= 255 and not part.startswith(".") and not part.endswith((" ", "."))
              and not re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", part)
              and not part.lower().endswith((".official", ".novaplugin")), "Unsafe path")
    check(re.fullmatch(r"theme\.json|README\.md|references/README\.md|(?:examples|materials|references)/"
                       r"|materials/.+\.(?i:png|jpg|jpeg|webp|gif)"
                       r"|examples/[^/]+/(?:design\.json|preview\.png|assets/[a-f0-9]{64}\.png)", name),
          "Unexpected public entry")


def unpack(data, folder):
    """Write regular files only, into a new private directory. Never extract links or metadata."""
    folder.mkdir()
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        entries = archive.infolist()
        check(0 < len(entries) <= 4096 and sum(e.file_size for e in entries) <= 256 * MIB, "Oversized archive")
        seen = set()
        for entry in entries:
            name = entry.filename
            safe_name(name)
            check(entry.orig_filename == name and name.casefold() not in seen and
                  (entry.external_attr >> 28) in (0, 4, 8) and entry.compress_type in (0, 8), "Invalid archive entry")
            seen.add(name.casefold())
            if entry.is_dir():
                check(not entry.file_size, "Invalid directory")
                continue
            limit = (4 if name.endswith((".md", ".json")) else 64) * MIB
            check(entry.file_size <= limit, "Oversized entry")
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            with target.open("xb") as stream:
                stream.write(archive.read(entry))
    meta = json.loads((folder / "theme.json").read_bytes())
    check(set(meta) == {"title", "description", "author", "source", "version", "license", "allowRemix", "examples"}
          and type(meta["allowRemix"]) is bool and re.fullmatch(VERSION, meta["version"]), "Invalid community metadata")
    summary = gallery.inspect(folder, True, set())
    examples = summary["examples"]
    check(len(examples) <= 64 and meta["examples"] == {e["file"]["path"]: e["id"] for e in examples},
          "Mismatched examples")
    for example in examples:
        doc = json.loads((folder / example["file"]["path"]).read_bytes())["doc"]
        check(doc["license"] == meta["license"] and re.fullmatch(VERSION, example["version"]), "Invalid credits/version")
    return {e["id"]: e for e in examples}


def validate(header, data, folder):
    check(set(header) == {"schema", "communitySha256", "authorized", "official", "plugins"} and
          header["schema"] == 2 and header["authorized"] is True and header["communitySha256"] == sha(data),
          "Missing consent or changed archive")
    examples = unpack(data, folder)
    jobs = header["plugins"]
    check(type(jobs) is list and header["official"] is bool(jobs), "Invalid scope")
    if jobs:
        check(len(jobs) == len(examples) and {j["id"] for j in jobs} == examples.keys(), "Incomplete consent")
    for j in jobs:
        check(set(j) == {"id", "version", "sha256", "minimum", "readme"} and
              j["version"] == examples[j["id"]]["version"] and re.fullmatch(HASH, j["sha256"]) and
              (j["minimum"] is None or re.fullmatch(r"[0-9]+(?:\.[0-9]+){1,3}", j["minimum"])) and
              (j["readme"] is None or len(j["readme"].encode()) <= 256 * 1024), "Invalid build recipe")


def lookup(db, token):
    ticket = db.execute("SELECT token,theme,expires,receipt,request_hash,archive_hash,community FROM tickets WHERE token=?",
                        (sha(token.encode()),)).fetchone()
    if not ticket or not ticket["receipt"] and ticket["expires"] < time.time():
        raise PermissionError()
    return ticket


def status(db, ticket):
    jobs = db.execute("SELECT pid AS id,version,state,pr FROM jobs WHERE receipt=?", (ticket["receipt"],))
    return dict(receipt=ticket["receipt"], sha256=ticket["archive_hash"], community=ticket["community"],
                plugins=[dict(row) for row in jobs])


class Conflict(Exception):
    pass


def receive(db, token, body):
    ticket = lookup(db, token)
    fingerprint = sha(body)
    if ticket["receipt"]:
        if ticket["request_hash"] != fingerprint:
            raise Conflict()
        return status(db, ticket)
    n = int.from_bytes(body[:4], "big")
    check(0 < n <= 4 * MIB and 0 < len(body) - n - 4 <= 128 * MIB, "Invalid length")
    header, archive = json.loads(body[4:4+n]), body[4+n:]
    with tempfile.TemporaryDirectory() as tmp:
        validate(header, archive, Path(tmp) / ticket["theme"])
    receipt = secrets.token_hex(16)
    with db:
        count = db.execute("""UPDATE tickets SET receipt=?,request_hash=?,archive_hash=?,archive=?,community='review'
                              WHERE token=? AND receipt IS NULL""",
                           (receipt, fingerprint, sha(archive), archive, ticket["token"])).rowcount
        if not count:
            raise Conflict()
        for j in header["plugins"]:
            db.execute("INSERT INTO jobs(receipt,pid,version,recipe,state) VALUES(?,?,?,?,'waiting')",
                       (receipt, j["id"], j["version"], json.dumps(j)))
    return status(db, lookup(db, token))


class Handler(BaseHTTPRequestHandler):
    def handle_request(self):
        if self.path != "/v1/submissions":
            return self.send_error(404)
        try:
            auth = self.headers.get("Authorization", "")
            if not re.fullmatch("Bearer " + HASH, auth):
                raise PermissionError()
            token = auth[7:]
            db = self.server.db
            ticket = lookup(db, token)
            if self.command == "POST":
                size = int(self.headers["Content-Length"])
                check(4 < size <= MAX_BODY and not self.headers.get("Transfer-Encoding") and
                      self.headers.get_content_type() == "application/vnd.nova.submission", "Invalid request")
                body = self.rfile.read(size)
                check(len(body) == size, "Short request")
                result = receive(db, token, body)
            elif not ticket["receipt"]:
                return self.send_error(404)
            else:
                result = status(db, ticket)
            data = gallery.encode(result)
        except PermissionError:
            return self.send_error(401)
        except Conflict:
            return self.send_error(409)
        except sqlite3.Error:
            return self.send_error(503)
        except Exception:
            return self.send_error(400)
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_POST = do_GET = handle_request


class Server(HTTPServer):
    def get_request(self):
        sock, address = super().get_request()
        sock.settimeout(30)
        return sock, address


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("database", type=Path)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("invite").add_argument("theme")
    commands.add_parser("serve").add_argument("--port", type=int, default=8765)
    args = parser.parse_args()
    database = connect(args.database)
    if args.command == "invite":
        print(issue(database, args.theme))
    else:
        with Server(("127.0.0.1", args.port), Handler) as service:
            service.db = database
            service.serve_forever()
