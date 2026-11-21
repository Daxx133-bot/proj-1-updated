"""Study 3, post-hoc exploratory diagnosis (NOT registered): parentless calls in RCAEval traces.

Written on 2026-11-21, after the registered results were committed unedited (commit 3f25b34),
because the decomposed method ranked currencyservice second in most of its Online Boutique cases.
Nothing here changes or replaces a registered result. It describes the trace data that every
method was given, and is reported in the paper as post-hoc and exploratory.

Definitions
- A span is *parentless* if its parentSpanID is empty or names a span that is absent from the
  case's traces.csv.
- A parentless span with at least one child span in another service is a *parentless call*.
  The structural role rule of measurement/attribution.py (used when, as in RCAEval, spans carry
  no kind tag and no _server/_client suffix) classifies such a span as an entry of its own
  service, so the time spent waiting for the callee is counted as that service's self time.
- A *call into* a service is a span of that service whose parent is a span of another service.

Outputs (analysis/study3/)
- diag_orphans_cases.csv   one row per case, joined with the registered decomposed credit
- diag_orphans_pairs.csv   parentless calls by system, caller and callee, pooled over cases
- diag_orphans_example.csv the decomposition of one case, currencyservice cpu repetition 1
- diag_orphans.md          summary
"""
import os
import sys

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, REPO)
sys.path.insert(0, HERE)
import study3_rcaeval as s3  # noqa: E402  (registered script: case list and span loading)
from measurement.attribution import METHODS, decompose, scores, window_stats  # noqa: E402

EXAMPLE = ("RE2-OB", "currencyservice", "cpu", "1")


def case_row(case):
    df = pd.read_csv(os.path.join(case["dir"], "traces.csv"), dtype=str, keep_default_na=False,
                     usecols=["spanID", "parentSpanID", "serviceName"], low_memory=False)
    first = df.drop_duplicates("spanID")
    svc = pd.Series(first.serviceName.to_numpy(), index=first.spanID.to_numpy())
    has_parent_id = df.parentSpanID != ""
    parent_present = df.parentSpanID.isin(svc.index)
    df["parentless"] = ~parent_present
    parent_svc = df.parentSpanID.map(svc)
    parentless = pd.Series(df.parentless.to_numpy(), index=df.spanID.to_numpy())
    parentless = parentless[~parentless.index.duplicated()]
    remote = parent_present & (parent_svc != df.serviceName)
    calls = df[remote].copy()                      # child spans whose parent is another service
    calls["caller"] = parent_svc[remote]
    calls["via_parentless"] = calls.parentSpanID.map(parentless).astype(bool)
    pl_calls = calls[calls.via_parentless]
    into = calls[calls.serviceName == case["service"]]
    row = {k: case[k] for k in ("system", "service", "fault", "rep")}
    row.update({
        "spans": len(df),
        "root_spans": int((~has_parent_id).sum()),
        "dangling_parent_spans": int((has_parent_id & ~parent_present).sum()),
        "parentless_calls": int(pl_calls.parentSpanID.nunique()),
        "calls_into_truth": len(into),
        "calls_into_truth_parentless": int(into.via_parentless.sum()),
    })
    row["share_into_truth_parentless"] = (row["calls_into_truth_parentless"] / len(into)
                                          if len(into) else np.nan)
    pairs = (pl_calls.groupby(["caller", "serviceName"]).parentSpanID.nunique()
             .rename("parentless_calls").reset_index().rename(columns={"serviceName": "callee"}))
    pairs.insert(0, "system", case["system"])
    return row, pairs


