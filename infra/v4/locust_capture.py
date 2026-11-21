"""
locust_capture.py -- client-side request log and seeding for Study 2 locustfiles.

Imported by every Study 2 locustfile. It does two things:

  * seeds Python's `random` from LOCUST_SEED, so a run's request sequence is reproducible
    (the runner sets LOCUST_SEED from the design seed and the run id);
  * writes one CSV row per request (wall-clock start in seconds, request name, latency in ms,
    success flag, exception text) to LOCUST_REQUEST_LOG. These rows are Study 2's
    client-observed outcomes and feed the stationarity gate; they depend neither on traces
    nor on the dependency graph.
"""
from __future__ import annotations

import csv
import os
import random
import threading
import time

from locust import events

random.seed(int(os.environ.get("LOCUST_SEED", "0")))

_PATH = os.environ.get("LOCUST_REQUEST_LOG")
_lock = threading.Lock()
_fh = open(_PATH, "a", newline="", encoding="utf-8") if _PATH else None
_writer = csv.writer(_fh) if _fh else None
if _fh and _fh.tell() == 0:
    _writer.writerow(["start_s", "name", "latency_ms", "success", "exception"])


@events.request.add_listener
def _record(request_type, name, response_time, response_length, exception=None, **kw):
    if _writer is None:
        return
    end = time.time()
    with _lock:
        _writer.writerow(["%.6f" % (end - response_time / 1000.0), "%s %s" % (request_type, name),
                          "%.3f" % response_time, int(exception is None),
                          "" if exception is None else str(exception)[:200]])
        _fh.flush()
