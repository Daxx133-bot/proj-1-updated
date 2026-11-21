"""
pilot_v4.py -- PILOT ANALYSES OF STUDY 1 DATA FOR DESIGNING STUDY 2. EXPLORATORY.

Study 1 (the 180-run campaign in data/campaign/) is treated here as a pilot. Nothing in this
script is confirmatory, and none of its results may be reported as a test of any hypothesis.
Its purposes are to:

  * develop and check the attribution method of measurement/attribution.py on runs whose
    fault location is known, before that method is tested on data nobody has seen;
  * measure the failures of the Study 1 design that review identified, so that Study 2's
    design answers them with numbers rather than assertions;
  * supply effect sizes and variance components for the a priori power analysis of
    analysis/v4/power_analysis.py.

The specification below was committed before this script was first run.

P1  Ground-truth localisation (latency runs). For each of the 90 latency runs, decompose the
    stored baseline and fault windows, score every analysis-set service with the three
    methods of measurement.attribution.scores, and record the expected top-1 and top-3 hit
    and the rank of the injected service. Magnitude: the median increase of edge time over
    the edges incident to the injected service, against the injected 500 ms. Paired method
    contrasts: run-level differences in top-1 credit, with a cluster bootstrap over
    (application, service) cells and an exact sign test on the discordant runs. The 90 kill
    runs are scored the same way and reported only as illustration, because a killed
    service emits no spans for a latency-based score to rank.
P2  Empirical false-positive rate of the Study 1 degradation rule. Consecutive fault-free
    baseline windows of the same application are compared service by service as if one were
    a fault window (an A/A comparison), using the stored own-span and end-to-end baseline
    values of analysis/final/attribution_replay_pairs.csv. Reported: the share of service
    comparisons the 2.0x / +1.0 ms / +0.05 rule flags, and the null quantiles of each
    metric's change.
P3  Baseline stationarity. In every stored baseline window, the gateway's root-span latency
    is compared between the first and second halves (ratio of p95, ratio of request counts),
    and Kendall's tau between start time and latency measures a trend (the Mann-Kendall
    statistic).
P4  Threshold sensitivity of the direction counts: the own-span flags of the replay are
    recomputed on a grid of relative factor, absolute floor and error threshold.
P5  Graph sensitivity: the caller-to-callee edge set is rebuilt from the baseline windows
    with trace subsampling (10, 25, 50, 100 percent), from single runs, and from complete
    traces only, and compared with the canonical graph by Jaccard index; ancestor counts are
    compared with the canonical predictor.
P6  Propagation proportions with uncertainty: P(degraded) for callers, callees and unrelated
    services from the stored run records, with 95% cluster-bootstrap intervals over faulted
    services, and a GEE logistic model (exchangeable, clustered by faulted service).

Seeds: 20261120 for subsampling and bootstrap. 2000 bootstrap resamples.

Outputs: analysis/pilot_v4/*.csv and analysis/pilot_v4/pilot_v4.md
Run: python analysis/pilot_v4/pilot_v4.py
"""
from __future__ import annotations

import glob
import gzip
import json
import os
import sys
from collections import defaultdict
from multiprocessing import Pool

import networkx as nx
import numpy as np
import pandas as pd
from scipy import stats

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, REPO)

from measurement.attribution import (  # noqa: E402
    METHODS, decompose, from_jaeger, rank_of, scores, topk_credit, window_stats,
)

OUT = os.path.join(REPO, "analysis", "pilot_v4")
RUNS = os.path.join(REPO, "data", "campaign", "runs")
GRAPHS = {"socialnetwork": "data/graphs/sn_CANONICAL.json",
          "hotelreservation": "data/graphs/hr_CANONICAL.json"}
GATEWAY = {"socialnetwork": "nginx-web-server", "hotelreservation": "frontend"}
SEED, BOOT = 20261120, 2000
INJECTED_DELAY_MS = 500.0
LABEL = "PILOT (Study 1 data) -- exploratory, for designing Study 2; not confirmatory"


def load(rel):
    with gzip.open(os.path.join(REPO, rel), "rt", encoding="utf-8") as fh:
        return json.load(fh)["traces"]


def graph(app):
    with open(os.path.join(REPO, GRAPHS[app]), encoding="utf-8") as fh:
        return nx.node_link_graph(json.load(fh), edges="edges")


