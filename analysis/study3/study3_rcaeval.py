"""
study3_rcaeval.py -- Study 3: preregistered external replication of trace-based fault
attribution on the RCAEval RE2 benchmark (Online Boutique and Train Ticket).

Registered in preregistration_v4/study3_rcaeval.md. This script and that document were
committed together before the RCAEval data were downloaded; neither may change after the
first run except to fix a bug, and any such fix is logged as a deviation with its effect.

Inputs   data/external/rcaeval/RE2-OB/**/traces.csv, RE2-TT/**/traces.csv and inject_time.txt
         (Zenodo 10.5281/zenodo.14590730, checksums in data/external/rcaeval/CHECKSUMS.txt)
Outputs  analysis/study3/study3_cases.csv      one row per case: credits and ranks per method
         analysis/study3/study3_tests.csv      the confirmatory and secondary tests
         analysis/study3/study3_summary.csv    accuracy by system and fault, with intervals
         analysis/study3/study3.md             report
Run      python analysis/study3/study3_rcaeval.py [--sensitivity q50|w120]
"""
from __future__ import annotations

import argparse
import glob
import os
import sys
import warnings
from multiprocessing import Pool

import numpy as np
import pandas as pd
from scipy import stats

warnings.filterwarnings("ignore")
HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)

from measurement.attribution import (  # noqa: E402
    METHODS, Span, decompose, rank_of, scores, topk_credit, window_stats,
)

DATA = os.path.join(REPO, "data", "external", "rcaeval")
SYSTEMS = {"RE2-OB": "Online Boutique", "RE2-TT": "Train Ticket"}
SEED, BOOT, ALPHA, MIN_TRACES = 20261120, 2000, 0.05, 20
KIND_COLUMNS = ("spanKind", "kind", "span.kind", "span_kind")


def unit_per_second(start_values):
    """Time unit of startTime from its magnitude: ns, us, ms or s (rule fixed in advance)."""
    m = float(np.nanmedian(start_values))
    return 1e9 if m >= 1e17 else 1e6 if m >= 1e14 else 1e3 if m >= 1e11 else 1.0


def cases():
    out = []
    for sysdir in SYSTEMS:
        for f in sorted(glob.glob(os.path.join(DATA, sysdir, "**", "traces.csv"), recursive=True)):
            case_dir = os.path.dirname(f)
            rep = os.path.basename(case_dir)
            service, fault = os.path.basename(os.path.dirname(case_dir)).split("_")[:2]
            out.append({"system": sysdir, "service": service, "fault": fault, "rep": rep,
                        "dir": case_dir})
    return out


def to_spans(df, kind_col):
    spans = []
    for r in df.itertuples(index=False):
        spans.append(Span(r.traceID, r.spanID, r.parentSpanID or None, r.serviceName,
                          r.operationName or "", float(r.startTime), float(r.duration),
                          getattr(r, kind_col) if kind_col else None))
    return spans


def by_trace(spans):
    g = {}
    for s in spans:
        g.setdefault(s.trace_id, []).append(s)
    return list(g.values())


def service_order(op_ranks):
    """RCAEval baselines rank operations named service_method; keep each service's first place."""
    seen, out = set(), []
    for op in op_ranks:
        s = str(op).split("_")[0]
        if s not in seen:
            seen.add(s)
            out.append(s)
    return out


