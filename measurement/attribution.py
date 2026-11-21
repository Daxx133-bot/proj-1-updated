"""
attribution.py -- decompose distributed traces into exclusive service time and edge time,
and rank services as the likely location of a fault (study v4).

WHY THIS EXISTS
---------------
Study 1 attributed latency in two ways, and both are wrong for fault localisation:

  * end-to-end: every service on a trace is charged the trace's root-span latency, so all
    services on a slow path look equally slow (the pitfall reported in Study 1);
  * inclusive own-span: a service is charged its own server span, but a server span lasts
    until every call it makes has returned, so a slow callee or a slow network makes the
    caller look slow too.

This module separates the two parts of a server span's duration:

  self time   the part of an entry (server) span not covered by the calls the service makes,
              i.e. the time the service spends in its own code;
  edge time   for one call, the client span's duration minus the callee's server span,
              i.e. the time spent on the network and in queues between the two services.

A CPU or memory fault in a service should raise its self time. A network fault on a
service's interface should raise the edge time of the calls that cross that interface. A
service is then ranked by its self-time change plus the mean change of its incident edges.

SPAN ROLES
----------
Instrumentations label spans differently, so roles are assigned by one rule everywhere:

  1. a `span.kind` tag, when present (server, client, internal, producer, consumer);
  2. otherwise the operation-name suffix `_server` / `_client` (Social Network, Thrift);
  3. otherwise structure: a span whose parent is missing or in another service is an entry;
     a span with a child in another service is an exit; anything else is internal.

An ENTRY span starts a service's handling of a request. An EXIT span is an outgoing call.
Self time of an entry span E = duration(E) minus the union of the intervals of its
"boundary" spans: the exit spans reached from E through spans of the same service, and any
entry span of another service hanging directly under such a span (a call recorded without
a client span). Exit spans with no traced child (calls to an untraced database) count as
boundary too, so dependency time is never charged to the service as self time.

Every function here is pure and works on plain records, so the same code serves the
Study 1 pilot (Jaeger JSON), the RCAEval replication (CSV/Parquet) and Study 2.
"""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from typing import Iterable

import numpy as np

SERVER_KINDS = {"server", "consumer"}
CLIENT_KINDS = {"client", "producer"}


@dataclass
class Span:
    trace_id: str
    span_id: str
    parent_id: str | None
    service: str
    operation: str
    start: float          # any time unit, consistent within a trace
    duration: float       # same unit as start
    kind_tag: str | None = None
    error: bool = False


@dataclass
class Decomposed:
    """Per-span results for one window of traces."""
    entry: list = field(default_factory=list)   # (trace, service, inclusive, self, error)
    edges: list = field(default_factory=list)   # (trace, caller, callee, edge_time)
    roots: list = field(default_factory=list)   # (trace, root_duration, services_on_trace, error)


def _union_length(intervals: list[tuple[float, float]], lo: float, hi: float) -> float:
    """Length of the union of intervals clipped to [lo, hi]."""
    clipped = sorted((max(a, lo), min(b, hi)) for a, b in intervals if min(b, hi) > max(a, lo))
    total, cur_a, cur_b = 0.0, None, None
    for a, b in clipped:
        if cur_b is None or a > cur_b:
            if cur_b is not None:
                total += cur_b - cur_a
            cur_a, cur_b = a, b
        else:
            cur_b = max(cur_b, b)
    if cur_b is not None:
        total += cur_b - cur_a
    return total


def roles(spans: list[Span]) -> dict[str, str]:
    """Role of every span in one trace: 'entry', 'exit' or 'internal'."""
    by_id = {s.span_id: s for s in spans}
    remote_child = defaultdict(bool)
    for s in spans:
        p = by_id.get(s.parent_id) if s.parent_id else None
        if p is not None and p.service != s.service:
            remote_child[p.span_id] = True
    out = {}
    for s in spans:
        k = (s.kind_tag or "").lower()
        if k in SERVER_KINDS:
            out[s.span_id] = "entry"
        elif k in CLIENT_KINDS:
            out[s.span_id] = "exit"
        elif s.operation.endswith("_server"):
            out[s.span_id] = "entry"
        elif s.operation.endswith("_client"):
            out[s.span_id] = "exit"
        else:
            p = by_id.get(s.parent_id) if s.parent_id else None
            if p is None or p.service != s.service:
                out[s.span_id] = "entry"
            elif remote_child[s.span_id]:
                out[s.span_id] = "exit"
            else:
                out[s.span_id] = "internal"
    return out


def decompose_trace(spans: list[Span], out: Decomposed) -> None:
    """Append the entry, edge and root records of one trace to `out`."""
    if not spans:
        return
    by_id = {s.span_id: s for s in spans}
    children = defaultdict(list)
    for s in spans:
        if s.parent_id and s.parent_id in by_id:
            children[s.parent_id].append(s)
    role = roles(spans)
    tid = spans[0].trace_id

    roots = [s for s in spans if not s.parent_id or s.parent_id not in by_id]
    if roots:
        r = max(roots, key=lambda s: s.duration)
        out.roots.append((tid, r.duration, frozenset(s.service for s in spans),
                          any(s.error for s in roots)))

    for e in spans:
        if role[e.span_id] != "entry":
            continue
        # Walk down through spans of the same service that are not exits; collect the
        # boundary spans whose time belongs to someone else.
        boundary, stack = [], list(children[e.span_id])
        while stack:
            c = stack.pop()
            if c.service != e.service:
                boundary.append(c)                 # remote call recorded without client span
            elif role[c.span_id] == "exit":
                boundary.append(c)                 # outgoing call, network and callee time
            elif role[c.span_id] == "entry":
                boundary.append(c)                 # nested entry of the same service
            else:
                stack.extend(children[c.span_id])  # internal work of the same service
        covered = _union_length([(b.start, b.start + b.duration) for b in boundary],
                                e.start, e.start + e.duration)
        out.entry.append((tid, e.service, e.duration, max(e.duration - covered, 0.0), e.error))

    for c in spans:
        if role[c.span_id] != "exit":
            continue
        remote = [k for k in children[c.span_id] if k.service != c.service]
        if remote:
            r = max(remote, key=lambda k: k.duration)
            out.edges.append((tid, c.service, r.service, max(c.duration - r.duration, 0.0)))


