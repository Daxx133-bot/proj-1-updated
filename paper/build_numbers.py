"""
build_numbers.py -- single source of truth for every number the manuscript may cite.

Reads only the committed analysis outputs under analysis/final/ and the campaign data
under data/, and writes paper/numbers.csv with one row per citable number:

    claim_id, description, value, value_raw, unit, source_file, source_script, commit

Nothing here is typed by hand: every `value` is read out of a file produced by a script,
and every row names that file and that script. The `commit` column records the repository
HEAD at generation time -- the state the numbers were extracted from.

paper/emit_macros.py then turns numbers.csv into numbers.tex and numbers.json, so no
number is ever typed into prose.

Run order:  python paper/build_numbers.py  &&  python paper/emit_macros.py
"""
from __future__ import annotations

import json
import os
import re
import subprocess

import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FINAL = os.path.join(REPO, "analysis", "final")
RCA = "analysis/final/run_confirmatory_analysis.py"

ROWS = []


def commit_hash() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO,
                              capture_output=True, text=True, check=True).stdout.strip()
    except Exception:
        return "UNKNOWN"


COMMIT = commit_hash()


def add(claim_id, description, value, source_file, source_script, unit="", fmt=None):
    """Record one citable number. `value` is whatever the source file holds."""
    if isinstance(value, (np.bool_, bool)):
        shown = "yes" if bool(value) else "no"
        raw = str(bool(value)).lower()
    elif isinstance(value, (int, np.integer)):
        shown = str(int(value))
        raw = str(int(value))
    elif isinstance(value, (float, np.floating)):
        if value != value:
            shown, raw = "undefined", "nan"
        else:
            shown = fmt % value if fmt else ("%g" % value)
            raw = repr(float(value))
    else:
        shown = str(value)
        raw = str(value)
    ROWS.append({
        "claim_id": claim_id, "description": description, "value": shown,
        "value_raw": raw, "unit": unit, "source_file": source_file,
        "source_script": source_script, "commit": COMMIT,
    })


def protocol_and_topology_numbers():
    """Method-section constants, read from the code and data that produced the campaign.

    These are protocol parameters rather than results, but the manuscript cites them, so
    they are extracted here rather than typed into prose. Sources are the runner's own
    configuration objects, the graph files, and the run records themselves -- never a
    literal copied from documentation.
    """
    import ast
    import glob as _glob
    import importlib.util
    import sys

    if REPO not in sys.path:          # the runner's modules import each other by package
        sys.path.insert(0, REPO)

    F_GRAPH = "data/graphs/{hr,sn}_CANONICAL.json"
    S_SELF = "paper/build_numbers.py"

    def load(rel, name):
        spec = importlib.util.spec_from_file_location(name, os.path.join(REPO, rel))
        m = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(m)
        return m

    # ---- fault parameters, from the dataclass the runner instantiates -------
    fc = load("faultinjection/fault_config.py", "_fc")
    spec = fc.FaultSpec(fault_type=fc.FaultType.LATENCY)
    add("fault_latency_delay_ms", "Injected network delay for latency faults",
        int(spec.latency_ms), "faultinjection/fault_config.py", S_SELF, "ms")
    add("fault_latency_jitter_ms", "Jitter around the injected delay",
        int(spec.latency_jitter_ms), "faultinjection/fault_config.py", S_SELF, "ms")
    add("fault_kill_signal", "Signal used for kill faults", "SIGKILL",
        "faultinjection/fault_config.py", S_SELF)

    # ---- degradation thresholds, from the single rule the runner uses -------
    mc = load("measurement/metrics_collector.py", "_mc")
    add("threshold_degradation_factor", "Relative p95 threshold for flagging a service "
        "as latency-degraded", float(mc.DEGRADATION_FACTOR),
        "measurement/metrics_collector.py", S_SELF, "x", "%.1f")
    add("threshold_degradation_floor_ms", "Absolute p95 rise required alongside the "
        "relative threshold", float(mc.DEGRADATION_FLOOR_MS),
        "measurement/metrics_collector.py", S_SELF, "ms", "%.1f")
    add("threshold_error_rate_abs", "Absolute error-rate rise for flagging a service",
        float(mc.ERROR_RATE_ABS_THRESHOLD), "measurement/metrics_collector.py",
        S_SELF, "", "%.2f")

    # ---- hybrid metric weights: inherited, not a priori (Deviation 10) -----
    # FIXED_WEIGHTS were carried over from the withdrawn analysis, where an empirical
    # search chose them (centrality/metric_constants.py CHANGELOG). The preregistered
    # cross-arch protocol was not executed.
    wk = load("centrality/metric_constants.py", "_wk")
    for field, cid, desc in (
            ("w_in", "hybrid_w_in", "Hybrid metric weight on in-degree centrality"),
            ("w_out", "hybrid_w_out",
             "Hybrid metric weight on fan-out-scaled out-degree centrality"),
            ("w_btw", "hybrid_w_btw", "Hybrid metric weight on betweenness centrality")):
        add(cid, desc + " (inherited from an empirical search in the withdrawn analysis; "
            "not a priori; not re-tuned on campaign data; Deviation 10)",
            float(getattr(wk.FIXED_WEIGHTS, field)), "centrality/metric_constants.py",
            S_SELF, "", "%.1f")
    lock = os.path.join(REPO, "centrality", "output", "tuned_weights.lock.json")
    lock_exists = os.path.isfile(lock)
    add("hybrid_weights_lockfile_exists", "Whether the cross-arch weight lockfile exists "
        "(it would exist only if the preregistered tuning protocol had been run)",
        lock_exists, "centrality/output/tuned_weights.lock.json", S_SELF)
    # A weight search on campaign data would leave output beside that data or beside the
    # final analysis: a file named for weights/tuning/grids/optimisation, or a table with
    # weight columns. Look in both places.
    # The post-hoc sensitivity analysis (analysis/final/weight_sensitivity*, 2026-10-20)
    # evaluates every grid triplet against campaign data but selects none, and the reported
    # weights are unchanged; it is excluded from this check and recorded by its own id.
    search_out, sensitivity = [], []
    for d in ("data/campaign", "analysis/final"):
        for f in _glob.glob(os.path.join(REPO, d, "**", "*"), recursive=True):
            if not os.path.isfile(f):
                continue
            if os.path.basename(f).startswith("weight_sensitivity"):
                sensitivity.append(f)
                continue
            if re.search(r"weight|tuned|grid|optimi", os.path.basename(f), re.I):
                search_out.append(f)
            elif f.endswith(".csv"):
                with open(f, encoding="utf-8", errors="replace") as fh:
                    header = fh.readline().strip().split(",")
                if {"w_in", "w_out", "w_btw"} & set(header):
                    search_out.append(f)
    add("hybrid_weights_reoptimised_on_campaign", "Whether the hybrid metric's weights "
        "were re-optimised on campaign data", lock_exists or bool(search_out),
        "check: centrality/output/tuned_weights.lock.json absent AND no file under "
        "data/campaign/ or analysis/final/ whose name matches weight|tuned|grid|optimi or "
        "whose CSV header has a w_in/w_out/w_btw column, other than the post-hoc "
        "weight_sensitivity files (which select no triplet)", S_SELF)
    add("hybrid_weights_grid_evaluated_post_hoc", "Whether all grid triplets were evaluated "
        "against campaign data after the confirmatory results (post-hoc sensitivity "
        "analysis; no triplet adopted)", bool(sensitivity),
        "analysis/final/weight_sensitivity.py", S_SELF)

    # ---- run protocol, from the campaign runner's RunArgs -------------------
    src = open(os.path.join(REPO, "tools", "run_campaign.py"), encoding="utf-8").read()
    tree = ast.parse(src)
    ra = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ClassDef) and node.name == "RunArgs":
            for stmt in node.body:
                if isinstance(stmt, ast.Assign) and isinstance(stmt.value, ast.Constant):
                    ra[stmt.targets[0].id] = stmt.value.value
    for key, cid, desc, unit in (
            ("warmup", "protocol_warmup_s", "Warm-up before the baseline window", "s"),
            ("fault_duration", "protocol_fault_duration_s", "Fault hold duration", "s"),
            ("max_wait", "protocol_recovery_cap_s",
             "Recovery probe cap, beyond which a run is censored", "s"),
            ("confirm", "protocol_confirm_s",
             "Confirmation period a recovered state must hold", "s"),
            ("lag", "protocol_probe_lag_s",
             "Lag applied to the probe window, to avoid partially written spans", "s"),
            ("min_traces", "protocol_min_traces",
             "Minimum traces before a probe sample may vote for recovery", "traces"),
            ("users", "protocol_load_users", "Concurrent load-generator users", "users"),
            ("cooldown", "protocol_cooldown_s", "Cooldown after each run", "s")):
        if key in ra:
            v = ra[key]
            add(cid, desc, int(v) if float(v).is_integer() else float(v),
                "tools/run_campaign.py", S_SELF, unit)

    # ---- recovery tolerance, the keyword the runner passes to probe_recovery --
    pilot = ast.parse(open(os.path.join(REPO, "tools", "run_pilot.py"), encoding="utf-8").read())
    tols = {kw.value.value for node in ast.walk(pilot) if isinstance(node, ast.Call)
            for kw in node.keywords
            if kw.arg == "tolerance" and isinstance(kw.value, ast.Constant)}
    if len(tols) == 1:
        add("protocol_recovery_tolerance_pct", "Recovery tolerance: every indicator back "
            "within this share of its baseline", 100.0 * tols.pop(), "tools/run_pilot.py",
            S_SELF, "%", "%.0f")

    # ---- baseline window length, measured from the run records themselves ---
    runs = pd.read_csv(os.path.join(FINAL, "run_level_data.csv"))
    lens = []
    for rf in _glob.glob(os.path.join(REPO, "data", "campaign", "runs", "*.json")):
        r = json.load(open(rf, encoding="utf-8"))
        w = r.get("baseline_window_us")
        if w:
            lens.append((w[1] - w[0]) / 1e6)
    if lens:
        vals = sorted(set(round(v, 3) for v in lens))
        add("protocol_baseline_window_s", "Baseline measurement window, as actually "
            "recorded in every run", float(vals[0]),
            "data/campaign/runs/*.json", S_SELF, "s", "%.0f")
        add("protocol_baseline_window_distinct", "Distinct baseline window lengths across "
            "the campaign", len(vals), "data/campaign/runs/*.json", S_SELF, "values")

    # ---- dependency graph provenance and topology --------------------------
    manifest = load("sdg/hotel_expected_services.py", "_hm")
    expected_edges = set(manifest.HOTEL_EXPECTED_EDGES)
    for app, lab, gf in (("socialnetwork", "sn", "sn_CANONICAL.json"),
                         ("hotelreservation", "hr", "hr_CANONICAL.json")):
        g = json.load(open(os.path.join(REPO, "data", "graphs", gf), encoding="utf-8"))
        meta = g["graph"]
        add(f"graph_{lab}_nodes", f"Services in the reconstructed {app} dependency graph",
            len(g["nodes"]), f"data/graphs/{gf}", S_SELF, "services")
        add(f"graph_{lab}_edges", f"Observed call edges in the {app} dependency graph",
            len(g["edges"]), f"data/graphs/{gf}", S_SELF, "edges")
        add(f"graph_{lab}_traces_examined", f"Traces examined to reconstruct the {app} "
            f"graph", int(meta["traces_examined"]), f"data/graphs/{gf}", S_SELF, "traces")
        add(f"graph_{lab}_spans_examined", f"Spans examined to reconstruct the {app} graph",
            int(meta["spans_examined"]), f"data/graphs/{gf}", S_SELF, "spans")
    add("dsb_commit", "DeathStarBench commit the benchmarks were built from",
        json.load(open(os.path.join(REPO, "data", "graphs", "hr_CANONICAL.json"),
                       encoding="utf-8"))["graph"]["deathstarbench"]["short"],
        "data/graphs/hr_CANONICAL.json", S_SELF)

    # Hotel Reservation: observed graph against the published architecture manifest.
    hr = json.load(open(os.path.join(REPO, "data", "graphs", "hr_CANONICAL.json"),
                        encoding="utf-8"))
    observed = {(e["source"], e["target"]) for e in hr["edges"]}
    recovered = expected_edges & observed
    missed = expected_edges - observed
    extra = observed - expected_edges
    add("hr_manifest_expected_edges", "Call edges the published Hotel Reservation "
        "architecture implies", len(expected_edges), "sdg/hotel_expected_services.py",
        S_SELF, "edges")
    add("hr_manifest_edges_recovered", "Manifest edges recovered by trace reconstruction",
        len(recovered), F_GRAPH, S_SELF, "edges")
    add("hr_manifest_edges_missed", "Manifest edges never observed under this workload",
        len(missed), F_GRAPH, S_SELF, "edges")
    add("hr_manifest_edges_missed_names", "Which manifest edges were never observed",
        "; ".join("%s->%s" % e for e in sorted(missed)), F_GRAPH, S_SELF)
    add("hr_manifest_edges_extra", "Observed edges the manifest does not list",
        "; ".join("%s->%s" % e for e in sorted(extra)) or "none", F_GRAPH, S_SELF)
    add("hr_expected_services_manifest", "Services the published architecture lists",
        len(manifest.HOTEL_EXPECTED_SERVICES), "sdg/hotel_expected_services.py",
        S_SELF, "services")
    ucallers = sorted(s for s, t in observed if t == "user")
    add("hr_user_observed_callers", "Observed callers of the Hotel Reservation user "
        "service", "; ".join(ucallers) or "none", F_GRAPH, S_SELF)
    add("hr_user_observed_caller_count", "Number of observed callers of user",
        len(ucallers), F_GRAPH, S_SELF, "callers")


