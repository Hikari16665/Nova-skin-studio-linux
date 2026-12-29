# SPDX-License-Identifier: GPL-3.0-only
"""Fetch the small, pinned subset of Nova and the two header-only dependencies."""
import hashlib
import sys
from pathlib import Path
from urllib.request import urlopen
from concurrent.futures import ThreadPoolExecutor

RAW = "https://raw.githubusercontent.com/"
NOVA = "nova-ime/nova-macos/d808dbcbd71684c85a46ab9ffbe53f52abd691b1/"
OTHER = {"nlohmann/json.hpp": "nlohmann/json/v3.12.0/single_include/nlohmann/json.hpp",
         "json-MIT.txt": "nlohmann/json/v3.12.0/LICENSE.MIT",
         "picosha2.h": "okdshin/PicoSHA2/v1.0.1/picosha2.h"}


def fetch(line):
    digest, name = line.split()
    path = Path(sys.argv[1]) / name
    if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == digest:
        return
    print("下载", name, flush=True)
    url = RAW + OTHER.get(name, NOVA + name)
    with urlopen(url, timeout=45) as stream:
        data = stream.read(2 << 20)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"SHA-256 不匹配 {url}")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)


if __name__ == "__main__":
    with ThreadPoolExecutor(4) as pool:
        list(pool.map(fetch, Path(__file__).with_name("deps.sha256").read_text().splitlines()))