def run_case(args):
    case, variant = args
    row = {k: case[k] for k in ("system", "service", "fault", "rep")}
    try:
        df = pd.read_csv(os.path.join(case["dir"], "traces.csv"), dtype=str,
                         keep_default_na=False, low_memory=False)
        inject_s = float(open(os.path.join(case["dir"], "inject_time.txt")).read().split()[0])
    except Exception as e:  # noqa: BLE001
        row["excluded"] = "unreadable: %s" % e
        return row
    need = {"traceID", "spanID", "parentSpanID", "serviceName", "startTime", "duration"}
    if not need <= set(df.columns):
        row["excluded"] = "missing columns %s" % sorted(need - set(df.columns))
        return row
    if "operationName" not in df.columns:
        df["operationName"] = df.get("methodName", "")
    df["startTime"] = pd.to_numeric(df.startTime, errors="coerce")
    df["duration"] = pd.to_numeric(df.duration, errors="coerce")
    df = df.dropna(subset=["startTime", "duration"])
    per_s = unit_per_second(df.startTime.to_numpy())
    inject = inject_s * per_s
    start = df.groupby("traceID").startTime.transform("min")
    normal, anomal = df[start < inject], df[start >= inject]
    if variant == "w120":
        anomal = anomal[anomal.groupby("traceID").startTime.transform("min") < inject + 120 * per_s]
    row.update({"unit_per_second": per_s, "normal_traces": normal.traceID.nunique(),
                "anomalous_traces": anomal.traceID.nunique()})
    if row["normal_traces"] < MIN_TRACES or row["anomalous_traces"] < MIN_TRACES:
        row["excluded"] = "fewer than %d traces in a window" % MIN_TRACES
        return row
    kind_col = next((c for c in KIND_COLUMNS if c in df.columns), None)
    q = 50.0 if variant == "q50" else 95.0
    dn = decompose(by_trace(to_spans(normal, kind_col)))
    da = decompose(by_trace(to_spans(anomal, kind_col)))
    sn, sa = window_stats(dn, q), window_stats(da, q)
    cands = sorted(s for s, n in sn["n_entry"].items() if n > 0)
    row.update({"candidates": len(cands), "truth_in_candidates": case["service"] in cands,
                "uniform_top1": 1 / len(cands) if cands else np.nan, "excluded": ""})
    for m in METHODS:
        sc = scores(sn, sa, cands, m)
        row[f"{m}_top1"] = topk_credit(sc, case["service"], 1)
        row[f"{m}_top3"] = topk_credit(sc, case["service"], 3)
        row[f"{m}_rank"] = rank_of(sc, case["service"])
    if variant == "main":
        delay_edges = [sa["edge"][k] - sn["edge"][k] for k in sa["edge"]
                       if case["service"] in k and k in sn["edge"]]
        row["edge_increase_median_ms"] = (float(np.median(delay_edges)) / per_s * 1000
                                          if delay_edges else np.nan)
        for name in ("microrank", "tracerca"):
            try:
                mod = __import__("vendor." + name, fromlist=[name])
                data = df.copy()
                if "methodName" not in data.columns:
                    data["methodName"] = data["operationName"]
                data["methodName"] = data["methodName"].replace("", np.nan)
                order = service_order(getattr(mod, name)(data, inject_time=inject)["ranks"])
                row[f"{name}_top1"] = float(order[:1] == [case["service"]])
                row[f"{name}_top3"] = float(case["service"] in order[:3])
                row[f"{name}_error"] = ""
            except Exception as e:  # noqa: BLE001
                row[f"{name}_top1"] = row[f"{name}_top3"] = np.nan
                row[f"{name}_error"] = type(e).__name__ + ": " + str(e)[:120]
    return row


def cluster_ci(diff, clusters, rng):
    d = pd.DataFrame({"d": diff, "c": clusters}).groupby("c").d.agg(["sum", "count"])
    vals = []
    for _ in range(BOOT):
        s = d.iloc[rng.integers(0, len(d), len(d))]
        vals.append(s["sum"].sum() / s["count"].sum())
    return float(np.percentile(vals, 2.5)), float(np.percentile(vals, 97.5))


def sign_test(diff, alternative):
    pos, neg = int((diff > 0).sum()), int((diff < 0).sum())
    p = stats.binomtest(pos, pos + neg, alternative=alternative).pvalue if pos + neg else 1.0
    return pos, neg, p


