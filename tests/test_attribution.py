"""Unit tests for measurement/attribution.py on small hand-built traces.

These traces are synthetic by design: they are unit-test fixtures with known answers, not
measurements, and nothing here enters any analysis.
"""
from measurement.attribution import (
    Span, decompose, roles, rank_of, scores, topk_credit, window_stats, _union_length,
)


def S(sid, parent, svc, op, start, dur, kind=None):
    return Span("t1", sid, parent, svc, op, start, dur, kind)


def test_union_length_merges_overlaps_and_clips():
    assert _union_length([(0, 10), (5, 15), (20, 25)], 0, 30) == 20
    assert _union_length([(0, 10), (5, 15)], 2, 12) == 10
    assert _union_length([], 0, 10) == 0


def test_roles_from_kind_tags_suffixes_and_structure():
    spans = [S("a", None, "gw", "GET /", 0, 100),               # root, no tag -> entry
             S("b", "a", "gw", "call_x_client", 10, 50),        # suffix -> exit
             S("c", "b", "x", "call_x_server", 20, 30),         # suffix -> entry
             S("d", "c", "x", "db.query", 25, 5, "client"),     # tag -> exit
             S("e", "c", "x", "parse", 30, 2)]                  # same service -> internal
    r = roles(spans)
    assert r == {"a": "entry", "b": "exit", "c": "entry", "d": "exit", "e": "internal"}


def test_self_time_excludes_calls_and_dependency_time_but_keeps_internal_work():
    # gw handles 0..100 and calls x over 10..60; x handles 20..50, calls a database 25..30
    # and does internal work 30..32 (which stays inside x's self time).
    spans = [S("a", None, "gw", "GET /", 0, 100),
             S("b", "a", "gw", "call_x_client", 10, 50),
             S("c", "b", "x", "call_x_server", 20, 30),
             S("d", "c", "x", "db", 25, 5, "client"),
             S("e", "c", "x", "parse", 30, 2)]
    d = decompose([spans])
    entry = {svc: (inc, slf) for _, svc, inc, slf, _ in d.entry}
    assert entry["gw"] == (100, 50)        # 100 minus the 50 spent in the call to x
    assert entry["x"] == (30, 25)          # 30 minus the 5 spent in the database
    assert d.edges == [("t1", "gw", "x", 20.0)]   # client 50 minus server 30
    assert d.roots[0][1] == 100 and d.roots[0][2] == frozenset({"gw", "x"})


def test_parallel_calls_are_counted_once():
    spans = [S("a", None, "gw", "GET /", 0, 100, "server"),
             S("b", "a", "gw", "c1", 10, 40, "client"),
             S("c", "a", "gw", "c2", 20, 40, "client")]
    d = decompose([spans])
    assert d.entry[0][3] == 50             # union of 10..50 and 20..60 is 50


def test_remote_call_without_client_span_is_boundary():
    spans = [S("a", None, "gw", "GET /", 0, 100, "server"),
             S("c", "a", "x", "handle", 10, 30, "server")]
    d = decompose([spans])
    entry = {svc: slf for _, svc, _, slf, _ in d.entry}
    assert entry["gw"] == 70 and entry["x"] == 30
    assert d.edges == []                   # no client span, so no edge time


def _window(delay_on=None, cpu_on=None, delay=0.0, cpu=0.0):
    """One trace gw -> x -> y; a network delay on x's interface lengthens the calls that
    leave x (x -> y request, and x's reply to gw); a CPU fault lengthens x's own work."""
    xd = delay if delay_on == "x" else 0.0
    xc = cpu if cpu_on == "x" else 0.0
    y_srv = 10.0
    x_call = y_srv + 2 + xd                # request from x to y leaves x's interface
    x_srv = 5 + xc + x_call
    gw_call = x_srv + 2 + xd               # x's reply to gw leaves x's interface
    spans = [S("a", None, "gw", "GET /", 0, gw_call + 3, "server"),
             S("b", "a", "gw", "x", 1, gw_call, "client"),
             S("c", "b", "x", "x", 2, x_srv, "server"),
             S("d", "c", "x", "y", 3 + 5 + xc, x_call, "client"),
             S("e", "d", "y", "y", 4 + 5 + xc, y_srv, "server")]
    return window_stats(decompose([spans]), q=50)


def test_decomposed_scores_locate_network_and_cpu_faults_at_the_faulty_service():
    normal = _window()
    for fault in ({"delay_on": "x", "delay": 50.0}, {"cpu_on": "x", "cpu": 40.0}):
        anomalous = _window(**fault)
        sc = scores(normal, anomalous, ["x", "y"], "decomposed")
        assert max(sc, key=sc.get) == "x"
        assert topk_credit(sc, "x", 1) == 1.0
    # Inclusive attribution blames x for a delay that also lengthens gw's span, and the
    # end-to-end view cannot tell x from y at all: every service gets the same score.
    anomalous = _window(delay_on="x", delay=50.0)
    e2e = scores(normal, anomalous, ["x", "y"], "end_to_end")
    assert e2e["x"] == e2e["y"] and topk_credit(e2e, "x", 1) == 0.5


def test_decomposed_scores_a_delayed_leaf_above_its_caller():
    # u calls leaf X and another leaf v, and gw calls u. A delay on X's interface lengthens
    # only X's replies to u, so only the edge u -> X grows. X touches one edge and u three.
    def win(d):
        spans = [S("a", None, "gw", "GET /", 0, 200, "server"),
                 S("b", "a", "gw", "u", 1, 150 + d, "client"),
                 S("c", "b", "u", "u", 2, 140 + d, "server"),
                 S("d", "c", "u", "X", 3, 20 + d, "client"),
                 S("e", "d", "X", "X", 4, 10, "server"),
                 S("f", "c", "u", "v", 60 + d, 20, "client"),
                 S("g", "f", "v", "v", 61 + d, 10, "server")]
        return window_stats(decompose([spans]), q=50)
    sc = scores(win(0.0), win(50.0), ["u", "X", "v"], "decomposed")
    assert max(sc, key=sc.get) == "X" and sc["X"] > sc["u"] > sc["v"]


def test_topk_credit_and_rank_handle_ties():
    sc = {"a": 3.0, "b": 1.0, "c": 1.0, "d": 0.0}
    assert topk_credit(sc, "a", 1) == 1.0
    assert topk_credit(sc, "b", 1) == 0.0
    assert topk_credit(sc, "b", 2) == 0.5
    assert topk_credit(sc, "b", 3) == 1.0
    assert rank_of(sc, "b") == 2.5 and rank_of(sc, "a") == 1.0
    flat = {k: 0.0 for k in "abcd"}
    assert topk_credit(flat, "a", 1) == 0.25