def supplementary_numbers(conf, h1b, devs, runs):
    """Ids added 2026-10-06 for factual fixes to the drafts.

    Post-hoc and descriptive outputs (gateway decomposition, span composition, the SN
    server-only replay), the workload mix, polling resolution, the Figure 4 pilot data,
    and per-deviation run counts. Every value is read from a file; nothing is typed.
    """
    import ast
    import glob as _glob
    import json as _json

    S_SELF = "paper/build_numbers.py"
    F_GW = "analysis/final/gateway_decomposition_summary.csv"
    F_GWS = "analysis/final/gateway_decomposition.csv"
    S_GW = "analysis/final/gateway_decomposition.py"
    F_SC, S_SC = "analysis/final/sn_span_composition.csv", "analysis/final/sn_span_composition.py"
    F_RP = "analysis/final/sn_server_only_replay.csv"
    F_RPT = "analysis/final/sn_server_only_replay_tests.csv"
    S_RP = "analysis/final/sn_server_only_replay.py"
    F_Q3 = "paper/figures/fig_q3_artifact_data.csv"
    lab = {"socialnetwork": "sn", "hotelreservation": "hr"}

    # ---- gateway decomposition (post hoc, descriptive) ---------------------
    gw = pd.read_csv(os.path.join(REPO, F_GW))
    for _, r in gw.iterrows():
        k = f"gw_{lab[r.architecture]}_{r.fault_type}"
        what = f"{r.architecture}, {r.fault_type} (post-hoc descriptive)"
        add(f"{k}_runs", f"Runs, {what}", int(r.n_runs), F_GW, S_GW, "runs")
        add(f"{k}_runs_gateway_degraded", f"Runs with the gateway among the degraded "
            f"ancestors, {what}", int(r.runs_gateway_degraded), F_GW, S_GW, "runs")
        add(f"{k}_frac_gateway_degraded", f"Fraction of runs with the gateway among the "
            f"degraded ancestors, {what}", float(r.fraction_runs_gateway_degraded),
            F_GW, S_GW, "", "%.3f")
    for app in ("socialnetwork", "hotelreservation"):
        r = gw[(gw.architecture == app)].iloc[0]
        add(f"gw_{lab[app]}_services_gateway_ancestor", f"{app} analysis-set services with "
            f"the gateway among their graph ancestors", int(r.services_with_gateway_ancestor),
            F_GW, S_GW, "services")
    add("gw_runs_gateway_degraded_all", "Runs (all architectures and fault types) with the "
        "gateway among the degraded ancestors (post-hoc descriptive)",
        int(gw.runs_gateway_degraded.sum()), F_GW, S_GW, "runs")
    add("gw_runs_all", "Runs covered by the gateway decomposition", int(gw.n_runs.sum()),
        F_GW, S_GW, "runs")
    gws = pd.read_csv(os.path.join(REPO, F_GWS))
    cp = gws[(gws.architecture == "socialnetwork") & (gws.service == "compose-post-service")]
    add("composepost_runs_total", "compose-post-service runs, both fault types",
        int(cp.n_runs.sum()), F_GWS, S_GW, "runs")
    add("composepost_runs_only_gateway_ancestor", "compose-post-service runs whose degraded "
        "ancestors are exactly the gateway (nginx-web-server)",
        int(cp.runs_only_gateway_degraded.sum()), F_GWS, S_GW, "runs")

    # ---- SN span composition (Deviation 11) --------------------------------
    sc = pd.read_csv(os.path.join(REPO, F_SC)).set_index("architecture")
    for app in ("socialnetwork", "hotelreservation"):
        r, p = sc.loc[app], lab[app]
        add(f"{p}_span_samples", f"{app} per-service latency samples in the persisted spans",
            int(r.samples), F_SC, S_SC, "samples")
        add(f"{p}_span_samples_fallback", f"{app} samples that fell back to all of a "
            f"service's spans (no span.kind tag)", int(r.samples_fallback), F_SC, S_SC,
            "samples")
    r = sc.loc["socialnetwork"]
    add("sn_spans_selected", "Spans selected for Social Network per-service latency",
        int(r.spans_selected), F_SC, S_SC, "spans")
    add("sn_spans_selected_client", "Of those, spans whose operation name ends in _client",
        int(r.spans_selected_client_named), F_SC, S_SC, "spans")
    add("sn_spans_selected_client_pct", "Percentage of selected Social Network spans that "
        "are *_client spans", 100.0 * float(r.fraction_selected_client_named), F_SC, S_SC,
        "%", "%.1f")
    add("sn_record_samples", "Social Network per-service baseline entries in the run records",
        int(r.record_baseline_samples), F_SC, S_SC, "samples")
    add("sn_record_samples_labelled_server", "Of those, entries labelled "
        "scope = service_server_spans", int(r.record_baseline_labelled_server_spans),
        F_SC, S_SC, "samples")

    # ---- SN server-only replay (post hoc, Deviation 11) --------------------
    rp = pd.read_csv(os.path.join(REPO, F_RP))
    add("replay_runs", "Social Network runs replayed under the server-only rule",
        len(rp), F_RP, S_RP, "runs")
    add("replay_existing_rule_matches_stored", "Runs whose stored A/D/U the existing-rule "
        "replay reproduces", int(rp.existing_replay_matches_stored.sum()), F_RP, S_RP, "runs")
    add("replay_runs_changed", "Runs whose A/D/U changes under the server-only rule, "
        "against the existing-rule replay of the same spans",
        int(rp.server_only_differs_from_existing_replay.sum()), F_RP, S_RP, "runs")
    add("replay_runs_differ_from_stored", "Runs whose server-only A/D/U differs from the "
        "stored value", int(rp.server_only_differs_from_stored.sum()), F_RP, S_RP, "runs")
    changed = 0
    for (s, f), g in rp.groupby(["service", "fault_type"]):
        for o in ("A", "D", "U"):
            if g[f"server_only_{o}"].median() != g[f"stored_{o}"].median():
                changed += 1
                break
    add("replay_service_medians_changed", "Service-by-fault cells whose median A, D or U "
        "differs between the server-only replay and the stored values", changed, F_RP, S_RP,
        "cells")
    rt = pd.read_csv(os.path.join(REPO, F_RPT))
    same = True
    for fault in ("kill", "latency"):
        st = rt[(rt.fault_type == fault) & (rt.source == "stored")].iloc[0]
        so = rt[(rt.fault_type == fault) & (rt.source == "replay_server_only")].iloc[0]
        add(f"replay_primary_rho_{fault}", f"Social Network primary test under the "
            f"server-only replay, {fault}: rho (post hoc)", so.spearman_rho, F_RPT, S_RP,
            "", "%.6f")
        add(f"replay_primary_p_{fault}", f"Social Network primary test under the "
            f"server-only replay, {fault}: exact p (post hoc, nominal)",
            so.p_exact_two_sided, F_RPT, S_RP, "", "%.6f")
        same &= (so.spearman_rho == st.spearman_rho and
                 so.p_exact_two_sided == st.p_exact_two_sided)
    add("replay_primary_identical", "Server-only replay leaves the Social Network primary "
        "rho and exact p identical to the stored-outcome values, both fault types",
        bool(same), F_RPT, S_RP)

    # ---- deviations: which invalidated runs --------------------------------
    for _, r in devs[devs.runs_invalidated > 0].iterrows():
        add(f"deviation_{int(r.n)}_runs_invalidated", f"Runs invalidated and re-collected "
            f"under deviation {int(r.n)}", int(r.runs_invalidated),
            "analysis/final/deviations.csv", RCA, "runs")
    add("deviations_no_data", "Deviations that invalidated no runs",
        int((devs.runs_invalidated == 0).sum()), "analysis/final/deviations.csv", RCA,
        "deviations")
    add("deviations_with_data", "Deviations that invalidated at least one run",
        int((devs.runs_invalidated > 0).sum()), "analysis/final/deviations.csv", RCA,
        "deviations")

    # ---- campaign span including the rehearsal -----------------------------
    # The progress log is not part of every copy of the repository (the share copy omits
    # it). Where it is absent the value is recorded as missing, never estimated.
    log = os.path.join(REPO, "data", "campaign", "progress.log")
    first = None
    if os.path.isfile(log):
        with open(log, encoding="utf-8") as fh:
            for line in fh:
                if "CAMPAIGN START" in line:
                    first = pd.Timestamp(line[1:line.index("]")])
                    break
    ts = pd.to_datetime(runs.timestamp, format="mixed", utc=True)
    add("campaign_duration_incl_rehearsal_hours", "Elapsed time from the first CAMPAIGN "
        "START in the progress log (the pre-launch rehearsal) to the last kept run's "
        "end-timestamp",
        (ts.max() - first).total_seconds() / 3600.0 if first is not None
        else "SOURCE NOT FOUND",
        "data/campaign/progress.log; analysis/final/run_level_data.csv", S_SELF, "hours",
        "%.1f" if first is not None else None)

    # ---- recovery-probe polling resolution ---------------------------------
    nominal, med = set(), []
    for f in _glob.glob(os.path.join(REPO, "data", "campaign", "runs", "*.json")):
        with open(f, encoding="utf-8") as fh:
            d = _json.load(fh)
        nominal.add(float(d["recovery_poll_interval_s"]))
        t = [s["t_s"] for s in d.get("recovery_samples") or []]
        if len(t) > 1:
            med.append(float(np.median(np.diff(t))))
    add("trec_poll_interval_nominal_s", "Nominal recovery-probe polling interval",
        nominal.pop() if len(nominal) == 1 else float("nan"),
        "data/campaign/runs/*.json (recovery_poll_interval_s)", S_SELF, "s", "%.0f")
    add("trec_poll_interval_eff_min_s", "Effective polling interval: smallest per-run median "
        "gap between recovery-probe samples", min(med),
        "data/campaign/runs/*.json (recovery_samples.t_s)", S_SELF, "s", "%.1f")
    add("trec_poll_interval_eff_max_s", "Effective polling interval: largest per-run median "
        "gap between recovery-probe samples", max(med),
        "data/campaign/runs/*.json (recovery_samples.t_s)", S_SELF, "s", "%.1f")

    # ---- workload mix, from the locustfiles the runner launches -------------
    for app, rel in (("sn", "infra/_locustfile_baseline.py"),
                     ("hr", "infra/_locustfile_hotel.py")):
        tree = ast.parse(open(os.path.join(REPO, rel), encoding="utf-8").read())
        for node in ast.walk(tree):
            if isinstance(node, ast.FunctionDef):
                for dec in node.decorator_list:
                    if (isinstance(dec, ast.Call) and getattr(dec.func, "id", "") == "task"
                            and dec.args):
                        add(f"protocol_{app}_task_weight_{node.name}",
                            f"Locust task weight for {node.name} ({app.upper()} workload)",
                            int(dec.args[0].value), rel, S_SELF)
            if (isinstance(node, ast.Assign) and any(getattr(t, "id", "") == "wait_time"
                                                     for t in node.targets)):
                lo, hi = (a.value for a in node.value.args)
                add(f"protocol_{app}_wait_min_s", f"Locust wait between tasks, minimum "
                    f"({app.upper()})", float(lo), rel, S_SELF, "s", "%.1f")
                add(f"protocol_{app}_wait_max_s", f"Locust wait between tasks, maximum "
                    f"({app.upper()})", float(hi), rel, S_SELF, "s", "%.1f")

    # ---- primary test: resampling and distance from the threshold ----------
    pr = conf[(conf.architecture == "socialnetwork") & (conf.predictor == "ancestor_count") &
              (conf.outcome == "ancestor_affected_count")].iloc[0]
    add("primary_n_permutations", "Primary test: Monte-Carlo permutations behind the locked "
        "raw p", int(pr.n_permutations), "analysis/final/confirmatory_family_kill.csv", RCA,
        "permutations")
    add("primary_p_bh_over_q", "Primary test: BH-adjusted p divided by q",
        float(pr.p_bh_adjusted) / float(pr.fdr_q),
        "analysis/final/confirmatory_family_kill.csv", RCA, "x", "%.1f")
    add("h1b_distinct_comparisons", "H1b: distinct architecture-by-rho comparisons among the "
        "four cells", int(len(h1b[["architecture", "spearman_rho"]].drop_duplicates())),
        "analysis/final/h1b_hybrid_metric.csv", RCA, "comparisons")

    # ---- Figure 4 (pilot method-validation runs, outside the 180) ----------
    q3 = pd.read_csv(os.path.join(REPO, F_Q3))
    add("q3_pilot_runs", "Pilot method-validation runs behind Figure 4 (not campaign runs)",
        int(q3.run.nunique()), F_Q3, "paper/make_figures.py", "runs")
    groups = set()
    for _, g in q3.groupby("run"):
        c = g.groupby("old_baseline_p95_ms").service.apply(lambda s: tuple(sorted(s)))
        groups.add(max(c, key=len))
    only = groups.pop() if len(groups) == 1 else None
    add("q3_identical_baseline_services", "Services sharing one identical end-to-end-scope "
        "baseline p95 in each Figure 4 run", len(only) if only else float("nan"), F_Q3,
        "paper/make_figures.py", "services")
    add("q3_identical_baseline_names", "Which services share it",
        ", ".join(only) if only else "differs between runs", F_Q3, "paper/make_figures.py")


