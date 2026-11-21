"""Smoke test of analysis/study3 on a synthetic RCAEval-shaped case.

The case below is a unit-test fixture with a known answer, written to a temporary directory;
it is not data and nothing here enters any analysis. It checks that the Study 3 pipeline
reads the RCAEval layout, splits the windows at the injection time, localises a delay with
the decomposed method, and runs or cleanly records the two vendored baselines.
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(HERE), "analysis", "study3"))
import study3_rcaeval as s3  # noqa: E402


def _case(tmp_path, delay_us=200_000):
    rows, t0, inject_s = [], 1_700_000_000_000_000, 1_700_000_100
    rng = np.random.default_rng(1)
    for i in range(240):
        start = t0 + i * 1_000_000                       # one trace per second, in microseconds
        d = delay_us if start >= inject_s * 1_000_000 else 0
        y = 5_000 + int(rng.integers(0, 500))
        xc = y + 1_000 + d                               # x's call to y leaves x's interface
        xs = 2_000 + xc
        gc = xs + 1_000 + d                              # x's reply to gw leaves it too
        tid = f"t{i}"
        rows += [(tid, "a", "", "gw", "GET", start, gc + 500),
                 (tid, "b", "a", "gw", "gw_x_client", start + 10, gc),
                 (tid, "c", "b", "x", "x_server", start + 20, xs),
                 (tid, "d", "c", "x", "x_y_client", start + 30, xc),
                 (tid, "e", "d", "y", "y_server", start + 40, y)]
    df = pd.DataFrame(rows, columns=["traceID", "spanID", "parentSpanID", "serviceName",
                                     "operationName", "startTime", "duration"])
    df["methodName"] = df.operationName
    d = tmp_path / "RE2-XX" / "x_delay" / "1"
    d.mkdir(parents=True)
    df.to_csv(d / "traces.csv", index=False)
    (d / "inject_time.txt").write_text(str(inject_s))
    return {"system": "RE2-XX", "service": "x", "fault": "delay", "rep": "1", "dir": str(d)}


def test_run_case_localises_a_delay(tmp_path):
    row = s3.run_case((_case(tmp_path), "main"))
    assert row["excluded"] == ""
    assert row["unit_per_second"] == 1e6
    assert row["decomposed_top1"] == 1.0
    assert row["candidates"] == 3
    assert 150 < row["edge_increase_median_ms"] < 250
    for base in ("microrank", "tracerca"):
        assert (row[f"{base}_error"] == "") or row[f"{base}_top1"] != row[f"{base}_top1"]


def test_short_windows_are_excluded(tmp_path):
    case = _case(tmp_path)
    df = pd.read_csv(os.path.join(case["dir"], "traces.csv"))
    df[df.traceID.isin([f"t{i}" for i in range(110)])].to_csv(
        os.path.join(case["dir"], "traces.csv"), index=False)
    row = s3.run_case((case, "main"))
    assert row["excluded"].startswith("fewer than")
