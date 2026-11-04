"""
attribution_direction_replay.py -- POST-HOC REPLAY. NOT PART OF ANY PREREGISTERED FAMILY.
NO TEST IS ADDED TO ANY FAMILY AND NO STORED OUTCOME IS OVERWRITTEN.

Why this exists (Deviation 14)
------------------------------
Review of the manuscript asked for the latency-attribution pitfall and the caller-versus-
callee finding to become the paper's primary contributions. Two gaps had to be closed
before either could carry that weight, and this script closes them from the logged data:

1. The pitfall rested on two pilot runs. The persisted spans make it possible to replay
   the end-to-end attribution on all 180 campaign runs, with the same degradation rule, so
   the two attribution scopes can be compared on the same bytes.

2. "No descendant degraded in 179 of 180 runs" has no stated denominator. A run whose
   faulted service has no descendants cannot show a degraded descendant, and a descendant
   that received no traffic in the fault window is skipped by compute_blast_radius and so
   cannot be flagged either. The claim needs the number of runs and of service pairs that
   could have contradicted it.

The specification below was committed before this script was first run, so the comparison
was fixed before its result was seen. The stored own-scope counts were already known; the
end-to-end counts were not.

Specification
-------------
Unit: a pair (run, other service), for every service of the graph except the faulted one.
Each pair has a relation to the faulted service in the canonical graph: ancestor (caller),
descendant (callee) or unrelated.

Two attribution scopes, computed by the campaign's own functions on the same traces:

  own         compute_latency_percentiles(traces, service=X), compute_error_rate(traces,
              service=X): the rule the campaign used, on the spans X emitted.
  end_to_end  compute_latency_percentiles(traces), compute_error_rate(traces): root-span
              durations and trace-level errors of every trace that touches X. This is the
              behaviour the select_spans docstring records as the original defect.

The degradation rule is unchanged under both scopes: latency_degraded (2.0x and +1.0 ms on
p95), or error rate above baseline + ERROR_RATE_ABS_THRESHOLD (0.05). Only the attribution
differs, so any difference between the scopes comes from attribution. As in
compute_blast_radius, a service with no traces in the fault window is not flagged; it is
counted here as silent, because that is an absence of measurement and not a measurement of
health. A pair is measurable when the service has at least recovery_min_traces traces (the
run record's own value, the minimum the recovery probe requires) in the fault window.

Reported, per application, fault type and relation: pairs, silent pairs, measurable pairs,
pairs flagged under each scope, and which indicator flagged them. Reported from the stored
run records (not the replay): runs able to show the relation, runs among those with none
degraded, pairs and degraded pairs. All of it is descriptive. No p-value is computed.

Validation, as in sn_server_only_replay.py: the own-scope replay of the 70 Hotel Reservation
runs must reproduce their stored ancestor, descendant and unrelated counts exactly, or this
script writes nothing and exits 1. The Social Network agreement is reported as a control.
The persisted windows are the union of per-service Jaeger queries, so a replay cannot be
exact at the metric level; live_query there emulates the 500-trace query limit.

Inputs : data/campaign/runs/*.json, data/spans/*.json.gz, data/graphs/{sn,hr}_CANONICAL.json
Outputs: analysis/final/attribution_replay_pairs.csv     (one row per pair)
         analysis/final/attribution_replay_summary.csv   (counts by app, fault, relation)
         analysis/final/attribution_replay_runs.csv      (one row per run, both scopes)
         analysis/final/direction_denominators.csv       (stored counts with denominators)
         analysis/final/attribution_direction_replay.md

Run: python analysis/final/attribution_direction_replay.py
"""
from __future__ import annotations

import glob
import json
import os
import sys

import networkx as nx
import pandas as pd

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

from analysis.final.sn_server_only_replay import INFRA, live_query, load_graph, load_traces  # noqa: E402
from measurement.blast_radius import classify_affected  # noqa: E402
from measurement.metrics_collector import (  # noqa: E402
    ERROR_RATE_ABS_THRESHOLD,
    compute_error_rate,
    compute_latency_percentiles,
    latency_degraded,
)

RUNS = os.path.join(REPO, "data", "campaign", "runs")
OUT_DIR = os.path.join(REPO, "analysis", "final")
LABEL = "POST-HOC REPLAY -- exploratory, not preregistered, descriptive, no test added"
SCOPES = (("own", True), ("end_to_end", False))
RELATIONS = ("ancestor", "descendant", "unrelated")


def scope_metrics(traces, service, own):
    """p95 and error rate of one service under one attribution scope."""
    if not traces:
        return 0.0, 0.0
    arg = service if own else None
    return (compute_latency_percentiles(traces, service=arg)["p95_ms"],
            compute_error_rate(traces, service=arg))