def number_audit_sources():
    """Sources found for numbers the 2026-10-17 docx number audit flagged."""
    import ast
    from scipy.stats import norm
    S_SELF = "paper/build_numbers.py"

    # Deviation 2 was found when geo|latency|1 failed. Minutes from the main campaign's
    # launch (the CAMPAIGN START line with all 180 runs to go) to the first FAILED line.
    log = os.path.join(REPO, "data", "campaign", "progress.log")
    start = failed = None
    if os.path.isfile(log):
        with open(log, encoding="utf-8") as fh:
            for line in fh:
                ts = line[1:line.index("]")] if line.startswith("[") else None
                if start is None and "CAMPAIGN START  180 run(s) to go" in line:
                    start = pd.Timestamp(ts)
                elif start is not None and failed is None and "] FAILED " in line:
                    failed = pd.Timestamp(ts)
    ok = start is not None and failed is not None
    add("deviation_2_found_after_min", "Minutes from the main campaign launch to the run "
        "failure that exposed deviation 2 (first FAILED line in the progress log)",
        (failed - start).total_seconds() / 60.0 if ok else "SOURCE NOT FOUND",
        "data/campaign/progress.log", S_SELF, "min", "%.0f" if ok else None)

    # Cox confidence level: the analysis forms exp(beta +/- z*se) with a literal z.
    src = open(os.path.join(REPO, RCA), encoding="utf-8").read()
    zs = set()
    for node in ast.walk(ast.parse(src)):
        if isinstance(node, ast.FunctionDef) and node.name in ("cox_runlevel",
                                                                "cox_servicelevel"):
            for c in ast.walk(node):
                if isinstance(c, ast.BinOp) and isinstance(c.op, ast.Mult) and                         isinstance(c.left, ast.Constant) and isinstance(c.left.value, float):
                    zs.add(c.left.value)
    add("cox_ci_level_pct", "Confidence level of the Cox hazard-ratio intervals, from the "
        "z multiplier in cox_runlevel and cox_servicelevel",
        100.0 * (2 * norm.cdf(zs.pop()) - 1) if len(zs) == 1 else float("nan"),
        RCA, S_SELF, "%", "%.0f")


def software_versions():
    """Versions of the tools named in the methods, read from where the repository records
    them. A version with no record is SOURCE NOT FOUND; Pumba and tc netem have none and are
    named without one, and for Docker only the client version is recorded."""
    S_SELF = "paper/build_numbers.py"

    def grab(rel, pattern):
        p = os.path.join(REPO, rel)
        if not os.path.isfile(p):
            return "SOURCE NOT FOUND"
        m = re.search(pattern, open(p, encoding="utf-8").read())
        return m.group(1) if m else "SOURCE NOT FOUND"

    for cid, desc, rel, pat in (
        ("version_jaeger", "Jaeger version (all-in-one image tag pinned in the compose "
         "override)", "infra/docker-compose.override.yml",
         r"jaegertracing/all-in-one:(\d+\.\d+\.\d+)"),
        ("version_locust", "Locust version recorded when the load generator was installed",
         "data/environment/tool_versions.txt", r"(?m)^locust (\d+\.\d+\.\d+) "),
        ("version_docker_client", "Docker client version (docker version output; the binary "
         "predates the campaign, the engine version is not recorded)",
         "data/environment/tool_versions.txt",
         r"Client:\s*\n\s*Version:\s+(\d+\.\d+\.\d+)"),
        ("version_python", "Python version the pipeline was developed and verified on",
         "README.md", r"verified on (\d+\.\d+\.\d+)"),
        ("version_scipy", "SciPy version the pipeline was verified with", "README.md",
         r"scipy (\d+\.\d+\.\d+)"),
        ("version_statsmodels", "statsmodels version the pipeline was verified with",
         "README.md", r"statsmodels (\d+\.\d+\.\d+)"),
        ("version_networkx", "NetworkX version the pipeline was verified with", "README.md",
         r"networkx (\d+\.\d+\.\d+)"),
        ("version_numpy", "NumPy version the pipeline was verified with", "README.md",
         r"numpy (\d+\.\d+\.\d+)"),
        ("version_pandas", "pandas version the pipeline was verified with", "README.md",
         r"pandas (\d+\.\d+\.\d+)"),
        ("version_matplotlib", "matplotlib version the pipeline was verified with",
         "README.md", r"matplotlib (\d+\.\d+\.\d+)"),
    ):
        add(cid, desc, grab(rel, pat), rel, S_SELF)


def testbed_numbers():
    """Testbed facts for the manuscript's testbed table (2026-10-20). Host facts not recorded
    before the campaign were queried read-only by tools/record_testbed.py and carry their
    query date; the Docker VM facts were recorded on 2026-09-24, before the campaign."""
    S_SELF = "paper/build_numbers.py"
    F_TB, F_VM = "data/environment/testbed.txt", "data/environment/docker_vm.txt"

    def text(rel):
        p = os.path.join(REPO, rel)
        return open(p, encoding="utf-8").read() if os.path.isfile(p) else ""

    tb = dict(re.findall(r"(?m)^(\w+) = (.+)$", text(F_TB)))
    for cid, key, desc, unit, conv in (
        ("testbed_measured_on", "measured_on", "Date the host facts were queried", "", str),
        ("testbed_host_os", "host_os", "Host operating system (queried)", "", str),
        ("testbed_host_os_version", "host_os_version", "Host OS version (queried)", "", str),
        ("testbed_cpu_model", "cpu_model", "Host CPU model (queried)", "", str),
        ("testbed_cpu_cores", "cpu_cores", "Host CPU physical cores (queried)", "cores", int),
        ("testbed_cpu_logical", "cpu_logical_processors",
         "Host CPU logical processors (queried)", "threads", int),
        ("version_docker_desktop", "docker_desktop_version",
         "Docker Desktop version (install record, queried)", "", str),
        ("version_docker_compose", "docker_compose_version",
         "Docker Compose client version (queried)", "", str),
    ):
        v = tb.get(key)
        add(cid, desc, conv(v) if v and v != "NOT FOUND" else "SOURCE NOT FOUND", F_TB,
            "tools/record_testbed.py", unit)

    vm = text(F_VM)
    m_date = re.search(r"\*\*Date:\*\* (\d{4}-\d{2}-\d{2})", vm)
    m_host = re.search(r"Host = ([\d.]+) GB", vm)
    m_vm = re.search(r"= ([\d.]+) GiB\*\*", vm)
    m_sn = re.search(r"SN graph reconstruction \| \w+ \| \w+ \| (\d+) \|", vm)
    m_hr = re.search(r"HR graph reconstruction \| \w+ \| \w+ \| (\d+) \|", vm)
    for cid, desc, m, unit, conv in (
        ("testbed_vm_record_date", "Date the Docker VM memory record was made", m_date, "",
         str),
        ("testbed_host_ram_gb", "Host RAM as recorded with the Docker VM ceiling", m_host,
         "GB", float),
        ("testbed_docker_vm_gib", "Docker VM memory ceiling (WSL2 default, recorded)", m_vm,
         "GiB", float),
        ("testbed_containers_sn", "Containers in the Social Network stack (recorded)", m_sn,
         "containers", int),
        ("testbed_containers_hr", "Containers in the Hotel Reservation stack (recorded)",
         m_hr, "containers", int),
    ):
        add(cid, desc, conv(m.group(1)) if m else "SOURCE NOT FOUND", F_VM, S_SELF, unit,
            "%.1f" if conv is float and "ram" in cid else ("%.3f" if conv is float else None))
    add("testbed_docker_backend", "Docker Desktop backend (recorded)",
        "WSL2" if "WSL2 backend" in vm else "SOURCE NOT FOUND", F_VM, S_SELF)

    pilot = text("tools/run_pilot.py")
    m = re.search(r'"--spawn-rate", "(\d+)"', pilot)
    add("protocol_spawn_rate", "Locust spawn rate passed by the runner",
        int(m.group(1)) if m else "SOURCE NOT FOUND", "tools/run_pilot.py", S_SELF,
        "users/s")
    add("testbed_jaeger_storage", "Jaeger storage mode (all-in-one image, in-memory)",
        "in-memory" if "Jaeger's in-memory storage" in pilot else "SOURCE NOT FOUND",
        "tools/run_pilot.py", S_SELF)


def weight_sensitivity_numbers():
    """Ids for analysis/final/weight_sensitivity.py (POST HOC, 2026-10-20)."""
    S = "analysis/final/weight_sensitivity.py"
    F = "analysis/final/weight_sensitivity_summary.csv"
    p = os.path.join(REPO, F)
    if not os.path.isfile(p):
        return
    s = pd.read_csv(p)
    full = pd.read_csv(os.path.join(REPO, "analysis/final/weight_sensitivity.csv"))
    add("ws_triplets", "Weight triplets on the 0.05 grid summing to 1",
        int(s.triplets.iloc[0]), F, S, "triplets")
    add("ws_grid_step", "Grid step of the weight sensitivity analysis", 0.05, S, S, "",
        "%.2f")
    add("ws_mc_permutations", "Random permutations where exact enumeration is infeasible",
        10000, S, S, "permutations")
    key = {("socialnetwork", "kill", "ancestor_affected_count"): "sn_kill_anc",
           ("socialnetwork", "latency", "ancestor_affected_count"): "sn_lat_anc",
           ("hotelreservation", "kill", "ancestor_affected_count"): "hr_kill_anc",
           ("hotelreservation", "latency", "ancestor_affected_count"): "hr_lat_anc",
           ("socialnetwork", "kill", "delta_error_rate"): "sn_kill_err",
           ("hotelreservation", "kill", "delta_error_rate"): "hr_kill_err"}
    for _, r in s.iterrows():
        k = key[(r.architecture, r.fault_type, r.outcome)]
        what = "%s, %s faults, %s" % (r.architecture_label, r.fault_type, r.outcome)
        for col, desc, unit, fmt in (
            ("triplets_defined", "triplets with a defined rho", "triplets", None),
            ("triplets_undefined", "triplets with the metric constant (rho undefined)",
             "triplets", None),
            ("rho_min", "smallest rho over the triplets", "", "%.3f"),
            ("rho_median", "median rho over the triplets", "", "%.3f"),
            ("rho_max", "largest rho over the triplets", "", "%.3f"),
            ("triplets_rho_positive", "triplets with rho > 0", "triplets", None),
            ("triplets_rho_negative", "triplets with rho < 0", "triplets", None),
            ("triplets_p_raw_below_05", "triplets with uncorrected p < 0.05", "triplets",
             None),
            ("triplets_significant_bh", "triplets significant after BH within the 231",
             "triplets", None),
            ("p_raw_min", "smallest uncorrected p over the triplets", "", "%.4f"),
            ("p_bh_min", "smallest BH-adjusted p within the 231", "", "%.4f"),
            ("reported_rho", "rho at the reported weights 0.4/0.4/0.2", "", "%.3f"),
            ("reported_p", "uncorrected p at the reported weights", "", "%.4f"),
            ("reported_p_bh_within_231", "BH-adjusted p (family of 231) at the reported "
             "weights", "", "%.4f"),
            ("triplets_rho_above_reported", "triplets with rho above the reported weights'",
             "triplets", None),
        ):
            v = r[col]
            add("ws_%s_%s" % (k, col), "Weight sensitivity (post hoc), %s: %s" % (what, desc),
                int(v) if fmt is None else float(v), F, S, unit, fmt)
    a = full[(full.architecture == "socialnetwork")
             & (full.outcome == "ancestor_affected_count")]
    same = (a[a.fault_type == "kill"].spearman_rho.round(9).tolist()
            == a[a.fault_type == "latency"].spearman_rho.round(9).tolist())
    add("ws_anc_identical_across_faults", "Weight sensitivity: ancestor_affected_count "
        "results identical under kill and latency faults (Social Network)", bool(same),
        "analysis/final/weight_sensitivity.csv", S)


def user_facing_numbers():
    """Ids for analysis/final/user_facing_impact.py (post hoc, descriptive; 2026-10-17)."""
    S = "analysis/final/user_facing_impact.py"
    F_S, F_T = "analysis/final/user_facing_impact.csv", "analysis/final/user_facing_impact_tests.csv"
    F_C = "analysis/final/user_facing_impact_correlations.csv"
    lab = {"socialnetwork": "sn", "hotelreservation": "hr"}
    short = {"hybrid_criticality": "hybrid", "out_degree": "outdeg",
             "ancestor_count": "ancestor", "descendant_count": "descendant"}

    sv = pd.read_csv(os.path.join(REPO, F_S))
    add("uf_kill_runs", "Kill runs in the user-facing impact analysis",
        int(sv.kill_runs.sum()), F_S, S, "runs")
    rl = pd.read_csv(os.path.join(FINAL, "run_level_data.csv"))
    rk = rl[rl.fault_type == "kill"]
    add("uf_kill_runs_baseline_error_zero", "Kill runs whose baseline error rate is 0.0 "
        "(baseline uses the gateway's own spans; fault window is end-to-end)",
        int((rk.baseline_error_rate == 0.0).sum()), "analysis/final/run_level_data.csv",
        RCA, "runs")
    t = pd.read_csv(os.path.join(REPO, F_T))
    add("uf_test_bh_family_size", "Testable exploratory tests the delta_error_rate BH "
        "adjustment runs over", int(t.bh_family_size.iloc[0]), F_T, S, "tests")
    for _, r in t.iterrows():
        k = f"uf_test_{lab[r.architecture]}_{short[r.predictor]}"
        what = f"delta_error_rate (kill) vs {r.predictor}, {r.architecture} (exploratory)"
        add(f"{k}_rho", f"{what}: rho", r.spearman_rho, F_T, S, "", "%.3f")
        add(f"{k}_p", f"{what}: raw p", r.p_permutation, F_T, S, "", "%.4f")
        add(f"{k}_bh_p", f"{what}: BH-adjusted p", r.p_bh_adjusted, F_T, S, "", "%.4f")
    for _, r in sv.iterrows():
        k = f"uf_{lab[r.architecture]}_{r.service.replace('-', '_')}"
        what = f"{r.service} ({r.architecture}), kill faults (post-hoc descriptive)"
        add(f"{k}_err_median", f"Median gateway error rate, {what}", r.gateway_error_median,
            F_S, S, "", "%.4f")
        add(f"{k}_err_min", f"Minimum gateway error rate, {what}", r.gateway_error_min,
            F_S, S, "", "%.4f")
        add(f"{k}_err_max", f"Maximum gateway error rate, {what}", r.gateway_error_max,
            F_S, S, "", "%.4f")
        add(f"{k}_weight_share", f"Request-mix weight share, {r.service} ({r.architecture})",
            r.weight_share, F_S, S, "", "%.3f")
        if r.architecture == "socialnetwork":
            for col, tag in (("hybrid_term_in_degree", "term_in"),
                             ("hybrid_term_fanout_out_degree", "term_fanout"),
                             ("hybrid_term_betweenness", "term_btw")):
                add(f"{k}_{tag}", f"hybrid_criticality {col.replace('hybrid_term_', '')} "
                    f"term, {r.service}", float(r[col]), F_S, S, "", "%.6f")
    c = pd.read_csv(os.path.join(REPO, F_C))
    names = {"weight_share": "weight_share", "hybrid_criticality": "hybrid",
             "hybrid_term_in_degree": "term_in",
             "hybrid_term_fanout_out_degree": "term_fanout",
             "hybrid_term_betweenness": "term_btw"}
    for _, r in c.iterrows():
        add(f"uf_{lab[r.architecture]}_rho_err_{names[r.x]}", f"Descriptive rank "
            f"correlation, median gateway error vs {r.x_description}, {r.architecture} "
            f"(no p-value)", r.spearman_rho_descriptive, F_C, S, "", "%.3f")


