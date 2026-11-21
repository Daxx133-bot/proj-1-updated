"""
netem_verify.py -- verify network-fault installation and removal directly (Study 2 §4).

In Study 1 the runner inferred that a netem rule was gone from the exit of the Pumba process.
That inference failed once, a rule outlived its run, and ten later runs were contaminated
(Deviation 4). Study 2 reads the target's queueing discipline itself, with `tc qdisc show`
run inside the target container's network namespace, before injection, during the fault and
after removal, and stores the raw output in the run record.

`check()` runs the command; `classify()` and `expectation_met()` are pure, so the parsing is
unit-tested on recorded outputs.
"""
from __future__ import annotations

import re
import subprocess

# Pinned at lock by digest, e.g. ghcr.io/alexei-led/pumba-alpine-nettools@sha256:...
NETTOOLS_IMAGE = "ghcr.io/alexei-led/pumba-alpine-nettools:latest"


def check(container: str, device: str = "eth0", image: str = NETTOOLS_IMAGE,
          docker: str = "docker") -> str:
    """Raw `tc qdisc show dev <device>` output from inside the container's network namespace."""
    r = subprocess.run([docker, "run", "--rm", "--network", f"container:{container}", image,
                        "tc", "qdisc", "show", "dev", device],
                       capture_output=True, text=True, timeout=60)
    if r.returncode != 0:
        raise RuntimeError("tc failed (%d): %s" % (r.returncode, r.stderr.strip()))
    return r.stdout


def classify(tc_output: str) -> dict:
    """Parse the netem parameters, if any, from `tc qdisc show` output."""
    line = next((ln for ln in tc_output.splitlines() if " netem " in f" {ln} "), None)
    if line is None:
        return {"netem": False}
    out = {"netem": True, "raw": line.strip()}
    m = re.search(r"delay ([\d.]+)(us|ms|s)(?:\s+([\d.]+)(us|ms|s))?", line)
    if m:
        scale = {"us": 1e-3, "ms": 1.0, "s": 1e3}
        out["delay_ms"] = float(m.group(1)) * scale[m.group(2)]
        if m.group(3):
            out["jitter_ms"] = float(m.group(3)) * scale[m.group(4)]
    m = re.search(r"loss ([\d.]+)%", line)
    if m:
        out["loss_pct"] = float(m.group(1))
    m = re.search(r"rate ([\d.]+)([KMG]?)bit", line)
    if m:
        out["rate_kbit"] = float(m.group(1)) * {"": 1e-3, "K": 1, "M": 1e3, "G": 1e6}[m.group(2)]
    return out


def expectation_met(parsed: dict, fault: str, params: dict | None = None,
                    tolerance: float = 0.05) -> bool:
    """Does the parsed qdisc match the phase? fault='none' means no netem may be present."""
    if fault == "none":
        return not parsed["netem"]
    if not parsed["netem"]:
        return False
    params = params or {}

    def close(key, want):
        return key in parsed and abs(parsed[key] - want) <= tolerance * max(want, 1e-9)

    if fault == "delay":
        return close("delay_ms", params.get("delay_ms", 500)) and (
            "jitter_ms" not in params or close("jitter_ms", params["jitter_ms"]))
    if fault == "loss":
        return close("loss_pct", params.get("loss_pct", 20))
    if fault == "bandwidth":
        return close("rate_kbit", params.get("rate_kbit", 256))
    raise ValueError("not a network fault: %s" % fault)