def boot_ci(values, groups, rng, n=BOOT):
    """95% percentile interval of the mean, resampling whole groups."""
    df = pd.DataFrame({"v": values, "g": groups})
    g = df.groupby("g").v.agg(["sum", "count"])
    keys = g.index.to_numpy()
    means = []
    for _ in range(n):
        pick = rng.choice(len(keys), len(keys), replace=True)
        s = g.iloc[pick]
        means.append(s["sum"].sum() / s["count"].sum())
    return float(np.percentile(means, 2.5)), float(np.percentile(means, 97.5))


# ── P1 ────────────────────────────────────────────────────────────────────────────────

def p1_one(path):
    rec = json.load(open(path, encoding="utf-8"))
    G = graph(rec["app"])
    cands = sorted(n for n in G.nodes() if G.in_degree(n) > 0)          # the analysis set
    base = window_stats(decompose(from_jaeger(t) for t in load(
        rec["raw_spans"]["baseline_window"]["path"])))
    fault = window_stats(decompose(from_jaeger(t) for t in load(
        rec["raw_spans"]["fault_window"]["path"])))
    base50 = window_stats(decompose(from_jaeger(t) for t in load(
        rec["raw_spans"]["baseline_window"]["path"])), q=50)
    fault50 = window_stats(decompose(from_jaeger(t) for t in load(
        rec["raw_spans"]["fault_window"]["path"])), q=50)
    truth = rec["service"]
    row = {"app": rec["app"], "service": truth, "fault_type": rec["fault_type"],
           "repetition": rec["repetition"], "n_candidates": len(cands)}
    for m in METHODS:
        sc = scores(base, fault, cands, m)
        row[f"{m}_top1"] = topk_credit(sc, truth, 1)
        row[f"{m}_top3"] = topk_credit(sc, truth, 3)
        row[f"{m}_rank"] = rank_of(sc, truth)
    out_e = [fault50["edge"][k] - base50["edge"][k] for k in fault50["edge"]
             if k[0] == truth and k in base50["edge"]]
    in_e = [fault50["edge"][k] - base50["edge"][k] for k in fault50["edge"]
            if k[1] == truth and k in base50["edge"]]
    row["edge_out_increase_ms"] = float(np.median(out_e)) / 1000 if out_e else np.nan
    row["edge_in_increase_ms"] = float(np.median(in_e)) / 1000 if in_e else np.nan
    row["self_increase_ms"] = ((fault50["self"].get(truth, np.nan) -
                                base50["self"].get(truth, np.nan)) / 1000)
    return row


def p1(recs, rng):
    with Pool(min(6, os.cpu_count() or 2)) as pool:
        rows = pool.map(p1_one, [r["_path"] for r in recs])
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "p1_localisation_runs.csv"), index=False)
    summ = []
    for (ft, app), g in list(df.groupby(["fault_type", "app"])) + [
            ((ft, "all"), g) for ft, g in df.groupby("fault_type")]:
        cell = g.app + "|" + g.service
        r = {"fault_type": ft, "app": app, "runs": len(g)}
        for m in METHODS:
            r[f"{m}_top1"] = g[f"{m}_top1"].mean()
            lo, hi = boot_ci(g[f"{m}_top1"].to_numpy(), cell.to_numpy(), rng)
            r[f"{m}_top1_lo"], r[f"{m}_top1_hi"] = lo, hi
            r[f"{m}_top3"] = g[f"{m}_top3"].mean()
            r[f"{m}_mean_rank"] = g[f"{m}_rank"].mean()
        for other in ("end_to_end", "inclusive"):
            diff = (g["decomposed_top1"] - g[f"{other}_top1"]).to_numpy()
            lo, hi = boot_ci(diff, cell.to_numpy(), rng)
            pos, neg = int((diff > 0).sum()), int((diff < 0).sum())
            r[f"diff_vs_{other}"] = diff.mean()
            r[f"diff_vs_{other}_lo"], r[f"diff_vs_{other}_hi"] = lo, hi
            r[f"sign_test_p_vs_{other}"] = (stats.binomtest(pos, pos + neg).pvalue
                                            if pos + neg else np.nan)
        r["edge_out_increase_ms_median"] = g.edge_out_increase_ms.median()
        r["edge_in_increase_ms_median"] = g.edge_in_increase_ms.median()
        r["self_increase_ms_median"] = g.self_increase_ms.median()
        r["mean_candidates"] = g.n_candidates.mean()
        summ.append(r)
    s = pd.DataFrame(summ)
    s.to_csv(os.path.join(OUT, "p1_localisation_summary.csv"), index=False)
    return df, s