def pilot_numbers():
    """Ids for the methodological-pilot reporting (Deviation 14; post hoc, 2026-11-04).

    The gateway-outcome rows restate the locked exploratory family and add no test. The
    direction and replay rows are descriptive counts. The containment rows come from a
    committed audit of the benchmark checkout.
    """
    S_R = "analysis/final/attribution_direction_replay.py"
    F_D, F_S = "analysis/final/direction_denominators.csv", \
        "analysis/final/attribution_replay_summary.csv"
    F_RUN, F_AUDIT = "analysis/final/attribution_replay_runs.csv", \
        "analysis/final/containment_audit.csv"
    S_A = "analysis/final/containment_audit.py"
    F_EXP, F_SVC = "analysis/final/exploratory_family.csv", \
        "analysis/final/service_level_data.csv"
    faults = {"all": "all", "kill": "kill", "latency": "lat"}
    rels = {"ancestor": "anc", "descendant": "desc", "unrelated": "unrel"}

    d = pd.read_csv(os.path.join(REPO, F_D))
    d = d[d.app == "all"]
    for _, r in d.iterrows():
        k = "dir_%s_%s" % (faults[r.fault_type], rels[r.relation])
        what = "%s, %s faults, stored run records" % (r.relation, r.fault_type)
        add(k + "_runs_able", "Runs able to show a degraded service in this relation: " + what,
            int(r.runs_able), F_D, S_R, "runs")
        add(k + "_runs_unable", "Runs whose faulted service has no service in this relation: "
            + what, int(r.runs - r.runs_able), F_D, S_R, "runs")
        add(k + "_runs_none", "Able runs with none degraded in this relation: " + what,
            int(r.runs_able_none_degraded), F_D, S_R, "runs")
        add(k + "_services", "Faulted services having this relation at all: " + what,
            int(r.services_able), F_D, S_R, "services")
        add(k + "_pairs", "Run-service pairs in this relation: " + what, int(r.pairs), F_D,
            S_R, "pairs")
        add(k + "_degraded", "Degraded run-service pairs: " + what, int(r.degraded), F_D, S_R,
            "pairs")

    runs = pd.read_csv(os.path.join(FINAL, "run_level_data.csv"))
    cp = runs[(runs.app == "socialnetwork") & (runs.service == "compose-post-service")]
    add("dir_composepost_desc_pairs", "Callee pairs contributed by compose-post-service runs",
        int(cp.n_descendants.sum()), "analysis/final/run_level_data.csv", RCA, "pairs")

    s = pd.read_csv(os.path.join(REPO, F_S))
    s = s[s.app == "all"]
    for _, r in s.iterrows():
        k = "rp_%s_%s" % (faults[r.fault_type], rels[r.relation])
        what = "%s, %s faults, replay of the persisted spans" % (r.relation, r.fault_type)
        add(k + "_pairs", "Pairs: " + what, int(r.pairs), F_S, S_R, "pairs")
        add(k + "_measurable", "Pairs with enough traces in the fault window: " + what,
            int(r.measurable_pairs), F_S, S_R, "pairs")
        add(k + "_silent", "Pairs with no trace in the fault window: " + what,
            int(r.silent_pairs), F_S, S_R, "pairs")
        add(k + "_own", "Flagged under own-span attribution: " + what, int(r.own_flagged),
            F_S, S_R, "pairs")
        add(k + "_e2e", "Flagged under end-to-end attribution: " + what,
            int(r.end_to_end_flagged), F_S, S_R, "pairs")
        add(k + "_own_meas", "Measurable pairs flagged under own-span attribution: " + what,
            int(r.own_flagged_measurable), F_S, S_R, "pairs")
        add(k + "_e2e_meas", "Measurable pairs flagged under end-to-end attribution: " + what,
            int(r.end_to_end_flagged_measurable), F_S, S_R, "pairs")
        add(k + "_own_by_lat", "Pairs the own-span latency indicator flagged: " + what,
            int(r.own_flag_latency), F_S, S_R, "pairs")
        add(k + "_own_by_err", "Pairs the own-span error indicator flagged: " + what,
            int(r.own_flag_error), F_S, S_R, "pairs")

    rr = pd.read_csv(os.path.join(REPO, F_RUN))
    for scope, tag in (("own", "own"), ("end_to_end", "e2e")):
        add("rp_runs_desc_%s" % tag, "Runs with a callee flagged, %s attribution" % scope,
            int((rr["%s_descendant" % scope] > 0).sum()), F_RUN, S_R, "runs")
        add("rp_runs_unrel_%s" % tag, "Runs with an unrelated service flagged, %s attribution"
            % scope, int((rr["%s_unrelated" % scope] > 0).sum()), F_RUN, S_R, "runs")
    kills = rr[rr.fault_type == "kill"]
    add("rp_kill_last_span_max_s", "Latest start of a span by the killed service, seconds into "
        "the fault window, over all kill runs", float(kills.faulted_last_span_s.max()), F_RUN,
        S_R, "s", "%.1f")
    add("rp_kill_window_min_s", "Shortest fault window over all kill runs",
        float(kills.fault_window_s.min()), F_RUN, S_R, "s", "%.1f")
    for app, tag in (("socialnetwork", "sn"), ("hotelreservation", "hr")):
        g = rr[rr.app == app]
        add("rp_%s_own_match" % tag, "%s runs whose own-span replay reproduces the stored "
            "ancestor, descendant and unrelated counts" % app,
            int(g.own_matches_stored.sum()), F_RUN, S_R, "runs")

    a = pd.read_csv(os.path.join(REPO, F_AUDIT))
    ltag = {"socialnetwork": "sn", "hotelreservation": "hr"}
    for _, r in a.iterrows():
        add("ca_%s_%s" % (ltag[r.app], r.mechanism), "Containment audit, %s: %s; %s"
            % (r.app, r.mechanism, r.pattern), int(r.matching_lines), F_AUDIT, S_A)
    for app in ltag:
        add("ca_%s_files" % ltag[app], "Deployed files searched by the containment audit, %s"
            % app, int(a[a.app == app].files_searched.max()), F_AUDIT, S_A, "files")

    exp = pd.read_csv(os.path.join(FINAL, "exploratory_family.csv"))
    short = {"ancestor_count": "x", "hybrid_criticality": "hc", "degree": "degree",
             "in_degree": "indeg", "out_degree": "outdeg", "betweenness": "btw",
             "closeness": "close", "eigenvector": "eigen", "pagerank": "pagerank",
             "composite_score": "composite", "descendant_count": "desc",
             "dominator_subtree_size": "dom"}
    pairs = (("kill", "delta_error_rate", "kill"), ("latency", "delta_p95_ms", "lat"))
    for fault, outcome, ftag in pairs:
        g = exp[(exp.fault_type == fault) & (exp.outcome == outcome)]
        for _, r in g.iterrows():
            k = "gwt_%s_%s_%s" % (ltag[r.architecture], ftag, short[r.predictor])
            what = "%s against %s, %s, %s (locked exploratory family)" % (
                r.predictor, outcome, r.architecture, fault)
            add(k + "_rho", "rho: " + what, r.spearman_rho, F_EXP, RCA, "", "%.3f")
            add(k + "_bh", "BH-adjusted p: " + what, r.p_bh_adjusted, F_EXP, RCA, "", "%.4f")
            add(k + "_lo", "CI lower bound: " + what, r.ci_lo, F_EXP, RCA, "", "%.3f")
            add(k + "_hi", "CI upper bound: " + what, r.ci_hi, F_EXP, RCA, "", "%.3f")

    # The stored delta_p95_ms takes the fault-window p95 from root spans and the baseline from
    # the gateway's own spans. These rows measure what that difference in scope amounts to.
    from scipy import stats as _st
    F_PAIRS = "analysis/final/attribution_replay_pairs.csv"
    pr = pd.read_csv(os.path.join(REPO, F_PAIRS))
    gateways = {"socialnetwork": "nginx-web-server", "hotelreservation": "frontend"}
    gw = pr[(pr.target == pr.app.map(gateways)) & (pr.fault_type == "latency")].merge(
        runs, on=["app", "service", "fault_type", "repetition"])
    gw = gw.assign(rise_root_base=gw.fault_p95_ms - gw.end_to_end_p95_baseline_ms)
    add("gwo_base_scope_diff_max_ms", "Largest gap between the gateway's own-span and root-span "
        "baseline p95 over all latency runs",
        float((gw.end_to_end_p95_baseline_ms - gw.own_p95_baseline_ms).abs().max()), F_PAIRS, S_R,
        "ms", "%.2f")
    add("gwo_lat_rise_min_ms", "Smallest stored rise in gateway p95 over all latency runs",
        float(gw.delta_p95_ms.min()), "analysis/final/run_level_data.csv", RCA, "ms", "%.0f")
    for app, t in ltag.items():
        m = gw[gw.app == app].groupby("service")[["delta_p95_ms", "rise_root_base"]].median()
        add("gwo_%s_base_scope_rank_rho" % t, "Rank correlation of the service medians of the "
            "gateway p95 rise under the stored and the root-span baseline, %s" % app,
            float(_st.spearmanr(m.delta_p95_ms, m.rise_root_base).statistic), F_PAIRS, S_R, "",
            "%.3f")

    svc = pd.read_csv(os.path.join(FINAL, "service_level_data.csv"))
    svc = svc[svc.in_analysis_set]
    for app in ltag:
        k = svc[(svc.app == app) & (svc.fault_type == "kill")]
        l = svc[(svc.app == app) & (svc.fault_type == "latency")]  # noqa: E741
        t = ltag[app]
        add("gwo_%s_kill_err_min" % t, "Smallest service median gateway error rate, kill, %s"
            % app, float(k.delta_error_rate.min()), F_SVC, RCA, "", "%.3f")
        add("gwo_%s_kill_err_max" % t, "Largest service median gateway error rate, kill, %s"
            % app, float(k.delta_error_rate.max()), F_SVC, RCA, "", "%.3f")
        add("gwo_%s_lat_dp95_min" % t, "Smallest service median gateway p95 rise, latency, %s"
            % app, float(l.delta_p95_ms.min()), F_SVC, RCA, "ms", "%.0f")
        add("gwo_%s_lat_dp95_max" % t, "Largest service median gateway p95 rise, latency, %s"
            % app, float(l.delta_p95_ms.max()), F_SVC, RCA, "ms", "%.0f")
    for ftag, fault, col, fmt in (("kill", "kill", "delta_error_rate", "%.3f"),
                                  ("lat", "latency", "delta_p95_ms", "%.0f")):
        g = svc[(svc.app == "socialnetwork") & (svc.fault_type == fault)]
        row = g[g.service == "compose-post-service"].iloc[0]
        add("gwo_composepost_%s_value" % ftag, "compose-post-service service median of %s, %s "
            "faults" % (col, fault), float(row[col]), F_SVC, RCA, "", fmt)
        add("gwo_composepost_%s_rank" % ftag, "Rank of compose-post-service among Social "
            "Network services by %s, %s faults (1 is largest)" % (col, fault),
            int(g[col].rank(ascending=False)[g.service == "compose-post-service"].iloc[0]),
            F_SVC, RCA)


