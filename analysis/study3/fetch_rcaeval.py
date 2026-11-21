"""
fetch_rcaeval.py -- download and verify the RCAEval RE2 trace datasets used by Study 3.

Downloads RE2-OB.zip and RE2-TT.zip from Zenodo record 14590730, checks each against the
checksum Zenodo publishes, unpacks them under data/external/rcaeval/, and writes
data/external/rcaeval/CHECKSUMS.txt. A file that fails its checksum is deleted from the
download folder and the script exits non-zero.

Run: python analysis/study3/fetch_rcaeval.py
"""
from __future__ import annotations

import hashlib
import os
import sys
import zipfile

import requests

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DEST = os.path.join(REPO, "data", "external", "rcaeval")
RECORD = "https://zenodo.org/api/records/14590730"
WANT = ("RE2-OB.zip", "RE2-TT.zip")


def main() -> int:
    os.makedirs(DEST, exist_ok=True)
    files = {f["key"]: f for f in requests.get(RECORD, timeout=60).json()["files"]}
    lines = ["# RCAEval RE2, Zenodo 10.5281/zenodo.14590730, verified by analysis/study3/fetch_rcaeval.py"]
    for name in WANT:
        meta = files[name]
        algo, want = meta["checksum"].split(":", 1)
        path = os.path.join(DEST, name)
        if not (os.path.exists(path) and os.path.getsize(path) == meta["size"]):
            with requests.get(meta["links"]["self"], stream=True, timeout=120) as r:
                r.raise_for_status()
                with open(path, "wb") as fh:
                    for chunk in r.iter_content(1 << 20):
                        fh.write(chunk)
        h = hashlib.new(algo)
        sha = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
                sha.update(chunk)
        if h.hexdigest() != want:
            os.remove(path)
            print("CHECKSUM MISMATCH for %s; file removed" % name)
            return 1
        lines.append("%s  %s:%s  sha256:%s  %d bytes" % (name, algo, want, sha.hexdigest(),
                                                         meta["size"]))
        print("verified", name, flush=True)
        with zipfile.ZipFile(path) as z:
            z.extractall(os.path.join(DEST, name[:-4]))
        print("unpacked", name, flush=True)
    with open(os.path.join(DEST, "CHECKSUMS.txt"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