def example(case):
    df = pd.read_csv(os.path.join(case["dir"], "traces.csv"), dtype=str, keep_default_na=False,
                     low_memory=False)
    if "operationName" not in df.columns:
        df["operationName"] = df.get("methodName", "")
    df["startTime"] = pd.to_numeric(df.startTime, errors="coerce")
    df["duration"] = pd.to_numeric(df.duration, errors="coerce")
    df = df.dropna(subset=["startTime", "duration"])
    per_s = s3.unit_per_second(df.startTime.to_numpy())
    inject = float(open(os.path.join(case["dir"], "inject_time.txt")).read().split()[0]) * per_s
    start = df.groupby("traceID").startTime.transform("min")
    kc = next((c for c in s3.KIND_COLUMNS if c in df.columns), None)
    sn = window_stats(decompose(s3.by_trace(s3.to_spans(df[start < inject], kc))))
    sa = window_stats(decompose(s3.by_trace(s3.to_spans(df[start >= inject], kc))))
    ms = 1000.0 / per_s
    cands = sorted(s for s, n in sn["n_entry"].items() if n > 0)
    out = []
    for s in cands:
        out.append({"quantity": "self_p95_ms", "item": s, "normal": sn["self"].get(s, np.nan) * ms,
                    "anomalous": sa["self"].get(s, np.nan) * ms})
    for k in sorted(sa["edge"]):
        if case["service"] in k and k in sn["edge"]:
            out.append({"quantity": "edge_p95_ms", "item": "%s->%s" % k,
                        "normal": sn["edge"][k] * ms, "anomalous": sa["edge"][k] * ms})
    for m in METHODS:
        sc = scores(sn, sa, cands, m)
        for rank, (s, v) in enumerate(sorted(sc.items(), key=lambda kv: -kv[1])[:3], 1):
            out.append({"quantity": f"{m}_score_ms_rank{rank}", "item": s, "normal": np.nan,
                        "anomalous": v * ms})
    return pd.DataFrame(out)


def main():
    rows, pairs = [], []
    ex_case = None
    for c in s3.cases():
        r, p = case_row(c)
        rows.append(r)
        pairs.append(p)
        if (c["system"], c["service"], c["fault"], c["rep"]) == EXAMPLE:
            ex_case = c
        print("%s %s %s %s parentless calls %d, into truth %d of %d" % (
            c["system"], c["service"], c["fault"], c["rep"], r["parentless_calls"],
            r["calls_into_truth_parentless"], r["calls_into_truth"]), flush=True)
    cases = pd.DataFrame(rows)
    reg = pd.read_csv(os.path.join(HERE, "study3_cases.csv"), dtype={"rep": str})
    cases = cases.merge(reg[["system", "service", "fault", "rep", "decomposed_top1",
                             "decomposed_rank"]], on=["system", "service", "fault", "rep"],
                        how="left", validate="one_to_one")
    cases["truth_called_via_parentless"] = cases.calls_into_truth_parentless > 0
    cases.to_csv(os.path.join(HERE, "diag_orphans_cases.csv"), index=False)
    pr = (pd.concat(pairs).groupby(["system", "caller", "callee"]).parentless_calls.sum()
          .reset_index().sort_values(["system", "parentless_calls"], ascending=[True, False]))
    pr.to_csv(os.path.join(HERE, "diag_orphans_pairs.csv"), index=False)
    ex = example(ex_case)
    ex.to_csv(os.path.join(HERE, "diag_orphans_example.csv"), index=False)
    by = (cases.groupby(["system", "truth_called_via_parentless"])
          .agg(cases=("decomposed_top1", "size"), decomposed_top1=("decomposed_top1", "mean"))
          .reset_index())
    lines = ["# Study 3: parentless calls (post-hoc, exploratory, not registered)", "",
             "Generated by `analysis/study3/diagnose_orphans.py`; see its docstring.", "",
             "## Cases by whether any call into the true service came from a parentless span", "",
             by.round(3).to_string(index=False), "", "## Parentless calls by caller and callee", "",
             pr.to_string(index=False), "", "## Example case %s" % " ".join(EXAMPLE), "",
             ex.round(2).to_string(index=False)]
    with open(os.path.join(HERE, "diag_orphans.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(lines) + "\n")
    print("\n".join(lines))


if __name__ == "__main__":
    main()