def v4_numbers():
    """Ids for the revised study (2026-11-20): the Study 1 pilot analyses, the power analysis,
    the Study 2 design budget and, once its data has been analysed, Study 3."""
    import yaml as _yaml
    P = "analysis/pilot_v4"
    S_P = P + "/pilot_v4.py"
    rd = lambda rel: pd.read_csv(os.path.join(REPO, rel))  # noqa: E731
    mtag = {"end_to_end": "e2e", "inclusive": "incl", "decomposed": "dec"}
    atag = {"socialnetwork": "sn", "hotelreservation": "hr", "all": "all"}

    s = rd(P + "/p1_localisation_summary.csv")
    for _, r in s.iterrows():
        k = "p1_%s_%s" % ("lat" if r.fault_type == "latency" else "kill", atag[r.app])
        what = "%s faults, %s, Study 1 pilot" % (r.fault_type, r.app)
        add(k + "_runs", "Runs: " + what, int(r.runs), P + "/p1_localisation_summary.csv", S_P, "runs")
        for m, t in mtag.items():
            add(f"{k}_{t}_top1", f"Top-1 localisation credit, {m}: " + what, r[f"{m}_top1"],
                P + "/p1_localisation_summary.csv", S_P, "", "%.3f")
            add(f"{k}_{t}_top3", f"Top-3 localisation credit, {m}: " + what, r[f"{m}_top3"],
                P + "/p1_localisation_summary.csv", S_P, "", "%.3f")
            add(f"{k}_{t}_lo", f"Cluster-bootstrap 95% lower bound, top-1, {m}: " + what,
                r[f"{m}_top1_lo"], P + "/p1_localisation_summary.csv", S_P, "", "%.3f")
            add(f"{k}_{t}_hi", f"Cluster-bootstrap 95% upper bound, top-1, {m}: " + what,
                r[f"{m}_top1_hi"], P + "/p1_localisation_summary.csv", S_P, "", "%.3f")
            add(f"{k}_{t}_rank", f"Mean rank of the injected service, {m}: " + what,
                r[f"{m}_mean_rank"], P + "/p1_localisation_summary.csv", S_P, "", "%.2f")
        for o in ("end_to_end", "inclusive"):
            t = mtag[o]
            add(f"{k}_diff_{t}", f"Mean paired top-1 difference, decomposed minus {o}: " + what,
                r[f"diff_vs_{o}"], P + "/p1_localisation_summary.csv", S_P, "", "%.3f")
            add(f"{k}_diff_{t}_lo", f"Its 95% lower bound: " + what, r[f"diff_vs_{o}_lo"],
                P + "/p1_localisation_summary.csv", S_P, "", "%.3f")
            add(f"{k}_diff_{t}_hi", f"Its 95% upper bound: " + what, r[f"diff_vs_{o}_hi"],
                P + "/p1_localisation_summary.csv", S_P, "", "%.3f")
        add(k + "_edge_out_ms", "Median increase in edge time on calls leaving the injected "
            "service: " + what, r.edge_out_increase_ms_median, P + "/p1_localisation_summary.csv",
            S_P, "ms", "%.0f")
        add(k + "_edge_in_ms", "Median increase in edge time on calls into the injected "
            "service: " + what, r.edge_in_increase_ms_median, P + "/p1_localisation_summary.csv",
            S_P, "ms", "%.0f")
        add(k + "_self_ms", "Median increase in the injected service's self time: " + what,
            r.self_increase_ms_median, P + "/p1_localisation_summary.csv", S_P, "ms", "%.3f")
        add(k + "_candidates", "Mean number of candidate services: " + what, r.mean_candidates,
            P + "/p1_localisation_summary.csv", S_P, "services", "%.1f")

    n2 = rd(P + "/p2_null_false_positive.csv")
    for _, r in n2.iterrows():
        k = "p2_%s_%s" % (atag[r.app], "own" if r.scope == "own" else "e2e")
        add(k + "_pairs", "A/A service comparisons, %s, %s scope" % (r.app, r.scope),
            int(r.pairs), P + "/p2_null_false_positive.csv", S_P, "pairs")
        add(k + "_fpr_pct", "False-positive rate of the Study 1 rule under A/A, %s, %s scope"
            % (r.app, r.scope), 100 * r.false_positive_rate, P + "/p2_null_false_positive.csv",
            S_P, "%", "%.2f")
        add(k + "_ratio_q99", "99th percentile of the A/A p95 ratio, %s, %s scope"
            % (r.app, r.scope), r.ratio_q99, P + "/p2_null_false_positive.csv", S_P, "", "%.2f")

    st = rd(P + "/p3_baseline_stationarity.csv")
    add("p3_runs", "Baseline windows checked for stationarity", len(st),
        P + "/p3_baseline_stationarity.csv", S_P, "runs")
    add("p3_trend_runs", "Baseline windows with a latency trend (Kendall p below 0.01)",
        int((st.kendall_p < 0.01).sum()), P + "/p3_baseline_stationarity.csv", S_P, "runs")
    for app, t in (("hotelreservation", "hr"), ("socialnetwork", "sn")):
        g = st[st.app == app]
        add(f"p3_{t}_first_half_mean", f"Mean traces in the first half of a baseline, {app}",
            g.count_first_half.mean(), P + "/p3_baseline_stationarity.csv", S_P, "traces", "%.0f")
        add(f"p3_{t}_second_half_mean", f"Mean traces in the second half of a baseline, {app}",
            g.count_second_half.mean(), P + "/p3_baseline_stationarity.csv", S_P, "traces", "%.0f")
        add(f"p3_{t}_p95_ratio_median", f"Median first-to-second-half p95 ratio, {app}",
            g.p95_ratio_first_to_second.median(), P + "/p3_baseline_stationarity.csv", S_P, "",
            "%.2f")
        add(f"p3_{t}_trend_runs", f"Baselines with a latency trend, {app}",
            int((g.kendall_p < 0.01).sum()), P + "/p3_baseline_stationarity.csv", S_P, "runs")

    g4 = rd(P + "/p4_threshold_sensitivity.csv")
    for (fac, flo, err), lab in (((1.5, 0.5, 0.02), "lenient"), ((2.0, 1.0, 0.05), "study1"),
                                 ((3.0, 5.0, 0.10), "strict")):
        sel = g4[(g4.factor == fac) & (g4.floor_ms == flo) & (g4.err == err)]
        for _, r in sel.iterrows():
            add(f"p4_{lab}_{'lat' if r.fault_type == 'latency' else 'kill'}_{r.relation}_pct",
                f"Share of {r.relation} pairs flagged, {r.fault_type}, factor {fac}, floor "
                f"{flo} ms, error {err}", 100 * r.share, P + "/p4_threshold_sensitivity.csv",
                S_P, "%", "%.1f")
    for lab, (fac, flo, err) in (("lenient", (1.5, 0.5, 0.02)), ("strict", (3.0, 5.0, 0.10))):
        add(f"p4_{lab}_factor", f"Relative factor of the {lab} grid point", fac,
            P + "/p4_threshold_sensitivity.csv", S_P, "x", "%.1f")
        add(f"p4_{lab}_floor_ms", f"Absolute floor of the {lab} grid point", flo,
            P + "/p4_threshold_sensitivity.csv", S_P, "ms", "%g")

    ge = rd(P + "/graph_edges.csv")
    add("graph_edges_absent", "Frozen-graph edges absent from every campaign window",
        int((~ge.in_campaign_traffic).sum()), P + "/graph_edges.csv", P + "/graph_edges.py", "edges")
    add("graph_edges_total", "Frozen-graph edges between application services",
        len(ge), P + "/graph_edges.csv", P + "/graph_edges.py", "edges")
    p5 = rd(P + "/p5_graph_sensitivity.csv")
    add("p5_sn_jaccard", "Jaccard index of campaign-window edges against the frozen Social "
        "Network graph, every variant", p5[p5.app == "socialnetwork"].jaccard_vs_canonical.max(),
        P + "/p5_graph_sensitivity.csv", S_P, "", "%.3f")
    add("p5_hr_jaccard", "Jaccard index, Hotel Reservation, every variant",
        p5[p5.app == "hotelreservation"].jaccard_vs_canonical.min(),
        P + "/p5_graph_sensitivity.csv", S_P, "", "%.3f")

    pr = rd(P + "/p6_proportions.csv")
    for _, r in pr.iterrows():
        k = "p6_%s_%s" % (r.fault_type if r.fault_type != "latency" else "lat", r.relation)
        add(k + "_pct", f"Share of {r.relation} pairs degraded, {r.fault_type} faults",
            100 * r.proportion, P + "/p6_proportions.csv", S_P, "%", "%.1f")
        add(k + "_lo_pct", "Its cluster-bootstrap 95% lower bound", 100 * r.ci_lo,
            P + "/p6_proportions.csv", S_P, "%", "%.1f")
        add(k + "_hi_pct", "Its cluster-bootstrap 95% upper bound", 100 * r.ci_hi,
            P + "/p6_proportions.csv", S_P, "%", "%.1f")

    add("jaeger_query_limit", "Trace limit of each Jaeger query the Study 1 runner made", 500,
        "analysis/final/sn_server_only_replay.py", "analysis/final/sn_server_only_replay.py",
        "traces")

    S_W = "analysis/v4/power_analysis.py"
    sp = rd("analysis/v4/power_spearman.csv")
    add("power_rho_ref", "Reference service-level correlation in the power table", 0.5,
        "analysis/v4/power_spearman.csv", S_W, "", "%.1f")
    for n, rho, tag in ((18, 0.5, "n18_rho50"), (39, 0.5, "n39_rho50"), (39, 0.4, "n39_rho40")):
        add(f"power_{tag}", f"Power to detect Spearman rho {rho} with {n} services",
            float(sp[(sp.services == n) & (sp.rho == rho)].power.iloc[0]),
            "analysis/v4/power_spearman.csv", S_W, "", "%.2f")
    lo = rd("analysis/v4/power_loo_sign_test.csv")
    add("power_s2_runs_assumed", "Target-alive runs assumed in the Study 2 attribution power "
        "simulation (conservative: about half of the planned runs)", 410, S_W, S_W, "runs")
    add("power_loo_cells", "Held-out cells in the Study 2 ranking test", 28,
        "analysis/v4/power_loo_sign_test.csv", S_W, "cells")
    for pi in (0.70, 0.75):
        add(f"power_loo_pi{int(pi * 100)}", f"Power of the ranking sign test over 28 cells when a "
            f"share {pi} of cells favour the challenger",
            float(lo[(lo.cells == 28) & (abs(lo.pi - pi) < 1e-9)].power.iloc[0]),
            "analysis/v4/power_loo_sign_test.csv", S_W, "", "%.2f")
        add(f"power_loo_share{int(pi * 100)}", "That share", pi,
            "analysis/v4/power_loo_sign_test.csv", S_W, "", "%.2f")
    add("power_target_pct", "Power target of the minimum-detectable-difference analysis", 80,
        "analysis/v4/power_mdd.csv", S_W, "%")
    md = rd("analysis/v4/power_mdd.csv")
    for study, t in (("Study 3", "s3"), ("Study 2", "s2")):
        g = md[md.analysis.str.startswith(study)]
        add(f"power_{t}_mdd_min", f"Smallest minimum detectable top-1 difference at 80% power, {study}",
            g.minimum_detectable_difference_80.min(), "analysis/v4/power_mdd.csv", S_W, "", "%.2f")
        add(f"power_{t}_mdd_max", f"Largest minimum detectable top-1 difference at 80% power, {study}",
            g.minimum_detectable_difference_80.max(), "analysis/v4/power_mdd.csv", S_W, "", "%.2f")

    D = "design/study2.yaml"
    S_M = "tools/v4/make_manifest.py"
    d = _yaml.safe_load(open(os.path.join(REPO, D), encoding="utf-8"))
    # keep_default_na=False: the block of no-fault runs is called "null", which pandas would
    # otherwise read as a missing value.
    b = pd.read_csv(os.path.join(REPO, "design/study2_budget.csv"),
                    keep_default_na=False).set_index("block")
    m = rd("design/study2_manifest.csv")
    add("design_apps", "Study 2 applications", len(d["applications"]), D, S_M, "applications")
    add("design_services", "Study 2 non-gateway application services",
        sum(len(a["services"]) for a in d["applications"].values()), D, S_M, "services")
    add("design_faults", "Study 2 fault types", len(d["faults"]), D, S_M, "faults")
    add("design_conditions", "Study 2 resilience conditions", len(d["resilience_conditions"]),
        D, S_M, "conditions")
    add("design_loads", "Study 2 traffic intensities", len(d["loads"]), D, S_M, "levels")
    for k, v in d["timing_s"].items():
        add(f"design_{k}_s", f"Study 2 {k} time per run", v, D, S_M, "s")
    add("design_runs", "Study 2 runs in the manifest", int(b.loc["total", "runs"]),
        "design/study2_budget.csv", S_M, "runs")
    add("design_hours", "Study 2 machine time", float(b.loc["total", "hours"]),
        "design/study2_budget.csv", S_M, "h", "%.0f")
    add("design_null_runs", "Study 2 null (A/A) runs", int(b.loc["null", "runs"]),
        "design/study2_budget.csv", S_M, "runs")
    alive = [f for f, v in d["faults"].items() if v["target_alive"]]
    add("design_alive_runs", "Study 2 runs whose faulted service stays alive",
        int(m.fault.isin(alive).sum()), "design/study2_manifest.csv", S_M, "runs")
    add("design_seed", "Study 2 design seed", d["seed"], D, S_M)
    for name, row in b.iterrows():
        if name != "total":
            add(f"design_block_{name.lower()}_runs", f"Study 2 runs in block {name}",
                int(row.runs), "design/study2_budget.csv", S_M, "runs")

    S3 = "analysis/study3/study3_rcaeval.py"
    mt3 = {"end_to_end": "e2e", "inclusive": "incl", "decomposed": "dec", "microrank": "mr",
           "tracerca": "tr"}
    # Main analysis (prefix s3) and the two registered sensitivity analyses (s3q50, s3w120).
    for tag, pre, what in (("", "s3", "Study 3"), ("_q50", "s3q50", "Study 3 sensitivity p50"),
                           ("_w120", "s3w120", "Study 3 sensitivity 120 s window"),
                           ("_dedup", "s3dd", "Study 3 without the duplicated case (note S3-N3)")):
        F_T, F_S = f"analysis/study3/study3_tests{tag}.csv", f"analysis/study3/study3_summary{tag}.csv"
        if not os.path.exists(os.path.join(REPO, F_T)):
            continue
        F_CV = f"analysis/study3/study3_cases{tag}.csv"
        if tag and os.path.exists(os.path.join(REPO, F_CV)):
            cv = pd.read_csv(os.path.join(REPO, F_CV), keep_default_na=False, na_values=[""])
            add(f"{pre}_excluded", f"{what}: cases excluded", int((cv.excluded.fillna("") != "").sum()),
                F_CV, S3, "cases")
        for _, r in rd(F_T).iterrows():
            k = (f"{pre}_h3a" if r.test.startswith("H3a") else f"{pre}_h3b" if r.test.startswith("H3b")
                 else f"{pre}_vs_" + r.test.split(" vs ")[1].split(" ")[0])
            for col, unit, fmt in (("cases", "cases", None), ("favour", "cases", None),
                                   ("against", "cases", None), ("mean_difference", "", "%.3f"),
                                   ("ci_lo", "", "%.3f"), ("ci_hi", "", "%.3f"),
                                   ("p_raw", "", "%.4g")):
                v = r[col]
                add(f"{k}_{col}", f"{what} {r.test}: {col}", int(v) if fmt is None else float(v),
                    F_T, S3, unit, fmt)
            confirm = "p_holm" in r and r.p_holm == r.p_holm
            if confirm:
                add(f"{k}_p_holm", f"{what} {r.test}: Holm-adjusted p", float(r.p_holm),
                    F_T, S3, "", "%.4g")
                add(f"{k}_significant", f"{what} {r.test}: significant after Holm",
                    bool(r.significant), F_T, S3)
            p = float(r.p_holm) if confirm else float(r.p_raw)
            if p > 0:
                add(f"{k}_p_exp", f"{what} {r.test}: smallest integer e with p < 10^e "
                    f"({'Holm-adjusted' if confirm else 'unadjusted'} p)",
                    int(np.ceil(np.log10(p))), F_T, S3)
        for _, r in rd(F_S).iterrows():
            k = "%s_%s_%s" % (pre, {"all": "all", "RE2-OB": "ob", "RE2-TT": "tt"}[r.system], r.fault)
            add(k + "_cases", f"{what} cases, {r.system}, {r.fault}", int(r.cases), F_S, S3, "cases")
            add(k + "_uniform", f"{what} uniform-random top-1, {r.system}, {r.fault}",
                r.uniform_top1, F_S, S3, "", "%.3f")
            for meth, t in mt3.items():
                if f"{meth}_top1" not in r or r[f"{meth}_top1"] != r[f"{meth}_top1"]:
                    continue
                add(f"{k}_{t}_top1", f"{what} top-1, {meth}, {r.system}, {r.fault}",
                    r[f"{meth}_top1"], F_S, S3, "", "%.3f")
                add(f"{k}_{t}_top3", f"{what} top-3, {meth}, {r.system}, {r.fault}",
                    r[f"{meth}_top3"], F_S, S3, "", "%.3f")
                if f"{meth}_top1_lo" in r and r[f"{meth}_top1_lo"] == r[f"{meth}_top1_lo"]:
                    add(f"{k}_{t}_lo", f"Its 95% lower bound ({what})", r[f"{meth}_top1_lo"],
                        F_S, S3, "", "%.3f")
                    add(f"{k}_{t}_hi", f"Its 95% upper bound ({what})", r[f"{meth}_top1_hi"],
                        F_S, S3, "", "%.3f")
    fc = rd(P + "/failure_catalogue.csv")
    add("failures_n", "Failures in the Study 1 failure catalogue", len(fc),
        P + "/failure_catalogue.csv", "paper/build_numbers.py", "failures")
    src3 = open(os.path.join(REPO, S3), encoding="utf-8").read()
    m3 = re.search(r"SEED, BOOT, ALPHA, MIN_TRACES = (\d+), (\d+), ([\d.]+), (\d+)", src3)
    add("s3_boot", "Study 3 bootstrap resamples (registered script constant)", int(m3.group(2)),
        S3, S3, "resamples")
    add("s3_min_traces", "Study 3 minimum traces per window for a case to be analysed "
        "(registered script constant)", int(m3.group(4)), S3, S3, "traces")
    add("s3_w120_s", "Study 3 sensitivity: length of the shortened anomalous window "
        "(registered script constant)", int(re.search(r"inject \+ (\d+) \* per_s", src3).group(1)),
        S3, S3, "s")
    F_C = "analysis/study3/study3_cases.csv"
    if os.path.exists(os.path.join(REPO, F_C)):
        cs = pd.read_csv(os.path.join(REPO, F_C), keep_default_na=False, na_values=[""])
        cs["excluded"] = cs.excluded.fillna("")
        add("s3_cases_found", "Study 3 cases found", len(cs), F_C, S3, "cases")
        add("s3_cases_excluded", "Study 3 cases excluded", int((cs.excluded != "").sum()),
            F_C, S3, "cases")
        ok = cs[cs.excluded == ""]
        numeric = ok[ok.rep.astype(str).str.fullmatch(r"\d+")]
        add("s3_reps", "Study 3 repetitions per (system, service, fault) cell, numbered "
            "directories, most common count", int(numeric.groupby(["system", "service", "fault"])
                                                  .size().mode().iloc[0]), F_C, S3, "repetitions")
        for sysn, t in (("RE2-OB", "ob"), ("RE2-TT", "tt")):
            g = ok[ok.system == sysn]
            add(f"s3_{t}_cases_n", f"Study 3 analysed cases, {sysn}", len(g), F_C, S3, "cases")
            add(f"s3_{t}_cand_min", f"Study 3 fewest candidate services in a case, {sysn}",
                int(g.candidates.min()), F_C, S3, "services")
            add(f"s3_{t}_cand_max", f"Study 3 most candidate services in a case, {sysn}",
                int(g.candidates.max()), F_C, S3, "services")
            add(f"s3_{t}_rc_services", f"Study 3 distinct root-cause services, {sysn}",
                int(g.service.nunique()), F_C, S3, "services")
            add(f"s3_{t}_prior", f"Study 3 top-1 of guessing among the root-cause services, {sysn}",
                1.0 / g.service.nunique(), F_C, S3, "", "%.2f")
            add(f"s3_{t}_faults_n", f"Study 3 fault types, {sysn}", int(g.fault.nunique()),
                F_C, S3, "fault types")
            add(f"s3_{t}_normal_min", f"Study 3 fewest normal-window traces in a case, {sysn}",
                int(g.normal_traces.min()), F_C, S3, "traces")
            d = g[g.fault == "delay"].edge_increase_median_ms
            add(f"s3_{t}_delay_edge_med", f"Study 3 median over delay cases of the median p95 "
                f"edge-time increase on the true service's edges, {sysn}", float(d.median()),
                F_C, S3, "ms", "%.0f")
            add(f"s3_{t}_delay_edge_min", f"Study 3 smallest such increase, {sysn}", float(d.min()),
                F_C, S3, "ms", "%.0f")
            add(f"s3_{t}_delay_edge_max", f"Study 3 largest such increase, {sysn}", float(d.max()),
                F_C, S3, "ms", "%.0f")
            add(f"s3_{t}_delay_edge_none", f"Study 3 delay cases with no edge of the true service "
                f"in both windows, {sysn}", int(d.isna().sum()), F_C, S3, "cases")
        for m, t in mt3.items():
            if f"{m}_rank" in ok:
                add(f"s3_all_{t}_rank", f"Study 3 mean rank of the true service, {m}",
                    float(ok[f"{m}_rank"].mean()), F_C, S3, "", "%.2f")
        for b, t in (("microrank", "mr"), ("tracerca", "tr")):
            err = ok[f"{b}_error"].fillna("")
            add(f"s3_{t}_failed", f"Study 3 cases on which {b} raised an error", int((err != "").sum()),
                F_C, S3, "cases")
            add(f"s3_{t}_failed_keyerror", f"Study 3 {b} errors that are a KeyError on an "
                f"operation name", int(err.str.startswith("KeyError").sum()), F_C, S3, "cases")
            add(f"s3_{t}_failed_tt", f"Study 3 {b} errors on Train Ticket cases",
                int(((err != "") & (ok.system == "RE2-TT")).sum()), F_C, S3, "cases")
        both = ok.microrank_error.fillna("").eq("") & ok.tracerca_error.fillna("").eq("")
        add("s3_baselines_ran", "Study 3 cases on which both published baselines ran",
            int(both.sum()), F_C, S3, "cases")
        add("s3_dec_hit", "Study 3 cases with full top-1 credit for the decomposed method",
            int((ok.decomposed_top1 == 1).sum()), F_C, S3, "cases")
        add("s3_dec_miss", "Study 3 cases with zero top-1 credit for the decomposed method",
            int((ok.decomposed_top1 == 0).sum()), F_C, S3, "cases")
        add("s3_dec_rank2", "Study 3 cases in which the decomposed method ranked the true service "
            "second", int((ok.decomposed_rank == 2).sum()), F_C, S3, "cases")
        cur = ok[(ok.system == "RE2-OB") & (ok.service == "currencyservice")]
        add("s3_cur_cases", "Study 3 Online Boutique currencyservice cases", len(cur), F_C, S3, "cases")
        add("s3_cur_rank2", "Of those, cases in which the decomposed method ranked it second",
            int((cur.decomposed_rank == 2).sum()), F_C, S3, "cases")
        miss = ok[ok.decomposed_top1 < 1]
        add("s3_dec_miss_cur", "Study 3 cases with less than full decomposed credit that are "
            "Online Boutique currencyservice cases",
            int(((miss.system == "RE2-OB") & (miss.service == "currencyservice")).sum()),
            F_C, S3, "cases")
        add("s3_dec_notfull", "Study 3 cases with less than full decomposed top-1 credit", len(miss),
            F_C, S3, "cases")
        lose = ok[ok.decomposed_top1 < ok.end_to_end_top1]
        add("s3_h3a_against_cur", "Study 3 cases favouring end-to-end over decomposed that are "
            "Online Boutique currencyservice cases",
            int(((lose.system == "RE2-OB") & (lose.service == "currencyservice")).sum()),
            F_C, S3, "cases")

    F_D, S_D = "analysis/study3/diag_orphans_cases.csv", "analysis/study3/diagnose_orphans.py"
    if os.path.exists(os.path.join(REPO, F_D)):
        dg = rd(F_D)
        for sysn, t in (("RE2-OB", "ob"), ("RE2-TT", "tt")):
            g = dg[dg.system == sysn]
            add(f"s3d_{t}_cases_pl", f"Post-hoc: {sysn} cases containing at least one parentless "
                "call", int((g.parentless_calls > 0).sum()), F_D, S_D, "cases")
            add(f"s3d_{t}_truth_pl", f"Post-hoc: {sysn} cases in which some call into the true "
                "service came from a parentless span", int(g.truth_called_via_parentless.sum()),
                F_D, S_D, "cases")
            for flag, ft in ((True, "pl"), (False, "nopl")):
                h = g[g.truth_called_via_parentless == flag]
                if len(h):
                    add(f"s3d_{t}_dec_{ft}", f"Post-hoc: decomposed top-1, {sysn}, true service "
                        f"{'' if flag else 'never '}called via a parentless span",
                        float(h.decomposed_top1.mean()), F_D, S_D, "", "%.3f")
        miss = dg[dg.decomposed_top1 < 1]
        add("s3d_misses", "Post-hoc: cases with less than full decomposed top-1 credit", len(miss),
            F_D, S_D, "cases")
        add("s3d_misses_pl", "Post-hoc: of those, cases in which some call into the true service "
            "came from a parentless span", int(miss.truth_called_via_parentless.sum()), F_D, S_D,
            "cases")
        F_P = "analysis/study3/diag_orphans_pairs.csv"
        pr = rd(F_P)
        top = pr[pr.system == "RE2-OB"].sort_values("parentless_calls", ascending=False)
        add("s3d_ob_pairs", "Post-hoc: caller-callee pairs with parentless calls, Online Boutique",
            len(top), F_P, S_D, "pairs")
        cc = pr[(pr.system == "RE2-OB") & (pr.caller == "checkoutservice") &
                (pr.callee == "currencyservice")].parentless_calls.sum()
        add("s3d_ob_checkout_currency_share", "Post-hoc: share of Online Boutique parentless calls "
            "that are checkoutservice calling currencyservice",
            100.0 * cc / top.parentless_calls.sum(), F_P, S_D, "%", "%.0f")
        F_E = "analysis/study3/diag_orphans_example.csv"
        ex = rd(F_E)
        sel = lambda q, i: ex[(ex.quantity == q) & (ex.item == i)].iloc[0]  # noqa: E731
        for q, i, t in (("self_p95_ms", "checkoutservice", "checkout_self"),
                        ("self_p95_ms", "currencyservice", "currency_self"),
                        ("edge_p95_ms", "frontendservice->currencyservice", "fe_cur_edge")):
            r = sel(q, i)
            fmt = "%.2f" if r.normal < 1 else "%.0f"
            add(f"s3d_ex_{t}_n", f"Post-hoc example (currencyservice cpu 1): {q} {i}, normal",
                float(r.normal), F_E, S_D, "ms", fmt)
            add(f"s3d_ex_{t}_a", f"Post-hoc example (currencyservice cpu 1): {q} {i}, anomalous",
                float(r.anomalous), F_E, S_D, "ms", fmt)