def decompose(traces: Iterable[list[Span]]) -> Decomposed:
    out = Decomposed()
    for spans in traces:
        decompose_trace(spans, out)
    return out


def _p(values, q):
    return float(np.percentile(values, q)) if len(values) else float("nan")


def window_stats(d: Decomposed, q: float = 95.0) -> dict:
    """Per-service and per-edge percentile summaries of one window."""
    incl, self_t = defaultdict(list), defaultdict(list)
    for _, svc, inc, slf, _ in d.entry:
        incl[svc].append(inc)
        self_t[svc].append(slf)
    edge = defaultdict(list)
    for _, u, v, t in d.edges:
        edge[(u, v)].append(t)
    e2e = defaultdict(list)
    for _, dur, svcs, _ in d.roots:
        for s in svcs:
            e2e[s].append(dur)
    return {
        "inclusive": {s: _p(v, q) for s, v in incl.items()},
        "self": {s: _p(v, q) for s, v in self_t.items()},
        "edge": {k: _p(v, q) for k, v in edge.items()},
        "end_to_end": {s: _p(v, q) for s, v in e2e.items()},
        "n_entry": {s: len(v) for s, v in incl.items()},
        "n_edge": {k: len(v) for k, v in edge.items()},
    }


def _delta(a, b):
    """Increase from b (normal) to a (anomalous); 0 when either side has no data."""
    if a is None or b is None or a != a or b != b:
        return 0.0
    return max(a - b, 0.0)


METHODS = ("end_to_end", "inclusive", "decomposed")


def scores(normal: dict, anomalous: dict, candidates: Iterable[str], method: str) -> dict:
    """Fault-location score of each candidate service; larger means more suspect.

    end_to_end  increase in p95 of root latency over traces that touch the service
    inclusive   increase in p95 of the service's own entry spans
    decomposed  increase in p95 self time, plus sum(edge increases) / sqrt(number of edges)
                over the edges incident to the service that carry data in both windows

    The edge term is the square root of the variance a fault at the service would explain.
    A network fault on a service's interface should lengthen every call crossing it by about
    the same amount D. Fitting that pattern by least squares to the observed increases on the
    incident edges I_s gives D = mean(increase) and explains (sum of increases)^2 / |I_s|.
    The faulty service explains the most because it touches every lengthened edge: the mean
    alone would tie it with a leaf callee, and the sum alone with a caller of a leaf.
    """
    out = {}
    for s in candidates:
        if method == "end_to_end":
            out[s] = _delta(anomalous["end_to_end"].get(s), normal["end_to_end"].get(s))
        elif method == "inclusive":
            out[s] = _delta(anomalous["inclusive"].get(s), normal["inclusive"].get(s))
        elif method == "decomposed":
            d_self = _delta(anomalous["self"].get(s), normal["self"].get(s))
            inc = [_delta(anomalous["edge"][k], normal["edge"][k])
                   for k in anomalous["edge"] if s in k and k in normal["edge"]]
            out[s] = d_self + (float(np.sum(inc)) / np.sqrt(len(inc)) if inc else 0.0)
        else:
            raise ValueError(method)
    return out


def topk_credit(score: dict, truth: str, k: int = 1) -> float:
    """Expected top-k hit under uniform random tie-breaking.

    The true service earns full credit when every service tied with it fits in the top k,
    partial credit when its tie group straddles position k, and none otherwise. A method
    that gives every service the same score therefore earns k / n, not 1.
    """
    if truth not in score:
        return 0.0
    t = score[truth]
    above = sum(1 for v in score.values() if v > t)
    tied = sum(1 for v in score.values() if v == t)
    slots = k - above
    if slots <= 0:
        return 0.0
    return min(slots, tied) / tied


def rank_of(score: dict, truth: str) -> float:
    """Mean rank (1 = most suspect) of the true service, ties sharing their mean position."""
    if truth not in score:
        return float("nan")
    t = score[truth]
    above = sum(1 for v in score.values() if v > t)
    tied = sum(1 for v in score.values() if v == t)
    return above + (tied + 1) / 2.0


# ── adapters ──────────────────────────────────────────────────────────────────────────

def from_jaeger(trace: dict) -> list[Span]:
    """Spans of one trace in Jaeger's JSON API format (Study 1, persisted windows)."""
    pmap = {k: v.get("serviceName", "") for k, v in (trace.get("processes") or {}).items()}
    out = []
    for s in trace.get("spans", []):
        parent = next((r["spanID"] for r in s.get("references", [])
                       if r.get("refType") == "CHILD_OF"), None)
        tags = {t.get("key"): t.get("value") for t in s.get("tags", [])}
        code = tags.get("http.status_code")
        try:
            bad_code = code is not None and int(code) >= 500
        except (TypeError, ValueError):
            bad_code = False
        out.append(Span(trace["traceID"], s["spanID"], parent, pmap.get(s["processID"], ""),
                        s.get("operationName", ""), float(s["startTime"]),
                        float(s["duration"]), tags.get("span.kind"),
                        tags.get("error") in (True, "true", "True") or bad_code))
    return out
