"""
stationarity.py -- the Study 2 baseline-stationarity gate (preregistration_v4/study2_campaign.md §4).

Study 1 took its baseline over the first 60 s after the load started, ramp-up included, and
never checked that the system had settled (Deviation 13); the pilot found latency trends in
70 of 180 baselines. Study 2 discards a warm-up and then requires the last 60 s of warm-up to
be stationary before the baseline starts. The gate reads the client-side request log, so it
does not depend on trace storage.

A window passes when, between its two halves,
  * the p95 latencies are within a factor RATIO of each other,
  * the request counts are within a factor RATIO of each other, and
  * Kendall's tau between request start time and latency is not significant at P_TREND.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
from scipy import stats

RATIO = 1.25
P_TREND = 0.01
MIN_REQUESTS = 40


@dataclass
class GateResult:
    passed: bool
    p95_ratio: float
    count_ratio: float
    kendall_tau: float
    kendall_p: float
    requests: int
    reason: str


def gate(start_s, latency_ms, window_start_s, window_end_s) -> GateResult:
    """Check one window of successful client requests (start time in s, latency in ms)."""
    t = np.asarray(start_s, dtype=float)
    y = np.asarray(latency_ms, dtype=float)
    keep = (t >= window_start_s) & (t < window_end_s)
    t, y = t[keep], y[keep]
    if len(t) < MIN_REQUESTS:
        return GateResult(False, np.nan, np.nan, np.nan, np.nan, len(t),
                          "fewer than %d requests" % MIN_REQUESTS)
    mid = (window_start_s + window_end_s) / 2
    a, b = y[t < mid], y[t >= mid]
    if len(a) == 0 or len(b) == 0:
        return GateResult(False, np.nan, np.nan, np.nan, np.nan, len(t), "an empty half")
    p95r = float(np.percentile(a, 95) / np.percentile(b, 95))
    cntr = len(a) / len(b)
    tau, p = stats.kendalltau(t, y)
    reasons = []
    if not (1 / RATIO <= p95r <= RATIO):
        reasons.append("p95 ratio %.2f" % p95r)
    if not (1 / RATIO <= cntr <= RATIO):
        reasons.append("request-count ratio %.2f" % cntr)
    if p < P_TREND:
        reasons.append("latency trend (tau %.3f, p %.2g)" % (tau, p))
    return GateResult(not reasons, p95r, cntr, float(tau), float(p), len(t),
                      "; ".join(reasons) or "stationary")
