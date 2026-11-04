"""
containment_audit.py -- what failure containment did the tested deployments have?

The manuscript limits its claims to deployments without failure containment. This script
records the basis for that limit, so the scope statement is measured and not assumed. It
searches the source and configuration that the Docker Compose deployments actually run, at
the pinned benchmark commit, for circuit breakers, bulkheads, service meshes and retries,
and reads the client timeouts from the configuration.

A keyword search shows that a mechanism is not named in those files. It cannot prove that no
library provides equivalent behaviour by default. The retry hits are listed one per line in
the output so that each can be read.

Kubernetes and Knative manifests and vendored dependencies are left out, because the
campaign deployed neither Kubernetes nor Knative and the vendored code is not configured
by the application.

DeathStarBench is not part of this repository, so this script needs the checkout at
<repo parent>/DeathStarBench (see README). Its outputs are committed, and paper/build_numbers.py
reads those, so the paper builds without the checkout.

Outputs: analysis/final/containment_audit.csv       (one row per mechanism and application)
         analysis/final/containment_audit_hits.csv  (every matching line)

Run: python analysis/final/containment_audit.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess

import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DSB = os.path.join(os.path.dirname(REPO), "DeathStarBench")
OUT_DIR = os.path.join(REPO, "analysis", "final")
EXPECTED_COMMIT = "6ecb097"

# The paths each deployment runs from, relative to the DeathStarBench checkout.
PATHS = {
    "socialnetwork": ["socialNetwork/src", "socialNetwork/config",
                      "socialNetwork/nginx-web-server/conf",
                      "socialNetwork/nginx-web-server/lua-scripts",
                      "socialNetwork/docker/openresty-thrift/lua-thrift",
                      "socialNetwork/docker-compose.yml",
                      "socialNetwork/docker-compose.override.yml"],
    "hotelreservation": ["hotelReservation/cmd", "hotelReservation/services",
                         "hotelReservation/dialer", "hotelReservation/registry",
                         "hotelReservation/tracing", "hotelReservation/tune",
                         "hotelReservation/docker-compose.yml",
                         "hotelReservation/docker-compose.override.yml"],
}
SUFFIXES = (".h", ".cpp", ".hpp", ".go", ".lua", ".conf", ".json", ".yml", ".yaml", ".thrift")
MECHANISMS = {
    "circuit_breaker": r"circuit.?break|hystrix|resilience4j|gobreaker",
    "bulkhead": r"bulkhead",
    "service_mesh": r"\bistio\b|\benvoy\b|\blinkerd\b",
    "retry": r"\bretry|\bretries|\bretrying|backoff|back-off",
    "call_deadline": r"context\.WithTimeout|context\.WithDeadline|grpc\.WithTimeout",
}


def files_under(rel):
    full = os.path.join(DSB, rel)
    if os.path.isfile(full):
        yield full
    for root, dirs, names in os.walk(full):
        dirs[:] = [d for d in dirs if d not in ("vendor", "node_modules", "third_party")]
        for n in names:
            if n.endswith(SUFFIXES):
                yield os.path.join(root, n)


def main() -> int:
    commit = subprocess.run(["git", "rev-parse", "--short=7", "HEAD"], cwd=DSB,
                            capture_output=True, text=True, check=True).stdout.strip()
    if commit != EXPECTED_COMMIT:
        print("DeathStarBench is at %s, expected %s" % (commit, EXPECTED_COMMIT))
        return 1

    rows, hits = [], []
    for app, rels in PATHS.items():
        paths = sorted({p for rel in rels for p in files_under(rel)})
        for mech, rx in MECHANISMS.items():
            n = 0
            for path in paths:
                with open(path, encoding="utf-8", errors="replace") as fh:
                    for i, line in enumerate(fh, 1):
                        if re.search(rx, line, re.I):
                            n += 1
                            hits.append({"app": app, "mechanism": mech,
                                         "file": os.path.relpath(path, DSB).replace("\\", "/"),
                                         "line": i, "text": line.strip()[:160]})
            rows.append({"app": app, "mechanism": mech, "pattern": rx,
                         "files_searched": len(paths), "matching_lines": n, "commit": commit})

    # Client timeouts, read from the configuration the Social Network services load, and
    # from the default of the Lua Thrift client pool the gateway uses.
    cfg = json.load(open(os.path.join(DSB, "socialNetwork", "config", "service-config.json"),
                         encoding="utf-8"))
    timeouts = sorted({v["timeout_ms"] for v in cfg.values()
                       if isinstance(v, dict) and "timeout_ms" in v})
    pool = open(os.path.join(DSB, "socialNetwork", "docker", "openresty-thrift", "lua-thrift",
                             "GenericObjectPool.lua"), encoding="utf-8").read()
    gw = int(re.search(r"timeout\s*=\s*(\d+)", pool).group(1))
    rows.append({"app": "socialnetwork", "mechanism": "service_client_timeout_ms",
                 "pattern": "distinct timeout_ms in config/service-config.json",
                 "files_searched": 1, "matching_lines": ";".join(map(str, timeouts)),
                 "commit": commit})
    rows.append({"app": "socialnetwork", "mechanism": "gateway_client_timeout_ms",
                 "pattern": "default timeout in lua-thrift/GenericObjectPool.lua",
                 "files_searched": 1, "matching_lines": gw, "commit": commit})

    pd.DataFrame(rows).to_csv(os.path.join(OUT_DIR, "containment_audit.csv"), index=False)
    pd.DataFrame(hits).to_csv(os.path.join(OUT_DIR, "containment_audit_hits.csv"), index=False)
    print(pd.DataFrame(rows)[["app", "mechanism", "files_searched",
                              "matching_lines"]].to_string(index=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
