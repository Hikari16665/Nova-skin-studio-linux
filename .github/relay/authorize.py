"""Run only in the serialized studio-delivery job. Credentials stay off disk."""
import json
import os
import re
import subprocess
import sys
import time
from urllib.parse import parse_qsl, urlencode
from urllib.request import Request, urlopen

REPO = "Violet-Ever86/Nova-skin-studio"
CLIENT = "Ov23liMP3sNT3MlWgRH3"
ENVIRONMENT = "studio-delivery"


def credentials(refresh):
    # Device grants use the public app ID. A refresh token may only be exchanged once.
    payload = urlencode(dict(client_id=CLIENT, grant_type="refresh_token", refresh_token=refresh)).encode()
    request = Request("https://github.com/login/oauth/access_token", data=payload,
                      headers={"Accept": "application/json"})
    with urlopen(request, timeout=30) as response:
        raw = response.read().decode()
        pair = json.loads(raw) if raw.lstrip().startswith("{") else dict(parse_qsl(raw))
    access, replacement = pair["access_token"], pair["refresh_token"]
    if pair.get("scope") != "public_repo" or not all(re.fullmatch(r"[A-Za-z0-9_.-]+", v)
                                                     for v in (access, replacement)):
        raise ValueError("Unexpected grant")
    # Never send any credential through a job output, a Git configuration file or an artifact.
    print(f"::add-mask::{access}", flush=True)
    print(f"::add-mask::{replacement}", flush=True)
    for attempt in range(4):
        result = subprocess.run(["gh", "secret", "set", "STUDIO_RELAY_REFRESH", "--env", ENVIRONMENT,
                                 "--repo", REPO], env=dict(os.environ, GH_TOKEN=access),
                                input=replacement.encode(), capture_output=True)
        if result.returncode == 0:
            return access
        time.sleep(2 ** attempt)
    raise RuntimeError("Environment rotation failed")


def run():
    if (os.environ["GITHUB_REPOSITORY"] != REPO or os.environ["GITHUB_REF"] != "refs/heads/main"
            or os.environ["MODE"] not in ("stage", "publish", "renew")):
        raise ValueError("Invalid context")
    refresh = os.environ.pop("STUDIO_RELAY_REFRESH", "")
    if not refresh:
        sys.exit("Missing STUDIO_RELAY_REFRESH in the protected delivery job.")
    token = credentials(refresh)
    with urlopen(Request("https://api.github.com/user", headers={"Authorization": "Bearer " + token}),
                 timeout=30) as response:
        if json.load(response)["id"] != 183932389 or response.headers.get("X-OAuth-Scopes", "").strip() != "public_repo":
            raise ValueError("Unexpected account or scope")
    print("Verified public_repo, delivery account and protected environment renewal.", flush=True)
    if os.environ["MODE"] == "renew":
        return
    os.environ["GH_TOKEN"] = token
    subprocess.run(["gh", "auth", "setup-git", "--hostname", "github.com"], check=True, capture_output=True)
    os.execv(sys.executable, [sys.executable, "-B", ".github/relay/dispatch.py", "deliver", "--mode", os.environ["MODE"]])


if __name__ == "__main__":
    try:
        run()
    except Exception as error:
        # Response objects, failed commands and raw HTTP errors can contain sensitive data.
        sys.exit(f"Protected delivery authorization failed ({type(error).__name__}). Check the environment grant.")