# ── P2 and P4 ─────────────────────────────────────────────────────────────────────────

def flag(base_p95, fault_p95, base_err, fault_err, factor=2.0, floor=1.0, err=0.05):
    lat = (base_p95 > 0) & (fault_p95 > factor * base_p95) & (fault_p95 - base_p95 >= floor)
    return lat | (fault_err > base_err + err)


def p2_p4():
    pairs = pd.read_csv(os.path.join(REPO, "analysis", "final", "attribution_replay_pairs.csv"))
    runs = pd.read_csv(os.path.join(REPO, "analysis", "final", "run_level_data.csv"))
    pairs = pairs.merge(runs[["app", "service", "fault_type", "repetition", "timestamp"]],
                        on=["app", "service", "fault_type", "repetition"])
    rows = []
    for (app, target), g in pairs.groupby(["app", "target"]):
        g = g.sort_values("timestamp")
        for scope in ("own", "end_to_end"):
            b = g[f"{scope}_p95_baseline_ms"].to_numpy()
            e = g[f"{scope}_error_baseline"].to_numpy()
            for i in range(len(g) - 1):
                if b[i] <= 0 or b[i + 1] <= 0:
                    continue
                rows.append({"app": app, "target": target, "scope": scope,
                             "p95_ratio": b[i + 1] / b[i], "p95_change_ms": b[i + 1] - b[i],
                             "err_change": e[i + 1] - e[i],
                             "flagged": bool(flag(b[i], b[i + 1], e[i], e[i + 1]))})
    null = pd.DataFrame(rows)
    null.to_csv(os.path.join(OUT, "p2_null_pairs.csv"), index=False)
    p2 = (null.groupby(["app", "scope"])
          .agg(pairs=("flagged", "size"), flagged=("flagged", "sum"),
               ratio_q95=("p95_ratio", lambda v: np.quantile(v, 0.95)),
               ratio_q99=("p95_ratio", lambda v: np.quantile(v, 0.99)),
               err_change_q99=("err_change", lambda v: np.quantile(v, 0.99)))
          .reset_index())
    p2["false_positive_rate"] = p2.flagged / p2.pairs
    p2.to_csv(os.path.join(OUT, "p2_null_false_positive.csv"), index=False)

    grid = []
    rel = {"ancestor": "callers", "descendant": "callees", "unrelated": "unrelated"}
    for factor in (1.5, 2.0, 3.0):
        for floor in (0.5, 1.0, 5.0):
            for err in (0.02, 0.05, 0.10):
                f = flag(pairs.own_p95_baseline_ms, pairs.own_p95_fault_ms,
                         pairs.own_error_baseline, pairs.own_error_fault, factor, floor, err)
                f = f & ~pairs.silent
                for (ft, r), g in pairs.assign(f=f).groupby(["fault_type", "relation"]):
                    grid.append({"factor": factor, "floor_ms": floor, "err": err,
                                 "fault_type": ft, "relation": rel[r], "pairs": len(g),
                                 "flagged": int(g.f.sum()), "share": g.f.mean()})
    p4 = pd.DataFrame(grid)
    p4.to_csv(os.path.join(OUT, "p4_threshold_sensitivity.csv"), index=False)
    return p2, p4


# ── P3 ────────────────────────────────────────────────────────────────────────────────

def p3_one(path):
    rec = json.load(open(path, encoding="utf-8"))
    gw = GATEWAY[rec["app"]]
    lo, hi = rec["baseline_window_us"]
    pts = []
    for t in load(rec["raw_spans"]["baseline_window"]["path"]):
        pm = {k: v["serviceName"] for k, v in t["processes"].items()}
        roots = [s for s in t["spans"] if not any(r.get("refType") == "CHILD_OF"
                                                  for r in s.get("references", []))]
        roots = [s for s in roots if pm.get(s["processID"]) == gw and lo <= s["startTime"] < hi]
        if roots:
            s = max(roots, key=lambda s: s["duration"])
            pts.append((s["startTime"], s["duration"] / 1000.0))
    if len(pts) < 20:
        return None
    a = np.array(sorted(pts))
    mid = lo + (hi - lo) / 2
    first, second = a[a[:, 0] < mid, 1], a[a[:, 0] >= mid, 1]
    tau, p = stats.kendalltau(a[:, 0], a[:, 1])
    return {"app": rec["app"], "service": rec["service"], "fault_type": rec["fault_type"],
            "repetition": rec["repetition"], "traces": len(a),
            "p95_first_half_ms": float(np.percentile(first, 95)) if len(first) else np.nan,
            "p95_second_half_ms": float(np.percentile(second, 95)) if len(second) else np.nan,
            "count_first_half": len(first), "count_second_half": len(second),
            "kendall_tau": tau, "kendall_p": p}