def last_own_span_s(rec):
    """Seconds from the fault window's start to the last span the faulted service started.

    Added after the first run, for the deployment scope only: the Compose files set a restart
    policy, so this checks that a killed service did not come back during the fault window.
    It touches no count in the comparison above.
    """
    start = rec["fault_window_us"][0]
    last = None
    for t in load_traces(rec["raw_spans"]["fault_window"]["path"]):
        pmap = {k: v["serviceName"] for k, v in t["processes"].items()}
        for s in t["spans"]:
            if pmap.get(s["processID"]) == rec["service"]:
                last = s["startTime"] if last is None else max(last, s["startTime"])
    return None if last is None else (last - start) / 1e6


def replay_run(rec, G):
    """One row per (run, other service), with the flags under both scopes."""
    base_tr = load_traces(rec["raw_spans"]["baseline_window"]["path"])
    fault_tr = load_traces(rec["raw_spans"]["fault_window"]["path"])
    faulted = rec["service"]
    anc, desc = nx.ancestors(G, faulted), nx.descendants(G, faulted)
    rows = []
    for svc in sorted(G.nodes()):
        if svc == faulted or any(i in svc.lower() for i in INFRA):
            continue
        f_sub, b_sub = live_query(fault_tr, svc), live_query(base_tr, svc)
        row = {"app": rec["app"], "service": faulted, "fault_type": rec["fault_type"],
               "repetition": rec["repetition"], "target": svc,
               "relation": ("ancestor" if svc in anc else
                            "descendant" if svc in desc else "unrelated"),
               "traces_baseline": len(b_sub), "traces_fault": len(f_sub),
               "silent": not f_sub,
               "measurable": len(f_sub) >= rec["recovery_min_traces"]}
        for scope, own in SCOPES:
            bp, be = scope_metrics(b_sub, svc, own)
            fp, fe = scope_metrics(f_sub, svc, own)
            lat = bool(f_sub) and latency_degraded(bp, fp)
            err = bool(f_sub) and fe > be + ERROR_RATE_ABS_THRESHOLD
            row.update({f"{scope}_p95_baseline_ms": bp, f"{scope}_p95_fault_ms": fp,
                        f"{scope}_error_baseline": be, f"{scope}_error_fault": fe,
                        f"{scope}_flag_latency": lat, f"{scope}_flag_error": err,
                        f"{scope}_flagged": lat or err})
        rows.append(row)
    return rows


def summarise(pairs):
    """Counts by application, fault type and relation, with `all` margins."""
    out = []
    apps = [("all", pairs)] + [(a, g) for a, g in pairs.groupby("app")]
    for app, ga in apps:
        faults = [("all", ga)] + [(f, g) for f, g in ga.groupby("fault_type")]
        for fault, gf in faults:
            for rel in RELATIONS:
                g = gf[gf.relation == rel]
                row = {"app": app, "fault_type": fault, "relation": rel, "pairs": len(g),
                       "silent_pairs": int(g.silent.sum()),
                       "measurable_pairs": int(g.measurable.sum())}
                for scope, _ in SCOPES:
                    row[f"{scope}_flagged"] = int(g[f"{scope}_flagged"].sum())
                    row[f"{scope}_flagged_measurable"] = int(
                        (g[f"{scope}_flagged"] & g.measurable).sum())
                    row[f"{scope}_flag_latency"] = int(g[f"{scope}_flag_latency"].sum())
                    row[f"{scope}_flag_error"] = int(g[f"{scope}_flag_error"].sum())
                out.append(row)
    return pd.DataFrame(out)


def denominators(recs, graphs):
    """Stored counts per relation, with the runs and pairs able to show that relation."""
    rows = []
    for r in recs:
        G = graphs[r["app"]]
        n_other = G.number_of_nodes() - 1
        n_unrel = n_other - r["n_ancestors"] - r["n_descendants"]
        for rel, n, deg in (("ancestor", r["n_ancestors"], r["ancestor_affected_count"]),
                            ("descendant", r["n_descendants"], r["descendant_affected_count"]),
                            ("unrelated", n_unrel, r["unrelated_affected_count"])):
            rows.append({"app": r["app"], "service": r["service"],
                         "fault_type": r["fault_type"], "relation": rel, "pairs": n,
                         "degraded": deg, "eligible": n > 0,
                         "eligible_none_degraded": n > 0 and deg == 0})
    d = pd.DataFrame(rows)
    out = []
    apps = [("all", d)] + [(a, g) for a, g in d.groupby("app")]
    for app, ga in apps:
        faults = [("all", ga)] + [(f, g) for f, g in ga.groupby("fault_type")]
        for fault, gf in faults:
            for rel in RELATIONS:
                g = gf[gf.relation == rel]
                out.append({"app": app, "fault_type": fault, "relation": rel, "runs": len(g),
                            "runs_able": int(g.eligible.sum()),
                            "runs_able_none_degraded": int(g.eligible_none_degraded.sum()),
                            "services_able": int(g[g.eligible].groupby(
                                ["app", "service"]).ngroups),
                            "pairs": int(g.pairs.sum()), "degraded": int(g.degraded.sum())})
    return pd.DataFrame(out)