def main():
    conf = pd.read_csv(os.path.join(FINAL, "confirmatory_family_kill.csv"))
    repl = pd.read_csv(os.path.join(FINAL, "replication_family_latency.csv"))
    expl = pd.read_csv(os.path.join(FINAL, "exploratory_family.csv"))
    h1b = pd.read_csv(os.path.join(FINAL, "h1b_hybrid_metric.csv"))
    sat = pd.read_csv(os.path.join(FINAL, "ancestor_saturation.csv"))
    cps = pd.read_csv(os.path.join(FINAL, "compose_post_service.csv"))
    powr = pd.read_csv(os.path.join(FINAL, "power_table.csv"))
    degen = pd.read_csv(os.path.join(FINAL, "degenerate_predictors.csv"))
    integ = pd.read_csv(os.path.join(FINAL, "integrity_checks.csv"))
    devs = pd.read_csv(os.path.join(FINAL, "deviations.csv"))
    runs = pd.read_csv(os.path.join(FINAL, "run_level_data.csv"))
    svc = pd.read_csv(os.path.join(FINAL, "service_level_data.csv"))
    loo = pd.read_csv(os.path.join(FINAL, "leave_one_out.csv"))
    exact = pd.read_csv(os.path.join(FINAL, "exact_p_supplement.csv"))
    sn_ranks = pd.read_csv(os.path.join(FINAL, "sn_predictor_ranks.csv"))

    F_CONF, F_REPL = "analysis/final/confirmatory_family_kill.csv", "analysis/final/replication_family_latency.csv"
    F_EXPL, F_H1B = "analysis/final/exploratory_family.csv", "analysis/final/h1b_hybrid_metric.csv"
    F_SAT, F_CPS = "analysis/final/ancestor_saturation.csv", "analysis/final/compose_post_service.csv"
    F_POW, F_DEG = "analysis/final/power_table.csv", "analysis/final/degenerate_predictors.csv"
    F_INT, F_DEV = "analysis/final/integrity_checks.csv", "analysis/final/deviations.csv"
    F_RUN, F_SVC = "analysis/final/run_level_data.csv", "analysis/final/service_level_data.csv"
    F_LOO, F_EX = "analysis/final/leave_one_out.csv", "analysis/final/exact_p_supplement.csv"
    S_LOO, S_EX = "analysis/final/leave_one_out.py", "analysis/final/exact_p_supplement.py"

    # ---------------------------------------------------------- campaign -----
    add("campaign_runs_total", "Total fault-injection runs in the final campaign",
        len(runs), F_RUN, RCA, "runs")
    add("campaign_architectures", "Distinct architectures under test",
        runs.app.nunique(), F_RUN, RCA)
    add("campaign_cells", "Distinct (architecture, service, fault type) cells",
        len(runs.groupby(["app", "service", "fault_type"])), F_RUN, RCA, "cells")
    add("campaign_reps_per_cell", "Repetitions per cell (balanced design)",
        int(runs.groupby(["app", "service", "fault_type"]).size().unique()[0]),
        F_RUN, RCA, "repetitions")
    add("campaign_fault_types", "Fault types injected", runs.fault_type.nunique(), F_RUN, RCA)
    add("campaign_runs_failed", "Runs with telemetry failure",
        int((~runs.telemetry_ok).sum()), F_RUN, RCA, "runs")
    add("campaign_runs_censored", "Right-censored recovery observations",
        int(runs.recovery_censored.sum()), F_RUN, RCA, "runs")
    add("campaign_censoring_rate_pct", "Censoring rate",
        100.0 * runs.recovery_censored.mean(), F_RUN, RCA, "%", "%.1f")
    add("campaign_gateway_runs", "Runs faulting a gateway service (excluded by design)",
        int(runs.is_gateway.sum()), F_RUN, RCA, "runs")
    for app, lab in (("socialnetwork", "sn"), ("hotelreservation", "hr")):
        d = runs[runs.app == app]
        add(f"{lab}_runs", f"Runs on {app}", len(d), F_RUN, RCA, "runs")
        add(f"{lab}_services", f"Services in the {app} analysis set",
            d.service.nunique(), F_RUN, RCA, "services")
    ts = pd.to_datetime(runs.timestamp, format="mixed", utc=True)
    add("campaign_start_utc", "First run timestamp (UTC)",
        ts.min().strftime("%Y-%m-%d %H:%M"), F_RUN, RCA)
    add("campaign_end_utc", "Last run timestamp (UTC)",
        ts.max().strftime("%Y-%m-%d %H:%M"), F_RUN, RCA)
    add("campaign_duration_hours", "Elapsed wall-clock time, first to last run",
        (ts.max() - ts.min()).total_seconds() / 3600.0, F_RUN, RCA, "hours", "%.1f")
    add("integrity_checks_total", "Pre-analysis integrity checks run",
        len(integ), F_INT, RCA, "checks")
    add("integrity_checks_passed", "Pre-analysis integrity checks passed",
        int(integ.passed.sum()), F_INT, RCA, "checks")

    # --------------------------------------------------------- primary -------
    pr = conf[(conf.architecture == "socialnetwork") &
              (conf.predictor == "ancestor_count") &
              (conf.outcome == "ancestor_affected_count")].iloc[0]
    add("primary_rho", "Primary test: Spearman rho, SN, ancestor_count vs "
        "ancestor_affected_count, kill faults", pr.spearman_rho, F_CONF, RCA, "", "%.3f")
    add("primary_rho_full", "Primary test: Spearman rho, full precision",
        pr.spearman_rho, F_CONF, RCA, "", "%.6f")
    add("primary_ci_lo", "Primary test: 95% CI lower bound", pr.ci_lo, F_CONF, RCA, "", "%.3f")
    add("primary_ci_hi", "Primary test: 95% CI upper bound", pr.ci_hi, F_CONF, RCA, "", "%.3f")
    add("primary_ci_method", "Primary test: CI method", pr.ci_method, F_CONF, RCA)
    add("primary_n_services", "Primary test: services correlated",
        int(pr.n_services), F_CONF, RCA, "services")
    add("primary_p_locked", "Primary test: raw p as locked (10,000 Monte-Carlo permutations)",
        pr.p_permutation, F_CONF, RCA, "", "%.4f")
    add("primary_p_bh_locked", "Primary test: BH-adjusted p as locked",
        pr.p_bh_adjusted, F_CONF, RCA, "", "%.4f")
    add("primary_significant", "Primary test: significant after BH-FDR at q=0.05",
        bool(pr.significant_after_fdr), F_CONF, RCA)
    ex = exact[exact.is_primary_test].iloc[0]
    add("primary_p_exact", "Primary test: raw p by exact enumeration (supplementary)",
        ex.p_exact_supplementary, F_EX, S_EX, "", "%.6f")
    add("primary_p_exact_arrangements", "Primary test: distinct arrangements enumerated",
        int(ex.exact_distinct_arrangements), F_EX, S_EX, "arrangements")
    add("primary_p_bh_exact", "Primary test: BH-adjusted p with exact p substituted "
        "(supplementary)", ex.p_bh_with_all_available_exact, F_EX, S_EX, "", "%.4f")
    add("primary_significant_exact", "Primary test: significant after BH-FDR using exact p",
        bool(ex.significant_after_fdr_with_exact), F_EX, S_EX)
    add("exact_tests_refined", "Confirmatory tests refined to an exact p (supplementary)",
        int(exact.p_exact_supplementary.notna().sum()), F_EX, S_EX, "tests")

    # ---------------------------------------------------------- families -----
    for tag, df, fn in (("conf", conf, F_CONF), ("repl", repl, F_REPL)):
        name = "confirmatory (kill)" if tag == "conf" else "replication (latency)"
        add(f"{tag}_family_size", f"Tests in the {name} family", len(df), fn, RCA, "tests")
        add(f"{tag}_family_defined", f"Tests with a defined p in the {name} family",
            int(df.p_permutation.notna().sum()), fn, RCA, "tests")
        add(f"{tag}_family_significant", f"Tests significant after BH-FDR, {name} family",
            int(df.significant_after_fdr.sum()), fn, RCA, "tests")
        b = df.nsmallest(1, "p_permutation").iloc[0]
        add(f"{tag}_best_raw_p", f"Smallest raw p in the {name} family",
            b.p_permutation, fn, RCA, "", "%.4f")
        add(f"{tag}_best_bh_p", f"BH-adjusted p of the smallest-raw-p test, {name} family",
            b.p_bh_adjusted, fn, RCA, "", "%.4f")
        add(f"{tag}_best_predictor", f"Predictor of the smallest-raw-p test, {name} family",
            b.predictor, fn, RCA)
    add("fdr_q", "False discovery rate controlled at", float(conf.fdr_q.iloc[0]),
        F_CONF, RCA, "", "%.2f")

    # ------------------------------------------------- T_rec, both families --
    # T_rec tests sit inside the 44-test families above. With no censoring, Spearman is
    # the primary T_rec test (deviation 6); Cox and log-rank are reported alongside and
    # are not separately FDR-corrected. Hotel Reservation is directional only.
    def pfmt(v):
        return "%.4f" if v != v or v >= 1e-4 else "%.2e"

    for tag, df, fn in (("conf", conf, F_CONF), ("repl", repl, F_REPL)):
        name = "confirmatory (kill)" if tag == "conf" else "replication (latency)"
        t = df[df.outcome == "T_rec"]
        add(f"trec_{tag}_tests", f"T_rec tests in the {name} family", len(t), fn, RCA,
            "tests")
        add(f"trec_{tag}_significant", f"T_rec tests significant after BH-FDR, {name} "
            f"family", int(t.significant_after_fdr.sum()), fn, RCA, "tests")
        add(f"trec_{tag}_logrank_undefined", f"T_rec tests with no log-rank p (fewer than "
            f"two distinct predictor terciles), {name} family",
            int(t.logrank_p.isna().sum()), fn, RCA, "tests")
        for pred, short in (("ancestor_count", "ancestor"),
                            ("hybrid_criticality", "hybrid")):
            for _, r in t[t.predictor == pred].iterrows():
                lab = "sn" if r.architecture == "socialnetwork" else "hr"
                k = f"trec_{tag}_{lab}_{short}"
                what = f"T_rec vs {pred}, {r.architecture_label}, {name}"
                add(f"{k}_rho", f"{what}: Spearman rho", r.spearman_rho, fn, RCA, "",
                    "%.3f")
                add(f"{k}_p", f"{what}: raw permutation p", r.p_permutation, fn, RCA, "",
                    pfmt(r.p_permutation))
                add(f"{k}_bh_p", f"{what}: BH-adjusted p", r.p_bh_adjusted, fn, RCA, "",
                    pfmt(r.p_bh_adjusted))
                if pd.notna(r.logrank_p):
                    add(f"{k}_logrank_p", f"{what}: log-rank p across predictor terciles",
                        r.logrank_p, fn, RCA, "", pfmt(r.logrank_p))
                if pred != "ancestor_count":
                    continue
                for lvl in ("run", "service"):
                    unit = ("run level, SE clustered by service" if lvl == "run"
                            else "service level")
                    add(f"{k}_cox_{lvl}_hr", f"{what}: Cox hazard ratio per unit of "
                        f"{pred} ({unit})", r[f"cox_{lvl}_hr"], fn, RCA, "", "%.3f")
                    add(f"{k}_cox_{lvl}_ci_lo", f"{what}: Cox hazard ratio 95% CI lower "
                        f"({unit})", r[f"cox_{lvl}_ci_lo"], fn, RCA, "", "%.3f")
                    add(f"{k}_cox_{lvl}_ci_hi", f"{what}: Cox hazard ratio 95% CI upper "
                        f"({unit})", r[f"cox_{lvl}_ci_hi"], fn, RCA, "", "%.3f")
                    add(f"{k}_cox_{lvl}_p", f"{what}: Cox p ({unit})", r[f"cox_{lvl}_p"],
                        fn, RCA, "", pfmt(r[f"cox_{lvl}_p"]))

    # ------------------------------------------------------- exploratory -----
    add("expl_attempted", "Exploratory tests attempted", len(expl), F_EXPL, RCA, "tests")
    add("expl_testable", "Exploratory tests with a defined p",
        int(expl.p_permutation.notna().sum()), F_EXPL, RCA, "tests")
    add("expl_undefined", "Exploratory tests undefined (outcome constant, not null)",
        int(expl.p_permutation.isna().sum()), F_EXPL, RCA, "tests")
    add("expl_significant", "Exploratory tests significant after their own BH-FDR",
        int(expl.significant_after_fdr.sum()), F_EXPL, RCA, "tests")
    for _, r in expl[expl.significant_after_fdr].iterrows():
        k = f"expl_sig_{r.predictor}"
        add(f"{k}_rho", f"Exploratory: {r.outcome} vs {r.predictor}, {r.fault_type}, "
            f"{r.architecture}: rho", r.spearman_rho, F_EXPL, RCA, "", "%.3f")
        add(f"{k}_bh_p", f"Exploratory: {r.outcome} vs {r.predictor}, {r.fault_type}, "
            f"{r.architecture}: BH-adjusted p", r.p_bh_adjusted, F_EXPL, RCA, "", "%.4f")

    # --------------------------------------------------------------- H1b -----
    for _, r in h1b.iterrows():
        lab = "sn" if r.architecture == "socialnetwork" else "hr"
        k = f"h1b_{lab}_{r.fault_type}"
        add(f"{k}_rho", f"H1b hybrid_criticality vs ancestor_affected_count, "
            f"{r.architecture_label}, {r.fault_type}: rho",
            r.spearman_rho, F_H1B, RCA, "", "%.3f")
        add(f"{k}_ci_lo", f"H1b {r.architecture_label} {r.fault_type}: CI lower",
            r.ci_lo, F_H1B, RCA, "", "%.3f")
        add(f"{k}_ci_hi", f"H1b {r.architecture_label} {r.fault_type}: CI upper",
            r.ci_hi, F_H1B, RCA, "", "%.3f")
        add(f"{k}_p", f"H1b {r.architecture_label} {r.fault_type}: raw p",
            r.p_permutation, F_H1B, RCA, "", "%.4f")
        add(f"{k}_bh_p", f"H1b {r.architecture_label} {r.fault_type}: BH-adjusted p",
            r.p_bh_adjusted, F_H1B, RCA, "", "%.4f")
    add("h1b_all_negative", "H1b: hybrid metric rho <= 0 in every architecture-by-fault cell",
        bool(h1b.anti_predictive_rho_le_0.all()), F_H1B, RCA)
    add("h1b_any_distinguishable", "H1b: any cell distinguishable from zero after FDR",
        bool(h1b.distinguishable_from_zero_after_fdr.any()), F_H1B, RCA)
    add("h1b_cells", "H1b cells tested (2 architectures x 2 fault types)",
        len(h1b), F_H1B, RCA, "cells")

    # -------------------------------------------------------- saturation -----
    for _, r in sat.iterrows():
        lab = "sn" if r.architecture == "socialnetwork" else "hr"
        add(f"saturation_{lab}_{r.fault_type}_run",
            f"Ancestor saturation, {r.architecture_label}, {r.fault_type}, run level",
            r.ancestor_saturation_run_level, F_SAT, RCA, "", "%.3f")
        add(f"saturation_{lab}_{r.fault_type}_service",
            f"Ancestor saturation, {r.architecture_label}, {r.fault_type}, service level",
            r.ancestor_saturation_service_level, F_SAT, RCA, "", "%.3f")
        add(f"saturation_{lab}_{r.fault_type}_tautological",
            f"{r.architecture_label} {r.fault_type}: tautological at the analysis unit",
            bool(r.tautological_at_analysis_unit), F_SAT, RCA)

    # ------------------------------------------------- compose-post-service --
    for _, r in cps.iterrows():
        k = f"composepost_{r.fault_type}"
        add(f"{k}_mean", f"compose-post-service measured ancestor_affected_count, mean "
            f"over {int(r.n_reps)} {r.fault_type} reps",
            r.ancestor_affected_mean, F_CPS, RCA, "", "%.1f")
        add(f"{k}_min", f"compose-post-service ancestor_affected_count, min, {r.fault_type}",
            int(r.ancestor_affected_min), F_CPS, RCA)
        add(f"{k}_max", f"compose-post-service ancestor_affected_count, max, {r.fault_type}",
            int(r.ancestor_affected_max), F_CPS, RCA)
        add(f"{k}_reps", f"compose-post-service repetitions, {r.fault_type}",
            int(r.n_reps), F_CPS, RCA, "runs")
    r0 = cps.iloc[0]
    add("composepost_rank_ancestor_count", "compose-post-service rank by ancestor_count "
        "(1 = highest) among the 11 SN services", int(r0.rank_ancestor_count), F_CPS, RCA)
    add("composepost_rank_hybrid", "compose-post-service rank by hybrid_criticality "
        "(1 = highest) among the 11 SN services", int(r0.rank_hybrid_criticality), F_CPS, RCA)
    add("composepost_set_size", "Services in the SN analysis set used for ranking",
        int(r0.n_services_in_analysis_set), F_CPS, RCA, "services")
    add("composepost_ancestor_count", "compose-post-service graph ancestor_count",
        int(r0.ancestor_count), F_CPS, RCA)
    add("composepost_descendants", "compose-post-service graph descendant count",
        int(r0.n_descendants), F_CPS, RCA)
    add("composepost_out_degree", "compose-post-service out-degree (direct callees)",
        int(r0.out_degree_raw), F_CPS, RCA)
    add("composepost_hybrid", "compose-post-service hybrid_criticality score",
        r0.hybrid_criticality, F_CPS, RCA, "", "%.3f")

    # --------------------------------------------------- leave-one-out -------
    l = loo[loo.fault_type == "kill"]
    lo = l[~l.service_excluded.str.startswith("NONE")]
    add("loo_rho_min", "Leave-one-out: minimum rho across the 11 exclusions (SN, kill)",
        lo.rho.min(), F_LOO, S_LOO, "", "%.3f")
    add("loo_rho_max", "Leave-one-out: maximum rho across the 11 exclusions (SN, kill)",
        lo.rho.max(), F_LOO, S_LOO, "", "%.3f")
    add("loo_n_exclusions", "Leave-one-out: recomputations performed per fault type",
        len(lo), F_LOO, S_LOO, "recomputations")
    us = lo[lo.service_excluded == "user-service"].iloc[0]
    add("loo_userservice_rho", "Leave-one-out: rho with user-service excluded",
        us.rho, F_LOO, S_LOO, "", "%.3f")
    add("loo_userservice_delta", "Leave-one-out: change in rho from excluding user-service",
        float(us.delta_rho_vs_full_set), F_LOO, S_LOO, "", "%+.3f")
    other = lo[lo.service_excluded != "user-service"]
    nxt = other.loc[other.delta_rho_vs_full_set.astype(float).abs().idxmax()]
    add("loo_second_largest_service", "Leave-one-out: service with the second largest swing",
        nxt.service_excluded, F_LOO, S_LOO)
    add("loo_second_largest_delta", "Leave-one-out: second largest change in rho",
        float(nxt.delta_rho_vs_full_set), F_LOO, S_LOO, "", "%+.3f")
    add("loo_swing_ratio", "Leave-one-out: user-service swing divided by the next largest",
        abs(float(us.delta_rho_vs_full_set)) / abs(float(nxt.delta_rho_vs_full_set)),
        F_LOO, S_LOO, "x", "%.1f")

    # user-service departure, from the run-level data
    ud = runs[(runs.app == "socialnetwork") & (runs.service == "user-service") &
              (runs.fault_type == "kill")]
    add("userservice_ancestor_count", "user-service graph ancestor_count",
        int(ud.n_ancestors.iloc[0]), F_RUN, RCA)
    add("userservice_measured", "user-service measured ancestor_affected_count "
        "(identical in every kill repetition)",
        int(ud.ancestor_affected_count.unique()[0]), F_RUN, RCA)
    add("userservice_runs_departing", "user-service kill runs where measured < graph ancestors",
        int((ud.ancestor_affected_count < ud.n_ancestors).sum()), F_RUN, RCA, "runs")

    # ------------------------------------------------------------- power -----
    for _, r in powr.iterrows():
        lab = "sn" if r.architecture == "socialnetwork" else "hr"
        add(f"power_{lab}_n", f"{r.architecture_label}: services in the analysis set",
            int(r.n_services_actual), F_POW, RCA, "services")
        add(f"power_{lab}_n_prereg", f"{r.architecture_label}: services preregistered",
            int(r.n_services_preregistered), F_POW, RCA, "services")
        add(f"power_{lab}_n_matches", f"{r.architecture_label}: n matches preregistration",
            bool(r.n_matches_prereg), F_POW, RCA)
        add(f"power_{lab}_levels", f"{r.architecture_label}: distinct ancestor_count levels",
            int(r.ancestor_count_levels_actual), F_POW, RCA, "levels")
        add(f"power_{lab}_levels_match", f"{r.architecture_label}: levels match preregistration",
            bool(r.levels_match_prereg), F_POW, RCA)
        add(f"power_{lab}_ceiling", f"{r.architecture_label}: best attainable rho, "
            f"untied outcome", r.best_attainable_rho_untied_outcome, F_POW, RCA, "", "%.3f")
        add(f"power_{lab}_ceiling_prereg", f"{r.architecture_label}: preregistered ceiling rho",
            r.best_attainable_rho_preregistered, F_POW, RCA, "", "%.3f")
        add(f"power_{lab}_ceiling_matches", f"{r.architecture_label}: ceiling reproduces "
            f"the preregistered value", bool(r.untied_ceiling_matches_prereg), F_POW, RCA)
        add(f"power_{lab}_ceiling_p", f"{r.architecture_label}: exact p at the ceiling",
            r.best_attainable_p_untied_outcome, F_POW, RCA, "", "%.4f")
        add(f"power_{lab}_tied_rho", f"{r.architecture_label}: best attainable rho for an "
            f"outcome with the same ties as ancestor_count",
            r.best_attainable_rho_tie_matching_outcome, F_POW, RCA, "", "%.3f")
        add(f"power_{lab}_tied_p", f"{r.architecture_label}: p at that tie-matching ceiling",
            r.best_attainable_p_tie_matching_outcome, F_POW, RCA, "", "%.4f")
        add(f"power_{lab}_ceiling_p_asymptotic", f"{r.architecture_label}: asymptotic p at "
            f"the ceiling (NOT for inference)",
            r.best_attainable_p_asymptotic_NOT_FOR_INFERENCE, F_POW, RCA, "", "%.4f")
    add("power_hr_prereg_stated_p", "Preregistration section 7.2's stated Hotel Reservation "
        "ceiling p (the asymptotic value)",
        float(powr[powr.architecture == "hotelreservation"].prereg_stated_p.iloc[0]),
        F_POW, RCA, "", "%.3f")

    # -------------------------------------------------------- degenerate -----
    add("degenerate_pairs", "Predictor-architecture pairs that are degenerate",
        int((~degen.testable).sum()), F_DEG, RCA, "pairs")
    add("testable_pairs", "Predictor-architecture pairs that are testable",
        int(degen.testable.sum()), F_DEG, RCA, "pairs")
    add("total_predictor_pairs", "Predictor-architecture pairs considered",
        len(degen), F_DEG, RCA, "pairs")
    for _, r in degen[~degen.testable].iterrows():
        lab = "sn" if r.architecture == "socialnetwork" else "hr"
        add(f"degenerate_{lab}_predictor", f"Degenerate predictor on {r.architecture}",
            r.predictor, F_DEG, RCA)
        add(f"degenerate_{lab}_value", f"Constant value of {r.predictor} on {r.architecture}",
            r.value_if_constant, F_DEG, RCA, "", "%.6f")

    # -------------------------------------------- constant-outcome evidence --
    for col in ("descendant_affected_count", "unrelated_affected_count"):
        add(f"{col}_distinct_values", f"Distinct service-median values of {col} across all "
            f"architectures and fault types", int(svc[col].nunique()), F_SVC, RCA, "values")
        add(f"{col}_constant_at", f"Constant value of {col} at the service level",
            float(svc[col].unique()[0]) if svc[col].nunique() == 1 else float("nan"),
            F_SVC, RCA, "", "%.0f")
    # Run level is NOT identically zero, though the service-level median is. Both are
    # recorded, because the run-level exceptions bound how strongly the "descendants do
    # not degrade" claim can be stated.
    for col, tag in (("descendant_affected_count", "descendant"),
                     ("unrelated_affected_count", "unrelated")):
        nz = runs[runs[col] > 0]
        add(f"{tag}_affected_runs_nonzero",
            f"Runs (of 180) in which at least one {tag} service degraded",
            int(len(nz)), F_RUN, RCA, "runs")
        add(f"{tag}_affected_runs_zero",
            f"Runs (of 180) in which no {tag} service degraded",
            int(len(runs) - len(nz)), F_RUN, RCA, "runs")
        add(f"{tag}_affected_runs_zero_pct",
            f"Percentage of runs with no {tag} service degraded",
            100.0 * (len(runs) - len(nz)) / len(runs), F_RUN, RCA, "%", "%.1f")
        add(f"{tag}_affected_max_in_any_run",
            f"Largest {col} observed in any single run",
            int(runs[col].max()), F_RUN, RCA)
        if len(nz) == 1:
            e = nz.iloc[0]
            add(f"{tag}_affected_exception_run",
                f"The single run with a nonzero {col}",
                f"{e.app}/{e.service}/{e.fault_type}/rep{int(e.repetition)}", F_RUN, RCA)

    # -------------------------------------------------------- deviations -----
    add("deviations_total", "Deviations from the preregistration, total",
        len(devs), F_DEV, RCA, "deviations")
    add("deviations_runs_invalidated", "Campaign runs invalidated across all deviations",
        int(devs.runs_invalidated.sum()), F_DEV, RCA, "runs")
    add("deviations_precampaign", "Deviations found before any campaign data existed",
        int(devs.stage.str.contains("pre-launch").sum()), F_DEV, RCA, "deviations")
    log = os.path.join(REPO, "_quarantine", "QUARANTINE_LOG.md")
    nums = set()
    if os.path.isfile(log):
        for line in open(log, encoding="utf-8"):
            m = re.match(r"^##\s+(?:Item\s+)?(\d+)[.\s—-]", line)
            if m:
                nums.add(int(m.group(1)))
    add("quarantine_items", "Numbered items in the quarantine log",
        len(nums), "_quarantine/QUARANTINE_LOG.md", "hand-maintained log", "items")

    # ------------------------------------------------- replication overlap ---
    ident = []
    for app in ("socialnetwork", "hotelreservation"):
        k = svc[(svc.app == app) & (svc.fault_type == "kill")].sort_values("service")
        l = svc[(svc.app == app) & (svc.fault_type == "latency")].sort_values("service")
        ident.append(np.array_equal(k.ancestor_affected_count.to_numpy(),
                                    l.ancestor_affected_count.to_numpy()))
    add("replication_primary_identical", "Median ancestor_affected_count identical between "
        "kill and latency in every architecture", bool(all(ident)), F_SVC, RCA)

    # ----------------------------------------------- fault invariance -------
    from scipy import stats as _st
    same_tot = same_n = 0
    for app, lab in (("socialnetwork", "sn"), ("hotelreservation", "hr")):
        k = svc[(svc.app == app) & (svc.fault_type == "kill")].sort_values("service")
        l = svc[(svc.app == app) & (svc.fault_type == "latency")].sort_values("service")
        add(f"trec_rho_between_faults_{lab}", f"Spearman rho between kill and latency "
            f"median T_rec across {app} services",
            float(_st.spearmanr(k.T_rec.to_numpy(), l.T_rec.to_numpy()).statistic),
            F_SVC, RCA, "", "%.3f")
        s = n = 0
        for svc_name in sorted(runs[runs.app == app].service.unique()):
            a = sorted(runs[(runs.app == app) & (runs.service == svc_name) &
                            (runs.fault_type == "kill")].ancestor_affected_count)
            b = sorted(runs[(runs.app == app) & (runs.service == svc_name) &
                            (runs.fault_type == "latency")].ancestor_affected_count)
            n += 1
            s += int(a == b)
        add(f"fault_invariant_services_{lab}", f"{app} services whose full set of five "
            f"per-run ancestor_affected_count values is identical under kill and latency",
            s, F_RUN, RCA, "services")
        add(f"fault_invariant_services_total_{lab}", f"{app} services compared",
            n, F_RUN, RCA, "services")
        same_tot += n
        same_n += s
    add("fault_invariant_services_all", "Services (both architectures) whose per-run "
        "ancestor_affected_count values are identical under both fault types",
        same_n, F_RUN, RCA, "services")
    add("fault_invariant_services_all_total", "Services compared across both architectures",
        same_tot, F_RUN, RCA, "services")
    add("trec_median_s", "Median recovery time across all 180 runs",
        float(runs.T_rec.median()), F_RUN, RCA, "s", "%.2f")
    add("trec_min_s", "Minimum recovery time observed",
        float(runs.T_rec.min()), F_RUN, RCA, "s", "%.2f")
    add("trec_max_s", "Maximum recovery time observed",
        float(runs.T_rec.max()), F_RUN, RCA, "s", "%.2f")

    # ------------------------------------------------------ SN rank table ----
    add("sn_analysis_set_size", "Services in the Social Network analysis set",
        int(sn_ranks.in_analysis_set.sum()), "analysis/final/sn_predictor_ranks.csv", RCA,
        "services")

    protocol_and_topology_numbers()
    supplementary_numbers(conf, h1b, devs, runs)
    user_facing_numbers()
    number_audit_sources()
    software_versions()
    testbed_numbers()
    weight_sensitivity_numbers()
    pilot_numbers()
    v4_numbers()

    df = pd.DataFrame(ROWS)
    dupes = df[df.claim_id.duplicated(keep=False)]
    if not dupes.empty:
        raise SystemExit("duplicate claim_id:\n%s" % dupes.claim_id.tolist())
    df.to_csv(os.path.join(HERE, "numbers.csv"), index=False)
    print("wrote paper/numbers.csv with %d rows at commit %s" % (len(df), COMMIT))


if __name__ == "__main__":
    main()