def p3(recs):
    with Pool(min(6, os.cpu_count() or 2)) as pool:
        rows = [r for r in pool.map(p3_one, [r["_path"] for r in recs]) if r]
    df = pd.DataFrame(rows)
    df["p95_ratio_first_to_second"] = df.p95_first_half_ms / df.p95_second_half_ms
    df["count_ratio_first_to_second"] = df.count_first_half / df.count_second_half
    df.to_csv(os.path.join(OUT, "p3_baseline_stationarity.csv"), index=False)
    return df


# ── P5 ────────────────────────────────────────────────────────────────────────────────

def edges_of(traces, complete_only=False):
    e = set()
    for t in traces:
        pm = {k: v["serviceName"] for k, v in t["processes"].items()}
        ids = {s["spanID"]: s for s in t["spans"]}
        missing = False
        for s in t["spans"]:
            for r in s.get("references", []):
                if r.get("refType") == "CHILD_OF" and r["spanID"] not in ids:
                    missing = True
        if complete_only and missing:
            continue
        for s in t["spans"]:
            for r in s.get("references", []):
                p = ids.get(r["spanID"]) if r.get("refType") == "CHILD_OF" else None
                if p is not None:
                    a, b = pm.get(p["processID"]), pm.get(s["processID"])
                    if a and b and a != b:
                        e.add((a, b))
    return e


def jaccard(a, b):
    return len(a & b) / len(a | b) if a | b else 1.0


def p5(recs, rng):
    rows, anc_rows = [], []
    for app in GRAPHS:
        G = graph(app)
        infra = ("mongo", "redis", "memcached", "jaeger")
        canon = {(u, v) for u, v in G.edges() if not any(i in v for i in infra)}
        app_recs = [r for r in recs if r["app"] == app]
        windows = [load(r["raw_spans"]["baseline_window"]["path"]) for r in app_recs]
        pool_all = [t for w in windows for t in w]
        for frac in (0.10, 0.25, 0.50, 1.00):
            for rep in range(5 if frac < 1 else 1):
                pick = [t for t in pool_all if rng.random() < frac]
                e = edges_of(pick)
                rows.append({"app": app, "variant": "pooled baselines, sampled",
                             "fraction": frac, "replicate": rep, "traces": len(pick),
                             "edges": len(e), "jaccard_vs_canonical": jaccard(e, canon)})
        for w, r in zip(windows, app_recs):
            for frac in (0.10, 1.00):
                pick = [t for t in w if frac == 1.0 or rng.random() < frac]
                e = edges_of(pick)
                rows.append({"app": app, "variant": "single run baseline", "fraction": frac,
                             "replicate": f"{r['service']}|{r['fault_type']}|{r['repetition']}",
                             "traces": len(pick), "edges": len(e),
                             "jaccard_vs_canonical": jaccard(e, canon)})
                if frac == 1.0:
                    g = nx.DiGraph(list(e))
                    for s in G.nodes():
                        if G.in_degree(s) == 0 or s not in g:
                            continue
                        anc_rows.append({"app": app, "service": s,
                                         "canonical_ancestors": len(nx.ancestors(G, s)),
                                         "run_ancestors": len(nx.ancestors(g, s))})
        e = edges_of(pool_all, complete_only=True)
        rows.append({"app": app, "variant": "complete traces only", "fraction": 1.0,
                     "replicate": 0, "traces": len(pool_all), "edges": len(e),
                     "jaccard_vs_canonical": jaccard(e, canon)})
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "p5_graph_sensitivity.csv"), index=False)
    anc = pd.DataFrame(anc_rows)
    anc.to_csv(os.path.join(OUT, "p5_ancestor_stability.csv"), index=False)
    return df, anc


# ── P6 ────────────────────────────────────────────────────────────────────────────────