def md_table(df):
    """A Markdown table, without the optional tabulate dependency."""
    head = list(df.columns)
    rows = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    rows += ["| " + " | ".join(str(v) for v in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join(rows)


def main() -> int:
    recs = [json.load(open(f, encoding="utf-8"))
            for f in sorted(glob.glob(os.path.join(RUNS, "*.json")))]
    graphs = {a: load_graph(a) for a in ("socialnetwork", "hotelreservation")}

    rows, runs = [], []
    agree = {"socialnetwork": 0, "hotelreservation": 0}
    disagree = []
    for rec in recs:
        G = graphs[rec["app"]]
        pair_rows = replay_run(rec, G)
        rows += pair_rows
        run = {k: rec[k] for k in ("app", "service", "fault_type", "repetition")}
        run["fault_window_s"] = (rec["fault_window_us"][1] - rec["fault_window_us"][0]) / 1e6
        run["faulted_last_span_s"] = last_own_span_s(rec)
        for scope, _ in SCOPES:
            flagged = [p["target"] for p in pair_rows if p[f"{scope}_flagged"]]
            c = classify_affected(G, rec["service"], flagged)
            run.update({f"{scope}_ancestor": c["ancestor_affected_count"],
                        f"{scope}_descendant": c["descendant_affected_count"],
                        f"{scope}_unrelated": c["unrelated_affected_count"]})
        same = ((run["own_ancestor"], run["own_descendant"], run["own_unrelated"]) ==
                (rec["ancestor_affected_count"], rec["descendant_affected_count"],
                 rec["unrelated_affected_count"]))
        run["own_matches_stored"] = same
        if same:
            agree[rec["app"]] += 1
        else:
            disagree.append("%s/%s/%s rep %s" % (rec["app"], rec["service"], rec["fault_type"],
                                                 rec["repetition"]))
        runs.append(run)

    n_hr = sum(r["app"] == "hotelreservation" for r in recs)
    if agree["hotelreservation"] != n_hr:
        print("VALIDATION FAILED: Hotel Reservation replay reproduces %d of %d runs"
              % (agree["hotelreservation"], n_hr))
        return 1

    pairs = pd.DataFrame(rows)
    runs_df = pd.DataFrame(runs)
    summary = summarise(pairs)
    deno = denominators(recs, graphs)
    pairs.to_csv(os.path.join(OUT_DIR, "attribution_replay_pairs.csv"), index=False)
    runs_df.to_csv(os.path.join(OUT_DIR, "attribution_replay_runs.csv"), index=False)
    summary.to_csv(os.path.join(OUT_DIR, "attribution_replay_summary.csv"), index=False)
    deno.to_csv(os.path.join(OUT_DIR, "direction_denominators.csv"), index=False)

    n_sn = len(recs) - n_hr
    L = ["# Attribution and direction replay", "", "**%s.** Generated by "
         "`analysis/final/attribution_direction_replay.py`; every value below is computed by "
         "that script from `data/spans/`, `data/graphs/` and `data/campaign/runs/`. Recorded "
         "as Deviation 14." % LABEL, "", "## Validation", "",
         "* Hotel Reservation, own scope: **%d of %d** runs reproduce the stored counts."
         % (agree["hotelreservation"], n_hr),
         "* Social Network, own scope (control): **%d of %d** runs reproduce the stored counts."
         % (agree["socialnetwork"], n_sn)]
    L += ["  * not reproduced: %s" % d for d in disagree]
    L += ["", "## Stored outcomes with their denominators", "",
          "`runs_able` counts runs in which the faulted service has at least one service in "
          "that relation; only those runs can show a degraded service in it.", "",
          md_table(deno[deno.app == "all"]), "",
          "## Both attribution scopes on the same traces", "",
          md_table(summary), ""]
    with open(os.path.join(OUT_DIR, "attribution_direction_replay.md"), "w",
              encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L))
    print("own-scope agreement: HR %d/%d, SN %d/%d" % (agree["hotelreservation"], n_hr,
                                                       agree["socialnetwork"], n_sn))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
