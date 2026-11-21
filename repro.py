"""
repro.py -- one-command reproduction, the cross-platform twin of the Makefile.

    python repro.py all        tests, pilot, power, manifest, Study 3 (if its data is present), paper
    python repro.py <target>   one of: tests paper pilot power study3-data study3 manifest

Every target regenerates its outputs from logged data with fixed seeds. Only the Study 2
campaign itself needs Docker, and it is not run from here.
"""
from __future__ import annotations

import os
import subprocess
import sys

PY = sys.executable
HERE = os.path.dirname(os.path.abspath(__file__))
TARGETS = {
    "tests": [[PY, "-m", "pytest", "-q", "-m", "not integration", "tests/test_attribution.py",
               "tests/test_v4_runner_parts.py", "tests/test_study3_pipeline.py"]],
    "paper": [[PY, "paper/build_all.py"]],
    "pilot": [[PY, "analysis/pilot_v4/pilot_v4.py"]],
    "power": [[PY, "analysis/v4/power_analysis.py"]],
    "study3-data": [[PY, "analysis/study3/fetch_rcaeval.py"]],
    "study3": [[PY, "analysis/study3/study3_rcaeval.py"],
               [PY, "analysis/study3/study3_rcaeval.py", "--sensitivity", "q50"],
               [PY, "analysis/study3/study3_rcaeval.py", "--sensitivity", "w120"],
               [PY, "analysis/study3/check_duplicate.py"],
               [PY, "analysis/study3/diagnose_orphans.py"]],
    "manifest": [[PY, "tools/v4/make_manifest.py"]],
}
ALL = ["tests", "pilot", "power", "manifest", "study3", "paper"]


def run(target: str) -> int:
    if target == "study3" and not os.path.isdir(os.path.join(HERE, "data", "external", "rcaeval",
                                                             "RE2-OB")):
        print("study3: RCAEval data absent; run `python repro.py study3-data` first")
        return 1
    for cmd in TARGETS[target]:
        print("\n=== %s: %s" % (target, " ".join(cmd[1:])), flush=True)
        if subprocess.run(cmd, cwd=HERE).returncode != 0:
            print("FAILED: %s" % target)
            return 1
    return 0


def main() -> int:
    targets = sys.argv[1:] or ["all"]
    for t in targets:
        for step in (ALL if t == "all" else [t]):
            if step not in TARGETS:
                print("unknown target %s; choose from %s" % (step, ", ".join(TARGETS)))
                return 2
            if run(step) != 0:
                return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