def p6(recs, rng):
    import statsmodels.api as sm
    import statsmodels.formula.api as smf
    rows = []
    for r in recs:
        G = graph(r["app"])
        anc, desc = nx.ancestors(G, r["service"]), nx.descendants(G, r["service"])
        deg = set()
        for col in ("ancestor_affected_services", "descendant_affected_services",
                    "unrelated_affected_services"):
            deg |= {x for x in (r.get(col) or "").split(",") if x}
        for s in G.nodes():
            if s == r["service"] or any(i in s for i in ("mongo", "redis", "memcached")):
                continue
            rel = "caller" if s in anc else "callee" if s in desc else "unrelated"
            rows.append({"app": r["app"], "faulted": r["service"], "fault_type": r["fault_type"],
                         "repetition": r["repetition"], "target": s, "relation": rel,
                         "degraded": int(s in deg)})
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "p6_pairs.csv"), index=False)
    out = []
    cluster = (df.app + "|" + df.faulted).to_numpy()
    for (ft, rel), g in list(df.groupby(["fault_type", "relation"])) + [
            (("all", rel), g) for rel, g in df.groupby("relation")]:
        lo, hi = boot_ci(g.degraded.to_numpy(), (g.app + "|" + g.faulted).to_numpy(), rng)
        out.append({"fault_type": ft, "relation": rel, "pairs": len(g),
                    "degraded": int(g.degraded.sum()), "proportion": g.degraded.mean(),
                    "ci_lo": lo, "ci_hi": hi,
                    "faulted_services": g.groupby(["app", "faulted"]).ngroups})
    prop = pd.DataFrame(out)
    prop.to_csv(os.path.join(OUT, "p6_proportions.csv"), index=False)
    gee = smf.gee("degraded ~ C(relation, Treatment('callee')) + C(fault_type) + C(app)",
                  groups=cluster, data=df, family=sm.families.Binomial(),
                  cov_struct=sm.cov_struct.Exchangeable()).fit()
    tab = pd.DataFrame({"coef": gee.params, "se": gee.bse, "p": gee.pvalues,
                        "ci_lo": gee.conf_int()[0], "ci_hi": gee.conf_int()[1]})
    tab.to_csv(os.path.join(OUT, "p6_gee.csv"))
    return prop, tab


def md_table(df, digits=3):
    head = list(df.columns)
    lines = ["| " + " | ".join(map(str, head)) + " |", "|" + "---|" * len(head)]
    for r in df.itertuples(index=False):
        lines.append("| " + " | ".join(
            (f"{v:.{digits}f}" if isinstance(v, float) else str(v)) for v in r) + " |")
    return "\n".join(lines)


def main():
    os.makedirs(OUT, exist_ok=True)
    rng = np.random.default_rng(SEED)
    recs = []
    for f in sorted(glob.glob(os.path.join(RUNS, "*.json"))):
        r = json.load(open(f, encoding="utf-8"))
        r["_path"] = f
        recs.append(r)
    _, s1 = p1(recs, rng)
    p2r, p4r = p2_p4()
    p3r = p3(recs)
    p5r, anc = p5(recs, rng)
    prop, gee = p6(recs, rng)

    L = ["# Pilot analyses of Study 1 for Study 2", "", f"**{LABEL}.** Generated by "
         "`analysis/pilot_v4/pilot_v4.py` from `data/campaign/`, `data/spans/` and "
         "`analysis/final/`.", "",
         "## P1 Ground-truth localisation", "", md_table(s1), "",
         "## P2 A/A false-positive rate of the Study 1 rule", "", md_table(p2r), "",
         "## P3 Baseline stationarity (gateway root spans)", "",
         md_table(p3r.groupby("app")[["p95_ratio_first_to_second", "count_ratio_first_to_second",
                                      "kendall_tau"]].describe().T.reset_index()), "",
         f"Runs with Kendall p < 0.01: {int((p3r.kendall_p < 0.01).sum())} of {len(p3r)}", "",
         "## P4 Threshold sensitivity (own-span flags)", "",
         md_table(p4r.pivot_table(index=["factor", "floor_ms", "err"],
                                  columns=["fault_type", "relation"], values="share")
                  .reset_index()), "",
         "## P5 Graph sensitivity", "",
         md_table(p5r.groupby(["app", "variant", "fraction"]).jaccard_vs_canonical
                  .agg(["mean", "min", "max", "count"]).reset_index()), "",
         f"Ancestor counts equal to canonical in single-run graphs: "
         f"{int((anc.canonical_ancestors == anc.run_ancestors).sum())} of {len(anc)}", "",
         "## P6 Propagation proportions", "", md_table(prop), "",
         "GEE (logit, exchangeable, clustered by faulted service):", "", md_table(gee.reset_index()),
         ""]
    with open(os.path.join(OUT, "pilot_v4.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(L))
    print("\n".join(L))


if __name__ == "__main__":
    main()