def analyse(df, rng):
    ok = df[df.excluded == ""].copy()
    cl = (ok.system + "|" + ok.service + "|" + ok.fault).to_numpy()
    tests = []
    for other in ("end_to_end", "inclusive"):
        d = (ok.decomposed_top1 - ok[f"{other}_top1"]).to_numpy()
        pos, neg, p = sign_test(d, "greater")
        lo, hi = cluster_ci(d, cl, rng)
        tests.append({"test": f"H3{'a' if other == 'end_to_end' else 'b'}: decomposed > {other}",
                      "family": "confirmatory", "cases": len(d), "favour": pos, "against": neg,
                      "mean_difference": d.mean(), "ci_lo": lo, "ci_hi": hi, "p_raw": p})
    ps = sorted(range(2), key=lambda i: tests[i]["p_raw"])
    running = 0.0
    for rank, i in enumerate(ps):
        adj = min(1.0, (2 - rank) * tests[i]["p_raw"])
        running = max(running, adj)
        tests[i]["p_holm"] = running
        tests[i]["significant"] = running < ALPHA
    for base in ("microrank", "tracerca"):
        if f"{base}_top1" not in ok:      # sensitivity runs do not run the baselines (note S3-N4)
            continue
        sub = ok.dropna(subset=[f"{base}_top1"])
        if len(sub):
            d = (sub.decomposed_top1 - sub[f"{base}_top1"]).to_numpy()
            pos, neg, p = sign_test(d, "two-sided")
            lo, hi = cluster_ci(d, (sub.system + "|" + sub.service + "|" + sub.fault).to_numpy(), rng)
            tests.append({"test": f"decomposed vs {base} (secondary)", "family": "secondary",
                          "cases": len(d), "favour": pos, "against": neg,
                          "mean_difference": d.mean(), "ci_lo": lo, "ci_hi": hi, "p_raw": p})
    summ = []
    methods = list(METHODS) + [m for m in ("microrank", "tracerca") if f"{m}_top1" in ok]
    for keys, g in ([(("all", "all"), ok)] + [((s, "all"), g) for s, g in ok.groupby("system")] +
                    [((s, f), g) for (s, f), g in ok.groupby(["system", "fault"])]):
        r = {"system": keys[0], "fault": keys[1], "cases": len(g),
             "uniform_top1": g.uniform_top1.mean()}
        c = (g.system + "|" + g.service + "|" + g.fault).to_numpy()
        for m in methods:
            v = g[f"{m}_top1"].dropna()
            r[f"{m}_top1"] = v.mean() if len(v) else np.nan
            r[f"{m}_top3"] = g[f"{m}_top3"].dropna().mean() if len(v) else np.nan
            if m in METHODS:
                r[f"{m}_top1_lo"], r[f"{m}_top1_hi"] = cluster_ci(g[f"{m}_top1"].to_numpy(), c, rng)
        summ.append(r)
    return pd.DataFrame(tests), pd.DataFrame(summ)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--sensitivity", choices=["q50", "w120"], default=None)
    ap.add_argument("--from-cases", action="store_true",
                    help="skip the per-case step and analyse the saved study3_cases file of this "
                         "variant (note S3-N4); no per-case value is recomputed")
    args = ap.parse_args()
    variant = args.sensitivity or "main"
    rng = np.random.default_rng(SEED)
    tag = "" if variant == "main" else "_" + variant
    if args.from_cases:
        df = pd.read_csv(os.path.join(HERE, f"study3_cases{tag}.csv"), dtype={"rep": str})
        df["excluded"] = df.excluded.fillna("")
    else:
        cs = cases()
        if not cs:
            raise SystemExit("no RCAEval cases under %s" % DATA)
        # Worker count changes speed and peak memory only, never a result (note S3-N2).
        with Pool(int(os.environ.get("STUDY3_WORKERS", "4"))) as pool:
            rows = pool.map(run_case, [(c, variant) for c in cs], chunksize=1)
        df = pd.DataFrame(rows)
        df["excluded"] = df.excluded.fillna("")
        df.to_csv(os.path.join(HERE, f"study3_cases{tag}.csv"), index=False)
    tests, summ = analyse(df, rng)
    tests.to_csv(os.path.join(HERE, f"study3_tests{tag}.csv"), index=False)
    summ.to_csv(os.path.join(HERE, f"study3_summary{tag}.csv"), index=False)
    excl = df[df.excluded != ""]
    lines = ["# Study 3: RCAEval external replication" + ("" if variant == "main" else
                                                           f" (sensitivity: {variant})"), "",
             "Registered in `preregistration_v4/study3_rcaeval.md`; generated by "
             "`analysis/study3/study3_rcaeval.py`.", "",
             f"Cases found: {len(df)}; excluded: {len(excl)}", ""]
    lines += ["- %s %s %s rep %s: %s" % (r.system, r.service, r.fault, r.rep, r.excluded)
              for r in excl.itertuples()]
    lines += ["", "## Tests", "", tests.round(4).to_string(index=False), "", "## Accuracy", "",
              summ.round(3).to_string(index=False)]
    with open(os.path.join(HERE, f"study3{tag}.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines[:12]))
    print(tests.round(4).to_string(index=False))


if __name__ == "__main__":
    main()
