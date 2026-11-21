"""Unit tests for the Study 2 stationarity gate and netem verification.

The request logs below are synthetic unit-test fixtures with known answers (allowed in unit
tests only); the tc outputs are written in the format iproute2 prints.
"""
import numpy as np

from measurement.netem_verify import classify, expectation_met
from measurement.stationarity import gate


def test_gate_passes_a_flat_window_and_fails_ramps():
    rng = np.random.default_rng(7)
    t = np.sort(rng.uniform(0, 60, 1500))
    flat = rng.lognormal(3.0, 0.3, t.size)
    assert gate(t, flat, 0, 60).passed
    ramp_latency = flat * (1 + t / 30)                    # latency doubles across the window
    r = gate(t, ramp_latency, 0, 60)
    assert not r.passed and "trend" in r.reason
    sparse_first = np.concatenate([np.sort(rng.uniform(0, 30, 300)),
                                   np.sort(rng.uniform(30, 60, 900))])
    r = gate(sparse_first, rng.lognormal(3.0, 0.3, sparse_first.size), 0, 60)
    assert not r.passed and "request-count" in r.reason
    assert not gate(t[:10], flat[:10], 0, 60).passed


def test_classify_reads_netem_parameters():
    none = "qdisc noqueue 0: root refcnt 2 \n"
    assert classify(none) == {"netem": False}
    d = classify("qdisc netem 8001: root refcnt 2 limit 1000 delay 500ms  100ms\n")
    assert d["netem"] and d["delay_ms"] == 500 and d["jitter_ms"] == 100
    assert classify("qdisc netem 8002: root refcnt 2 limit 1000 loss 20%\n")["loss_pct"] == 20
    assert classify("qdisc netem 8003: root refcnt 2 limit 1000 rate 256Kbit\n")["rate_kbit"] == 256
    assert classify("qdisc netem 8004: root limit 1000 delay 1.5s\n")["delay_ms"] == 1500


def test_expectations_for_each_phase():
    before = classify("qdisc noqueue 0: root refcnt 2\n")
    during = classify("qdisc netem 8001: root refcnt 2 limit 1000 delay 500ms  100ms\n")
    assert expectation_met(before, "none")
    assert not expectation_met(during, "none")             # a rule left behind fails removal
    assert expectation_met(during, "delay", {"delay_ms": 500, "jitter_ms": 100})
    assert not expectation_met(during, "delay", {"delay_ms": 200})
    assert not expectation_met(before, "delay")
    loss = classify("qdisc netem 1: root loss 20%\n")
    assert expectation_met(loss, "loss", {"loss_pct": 20})
    assert not expectation_met(loss, "bandwidth")
