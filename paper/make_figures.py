"""
make_figures.py -- the manuscript's figures, as PNG and PDF, with their backing data.

Four figures, each written to paper/figures/ in both formats, each accompanied by the CSV
it was plotted from so that every plotted point is traceable to a file:

  fig_primary_sn        ancestor_count vs measured ancestor_affected_count, Social Network,
                        with the y = x line and user-service labelled
  fig_rank_inversion    ancestor_count rank vs hybrid_criticality rank, all 11 SN services,
                        with compose-post-service highlighted
  fig_leave_one_out     post-hoc: primary rho recomputed with each service excluded
  fig_q3_artifact       the measurement artifact: per-service p95 under the old end-to-end
                        root-span scope versus the corrected own-server-span scope, Hotel
                        Reservation, recomputed here from the persisted pilot spans

paper/figures/figures_index.csv records what each figure shows and its data file.

Run: python paper/make_figures.py
"""
from __future__ import annotations

import glob
import gzip
import json
import os
from collections import defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(HERE)
FINAL = os.path.join(REPO, "analysis", "final")
OUT = os.path.join(HERE, "figures")
RCA = "analysis/final/run_confirmatory_analysis.py"

FACTOR, FLOOR_MS = 2.0, 1.0
INDEX = []


def save(fig, name, shows, data_file, source_file, source_script):
    os.makedirs(OUT, exist_ok=True)
    # PNG at 400 dpi so every figure is at least 3000 px wide (PeerJ); the PDF is vector.
    for ext in ("png", "pdf"):
        fig.savefig(os.path.join(OUT, "%s.%s" % (name, ext)), dpi=400,
                    bbox_inches="tight")
    plt.close(fig)
    INDEX.append({"figure": name, "shows": shows, "data_file": data_file,
                  "source_file": source_file, "source_script": source_script,
                  "formats": "png, pdf"})
    print("  %-22s -> %s.png / .pdf" % (name, name))


# ---------------------------------------------------------------- figure 1 ---
def fig_primary(svc):
    d = svc[(svc.app == "socialnetwork") & (svc.in_analysis_set)].copy()
    data = d[["service", "fault_type", "ancestor_count", "ancestor_affected_count"]]
    data.to_csv(os.path.join(OUT, "fig_primary_sn_data.csv"), index=False)

    fig, axes = plt.subplots(1, 2, figsize=(11, 4.8), sharey=True)
    for ax, ft in zip(axes, ("kill", "latency")):
        g = d[d.fault_type == ft]
        lim = [0, max(g.ancestor_count.max(), g.ancestor_affected_count.max()) + 0.6]
        ax.plot(lim, lim, ls="--", lw=1.2, color="0.55", zorder=1,
                label="y = x (perfect saturation)")
        jitter = np.linspace(-0.06, 0.06, len(g))
        for (_, r), j in zip(g.iterrows(), jitter):
            dep = r.ancestor_affected_count != r.ancestor_count
            ax.scatter(r.ancestor_count + j, r.ancestor_affected_count,
                       s=95 if dep else 55,
                       color="#c0392b" if dep else "#2c6fbb",
                       edgecolor="black" if dep else "none",
                       linewidth=1.1 if dep else 0, zorder=3)
            if dep:
                ax.annotate(r.service, (r.ancestor_count + j, r.ancestor_affected_count),
                            textcoords="offset points", xytext=(9, -3),
                            fontsize=9, fontweight="bold", color="#c0392b")
        ax.set_xlim(lim); ax.set_ylim(lim)
        ax.set_xlabel("caller count X (graph ancestors)")
        ax.set_title("%s faults" % ft)
        ax.grid(alpha=0.25, lw=0.6)
    axes[0].set_ylabel("degraded callers Y\n(median of 5 repetitions)")
    axes[0].legend(loc="upper left", fontsize=9, frameon=False)
    save(fig, "fig_primary_sn",
         "Caller count X against the measured number of degraded callers Y for each Social "
         "Network service under kill and latency faults; points on the dashed line y = x "
         "are saturated, and the labelled service departs from it",
         "paper/figures/fig_primary_sn_data.csv",
         "analysis/final/service_level_data.csv", RCA)


# ---------------------------------------------------------------- figure 2 ---
def fig_rank_inversion(ranks):
    d = ranks[ranks.in_analysis_set].copy().sort_values("rank_hybrid_criticality")
    data = d[["service", "ancestor_count", "hybrid_criticality",
              "rank_ancestor_count", "rank_hybrid_criticality"]]
    data.to_csv(os.path.join(OUT, "fig_rank_inversion_data.csv"), index=False)

    # Both rankings contain ties, so points and labels are spread vertically within each
    # tie group. The spread is cosmetic; the plotted rank is the value in the data file.
    def spread(col):
        pos = {}
        for rank, grp in d.groupby(col):
            names = list(grp.service)
            offs = np.linspace(-0.16 * (len(names) - 1), 0.16 * (len(names) - 1),
                               len(names))
            for nm, o in zip(names, offs):
                pos[nm] = float(rank) + float(o)
        return pos

    yl, yr = spread("rank_hybrid_criticality"), spread("rank_ancestor_count")

    fig, ax = plt.subplots(figsize=(9.6, 6.6))
    n = len(d)
    for _, r in d.iterrows():
        cp = r.service == "compose-post-service"
        ax.plot([0, 1], [yl[r.service], yr[r.service]],
                marker="o", ms=7 if cp else 5,
                color="#c0392b" if cp else "0.65",
                lw=2.4 if cp else 1.1, zorder=3 if cp else 2)
        ax.annotate("%s (%d)" % (r.service, r.rank_hybrid_criticality),
                    (0, yl[r.service]), textcoords="offset points", xytext=(-9, 0),
                    ha="right", va="center", fontsize=8.5,
                    fontweight="bold" if cp else "normal",
                    color="#c0392b" if cp else "0.3")
        ax.annotate("(%d) %s" % (r.rank_ancestor_count, r.service),
                    (1, yr[r.service]), textcoords="offset points", xytext=(9, 0),
                    ha="left", va="center", fontsize=8.5,
                    fontweight="bold" if cp else "normal",
                    color="#c0392b" if cp else "0.3")
    ax.set_xlim(-1.05, 2.05); ax.set_ylim(n + 0.8, 0.2)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["rank by\nhybrid metric HC", "rank by\ncaller count X"])
    ax.set_ylabel("rank (1 = most critical)")
    ax.set_yticks(range(1, n + 1))
    ax.grid(axis="y", alpha=0.25, lw=0.6)
    save(fig, "fig_rank_inversion",
         "Rank of the eleven Social Network services by the hybrid metric HC and by caller "
         "count X, with compose-post-service highlighted",
         "paper/figures/fig_rank_inversion_data.csv",
         "analysis/final/sn_predictor_ranks.csv", RCA)


# ---------------------------------------------------------------- figure 3 ---
def fig_leave_one_out(loo):
    d = loo[(loo.fault_type == "kill") &
            (~loo.service_excluded.str.startswith("NONE"))].copy()
    full = float(loo[(loo.fault_type == "kill") &
                     (loo.service_excluded.str.startswith("NONE"))].rho.iloc[0])
    d = d.sort_values("rho")
    d[["service_excluded", "n_services", "rho",
       "p_permutation_nominal_uncorrected"]].to_csv(
        os.path.join(OUT, "fig_leave_one_out_data.csv"), index=False)

    fig, ax = plt.subplots(figsize=(8.6, 5.0))
    colors = ["#c0392b" if s == "user-service" else "#7f8c8d" for s in d.service_excluded]
    # The highlighted bar is also hatched, so it does not depend on colour alone.
    hatches = ["///" if s == "user-service" else "" for s in d.service_excluded]
    bars = ax.barh(range(len(d)), d.rho, color=colors, height=0.66, edgecolor="black",
                   linewidth=0.6)
    for b, h in zip(bars, hatches):
        b.set_hatch(h)
    ax.axvline(full, color="#2c6fbb", ls="--", lw=1.6,
               label="full 11-service set (rho = %.3f)" % full)
    ax.set_yticks(range(len(d)))
    ax.set_yticklabels(d.service_excluded, fontsize=9)
    ax.set_xlabel("Spearman rho between X and Y with that service withheld")
    ax.set_ylabel("service withheld")
    ax.set_xlim(0, 1.06)
    for i, v in enumerate(d.rho):
        ax.text(v + 0.012, i, "%.3f" % v, va="center", fontsize=8.5)
    # Outside the plot area, so it cannot cover bars, value labels or the reference line.
    ax.legend(loc="upper left", bbox_to_anchor=(1.02, 1.0), fontsize=9, frameon=False)
    ax.grid(axis="x", alpha=0.25, lw=0.6)
    save(fig, "fig_leave_one_out",
         "Post hoc leave-one-out check: Spearman's rho between X and Y on Social Network "
         "under kill faults, recomputed with each service withheld",
         "paper/figures/fig_leave_one_out_data.csv",
         "analysis/final/leave_one_out.csv", "analysis/final/leave_one_out.py")


# ---------------------------------------------------------------- figure 4 ---
def q3_scopes(path):
    """Per-service p95 under both scopes, from one persisted span window.

    OLD scope -- 'end_to_end_root': every service present in a trace is charged the trace's
    ROOT span duration, so all services on a slow trace report the same tail.
    NEW scope -- own server spans only.
    """
    d = json.load(gzip.open(os.path.join(REPO, path), "rt", encoding="utf-8"))
    old, new = defaultdict(list), defaultdict(list)
    for tr in d["traces"]:
        pmap = {k: v["serviceName"] for k, v in tr["processes"].items()}
        roots = [s for s in tr["spans"] if not s.get("references")]
        if not roots:
            continue
        root_ms = max(s["duration"] for s in roots) / 1000.0
        present = set()
        for s in tr["spans"]:
            svc = pmap.get(s["processID"])
            if svc is None:
                continue
            present.add(svc)
            tags = {t["key"]: t["value"] for t in s["tags"]}
            if tags.get("span.kind") == "server":
                new[svc].append(s["duration"] / 1000.0)
        for svc in present:
            old[svc].append(root_ms)
    out = {}
    for svc in set(old) | set(new):
        out[svc] = {
            "old_p95": float(np.percentile(old[svc], 95)) if old.get(svc) else np.nan,
            "new_p95": float(np.percentile(new[svc], 95)) if new.get(svc) else np.nan,
        }
    return out


def flagged(base, fault):
    if base is None or fault is None:
        return False
    if not np.isfinite(base) or not np.isfinite(fault) or base <= 0:
        return False
    return fault > FACTOR * base and fault - base >= FLOOR_MS


def fig_q3():
    runs = sorted(glob.glob(os.path.join(
        REPO, "data", "pilot",
        "pilot_hotelreservation_search_latency_rep*_2026-09-26T*.json")))
    if not runs:
        print("  SKIP fig_q3_artifact: SOURCE NOT FOUND (no 2026-09-26 HR pilot runs)")
        return

    rows = []
    for rf in runs:
        r = json.load(open(rf, encoding="utf-8"))
        rep = r.get("repetition") or r.get("rep")
        b = q3_scopes(r["raw_spans"]["baseline_window"]["path"])
        a = q3_scopes(r["raw_spans"]["fault_window"]["path"])
        for svc in sorted(set(b) | set(a)):
            ob, of = b.get(svc, {}).get("old_p95"), a.get(svc, {}).get("old_p95")
            nb, nf = b.get(svc, {}).get("new_p95"), a.get(svc, {}).get("new_p95")
            rows.append({
                "run": os.path.basename(rf), "repetition": rep, "service": svc,
                "faulted": svc == r["service"],
                "old_baseline_p95_ms": ob, "old_fault_p95_ms": of,
                "old_flagged": flagged(ob, of),
                "new_baseline_p95_ms": nb, "new_fault_p95_ms": nf,
                "new_flagged": flagged(nb, nf),
            })
    df = pd.DataFrame(rows)
    df.to_csv(os.path.join(OUT, "fig_q3_artifact_data.csv"), index=False)

    rep1 = df[df.repetition == df.repetition.min()].sort_values("service")
    svcs = list(rep1.service)
    x = np.arange(len(svcs))
    fig, axes = plt.subplots(1, 2, figsize=(12.6, 5.0), sharey=True)
    for ax, (bcol, fcol, flag, title) in zip(axes, [
            ("old_baseline_p95_ms", "old_fault_p95_ms", "old_flagged",
             "OLD scope: end-to-end root span\n(every service charged the trace tail)"),
            ("new_baseline_p95_ms", "new_fault_p95_ms", "new_flagged",
             "CORRECTED scope: the service's own server spans")]):
        ax.bar(x - 0.2, rep1[bcol], width=0.4, label="baseline p95", color="#8fb8de",
               edgecolor="black", linewidth=0.6)
        # Fault bars are hatched so the two series do not depend on colour alone.
        ax.bar(x + 0.2, rep1[fcol], width=0.4, label="fault p95", color="#c0392b",
               hatch="///", edgecolor="black", linewidth=0.6)
        ax.set_yscale("log")
        ax.set_xticks(x)
        ax.set_xticklabels([("%s *" % s) if f else s
                            for s, f in zip(svcs, rep1[flag])],
                           rotation=45, ha="right", fontsize=9)
        ax.set_title("%s\nflagged: %s" % (title, ", ".join(rep1[rep1[flag]].service) or "none"),
                     fontsize=10)
        ax.grid(axis="y", alpha=0.25, lw=0.6, which="both")
    axes[0].set_ylabel("p95 latency (ms, log scale)")
    # One legend for both panels, outside the plot area so it covers no bar.
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", bbox_to_anchor=(0.5, -0.02), ncol=2, fontsize=10,
               frameon=False)
    # Counts are read off the data, never asserted: exclude the faulted service itself,
    # which is expected to be flagged under either scope.
    nf = rep1[~rep1.faulted]
    n_old, n_new = int(nf.old_flagged.sum()), int(nf.new_flagged.sum())
    save(fig, "fig_q3_artifact",
         "Per-service p95 on Hotel Reservation under a latency fault in search, measured on "
         "the end-to-end root span of each trace (left) and on each service's own spans "
         "(right); an asterisk marks a service flagged as degraded",
         "paper/figures/fig_q3_artifact_data.csv",
         "data/pilot/pilot_hotelreservation_search_latency_rep*_2026-09-26T*.json "
         "+ data/spans/", "paper/make_figures.py")


# ------------------------------------------- figures added 2026-10-20 (IEEE) ---

def numbers():
    df = pd.read_csv(os.path.join(HERE, "numbers.csv"), dtype=str, keep_default_na=False)
    return dict(zip(df.claim_id, df.value))


def box(ax, x, y, w, h, title, sub="", fc="#ffffff", ec="#333333", fs=8.5, sfs=6.5):
    from matplotlib.patches import FancyBboxPatch
    ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0.012,rounding_size=0.02",
                                fc=fc, ec=ec, lw=0.9))
    ax.text(x + w / 2, y + h * (0.64 if sub else 0.5), title, ha="center", va="center",
            fontsize=fs, fontweight="bold")
    if sub:
        ax.text(x + w / 2, y + h * 0.28, sub, ha="center", va="center", fontsize=sfs,
                family="monospace", color="#333333")


def arrow(ax, x0, y0, x1, y1, text="", fs=6.5, color="#333333"):
    ax.annotate("", xy=(x1, y1), xytext=(x0, y0),
                arrowprops=dict(arrowstyle="-|>", lw=0.9, color=color,
                                shrinkA=0, shrinkB=0))
    if text:
        ax.text((x0 + x1) / 2, (y0 + y1) / 2, text, fontsize=fs, ha="center", va="bottom",
                color=color, backgroundcolor="white")


# Each step of the campaign pipeline and the repository files that carry it out. The figure
# is drawn from this list, and every file must exist.
PIPELINE = [
    ("Deploy stack", "tools/run_campaign.py (stack_up, stack_healthy)",
     ["tools/run_campaign.py", "infra/docker-compose.override.yml",
      "infra/hotel-compose.override.yml"]),
    ("Locust workload", "infra/_locustfile_*.py; run_pilot.start_load",
     ["infra/_locustfile_baseline.py", "infra/_locustfile_hotel.py", "tools/run_pilot.py"]),
    ("Trace collection (Jaeger)", "measurement/metrics_collector.py",
     ["measurement/metrics_collector.py"]),
    ("Graph reconstruction", "tools/extract_graph.py -> data/graphs/",
     ["tools/extract_graph.py", "data/graphs/sn_CANONICAL.json",
      "data/graphs/hr_CANONICAL.json"]),
    ("Predictor computation", "tools/build_predictor_table.py; centrality/",
     ["tools/build_predictor_table.py", "centrality/compute_centrality.py",
      "centrality/hybrid_weight_optimizer.py"]),
    ("Preregistration lock", "PREREGISTRATION_v3_LOCKED.md",
     ["_audit/preregistration_versions/PREREGISTRATION_v3_LOCKED.md"]),
    ("Fault injection (Pumba kill / netem)", "faultinjection/fault_config.py; run_pilot.one_run",
     ["faultinjection/fault_config.py", "tools/run_pilot.py"]),
    ("Per-service metric extraction", "measurement/metrics_collector.py",
     ["measurement/metrics_collector.py"]),
    ("Blast-radius classification", "measurement/blast_radius.py",
     ["measurement/blast_radius.py"]),
    ("Recovery probe", "measurement/recovery_probe.py", ["measurement/recovery_probe.py"]),
    ("Integrity gates", "tools/audit_run_topology.py; tools/audit_baseline_sanity.py",
     ["tools/audit_run_topology.py", "tools/audit_baseline_sanity.py"]),
    ("Statistical analysis", "analysis/final/run_confirmatory_analysis.py",
     ["analysis/final/run_confirmatory_analysis.py", "analysis/final/fast_stats.py"]),
]


def fig_pipeline():
    nums = numbers()
    rows = []
    for i, (step, sub, files) in enumerate(PIPELINE, 1):
        for f in files:
            if not os.path.isfile(os.path.join(REPO, f)):
                raise SystemExit("pipeline figure names a missing file: %s" % f)
        rows.append({"step": i, "name": step, "files": "; ".join(files)})
    pd.DataFrame(rows).to_csv(os.path.join(OUT, "fig_pipeline_data.csv"), index=False)

    fig, ax = plt.subplots(figsize=(7.2, 5.4))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    w, h, gap = 0.42, 0.115, 0.034
    cols = [(0.02, PIPELINE[:6], range(1, 7)), (0.56, PIPELINE[6:], range(7, 13))]
    tops = 0.92
    geo = []
    for x, steps, nos in cols:
        for k, ((step, sub, _), n) in enumerate(zip(steps, nos)):
            y = tops - k * (h + gap) - h
            fc = "#eef3fb" if n <= 6 else ("#fdf2e9" if n <= 10 else "#edf7ee")
            box(ax, x, y, w, h, "%d. %s" % (n, step), sub.replace("; ", "\n"), fc=fc,
                fs=7.8, sfs=5.6)
            geo.append((x, y))
    for (xa, ya), (xb, yb) in list(zip(geo[:5], geo[1:6])) + list(zip(geo[6:11], geo[7:12])):
        arrow(ax, xa + w / 2, ya, xb + w / 2, yb + h)
    # 6 -> 7 through the gap between the columns
    (x6, y6), (x7, y7) = geo[5], geo[6]
    xm = (x6 + w + x7) / 2
    ax.plot([x6 + w, xm, xm], [y6 + h / 2, y6 + h / 2, y7 + h / 2], color="#333333", lw=0.9)
    arrow(ax, xm, y7 + h / 2, x7, y7 + h / 2)
    ax.text(0.23, 0.955, "Before the campaign", ha="center", fontsize=7.5, style="italic")
    ax.text(0.77, 0.955, "Steps 7-10 in each of the %s runs; 11-12 after the campaign"
            % nums["campaign_runs_total"], ha="center", fontsize=7.5, style="italic")
    save(fig, "fig_pipeline",
         "Methodology pipeline in execution order; each box names the repository files "
         "that carry out the step, and the steps from fault injection to the recovery probe "
         "repeat for every run",
         "paper/figures/fig_pipeline_data.csv", "repository files listed in the figure",
         "paper/make_figures.py")

def fig_deployment():
    import importlib.util
    import sys as _sys
    nums = numbers()
    _sys.path.insert(0, REPO)
    spec = importlib.util.spec_from_file_location("run_pilot",
                                                  os.path.join(REPO, "tools", "run_pilot.py"))
    rp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(rp)
    port = lambda url: url.rsplit(":", 1)[1]  # noqa: E731
    sn, hr = rp.APPS["socialnetwork"], rp.APPS["hotelreservation"]

    fig, ax = plt.subplots(figsize=(7.2, 4.6))
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")
    from matplotlib.patches import FancyBboxPatch
    ax.add_patch(FancyBboxPatch((0.01, 0.02), 0.98, 0.94, boxstyle="round,pad=0.005",
                                fc="#fafafa", ec="#555555", lw=1))
    ax.text(0.03, 0.925, "Host: %s, %s cores / %s threads, %s GB RAM"
            % (nums["testbed_host_os"], nums["testbed_cpu_cores"],
               nums["testbed_cpu_logical"], nums["testbed_host_ram_gb"]),
            fontsize=7.5, fontweight="bold", va="center")
    ax.add_patch(FancyBboxPatch((0.40, 0.05), 0.57, 0.82, boxstyle="round,pad=0.005",
                                fc="#eef3fb", ec="#4a6fa5", lw=1))
    ax.text(0.42, 0.835, "Docker Desktop %s, %s VM, %s GiB"
            % (nums["version_docker_desktop"], nums["testbed_docker_backend"],
               nums["testbed_docker_vm_gib"]), fontsize=7.5, fontweight="bold", va="center")
    box(ax, 0.43, 0.52, 0.27, 0.26, "Application stack",
        "one stack at a time\nSocial Network: %s containers\nHotel Reservation: %s"
        % (nums["testbed_containers_sn"], nums["testbed_containers_hr"]),
        fc="#ffffff", fs=8, sfs=6.3)
    box(ax, 0.76, 0.52, 0.19, 0.26, "Jaeger %s" % nums["version_jaeger"],
        "all-in-one\n%s\nstorage" % nums["testbed_jaeger_storage"], fc="#ffffff", fs=8,
        sfs=6.3)
    box(ax, 0.43, 0.09, 0.27, 0.19, "Pumba container",
        "docker run --rm\nmounts the Docker socket", fc="#ffffff", fs=8, sfs=6.3)
    box(ax, 0.04, 0.60, 0.22, 0.20, "Locust %s" % nums["version_locust"],
        "%s users\nhost process" % nums["protocol_load_users"], fc="#ffffff", fs=8, sfs=6.3)
    box(ax, 0.04, 0.09, 0.22, 0.30, "Campaign runner",
        "run_campaign.py\nPython %s" % nums["version_python"], fc="#ffffff", fs=8, sfs=6.3)

    def lab(x, y, t, ha="center"):
        ax.text(x, y, t, fontsize=6.6, ha=ha, va="bottom", color="#222222")
    # load: label above the arrow
    arrow(ax, 0.26, 0.68, 0.43, 0.68)
    lab(0.33, 0.69, "HTTP\n:%s / :%s" % (port(sn["url"]), port(hr["url"])))
    # spans: label above the arrow
    arrow(ax, 0.70, 0.65, 0.76, 0.65)
    lab(0.73, 0.66, "spans")
    # trace queries: under the application box, up into Jaeger
    ax.plot([0.26, 0.855], [0.43, 0.43], color="#333333", lw=0.9)
    arrow(ax, 0.855, 0.43, 0.855, 0.52)
    lab(0.585, 0.44, "trace queries :%s / :%s" % (port(sn["jaeger"]), port(hr["jaeger"])),
        ha="left")
    # docker CLI: its own space, label above the arrow
    arrow(ax, 0.26, 0.18, 0.43, 0.18)
    lab(0.33, 0.19, "docker CLI")
    # Pumba acts on the stack: label to the right of the arrow, below the trace line
    arrow(ax, 0.565, 0.28, 0.565, 0.52)
    lab(0.58, 0.32, "kill / netem", ha="left")
    # runner starts and stops Locust
    arrow(ax, 0.15, 0.39, 0.15, 0.60)
    lab(0.165, 0.47, "start / stop", ha="left")
    pd.DataFrame([{"element": k, "value": v} for k, v in (
        ("host", nums["testbed_host_os"]), ("cpu_cores", nums["testbed_cpu_cores"]),
        ("vm_gib", nums["testbed_docker_vm_gib"]),
        ("containers_sn", nums["testbed_containers_sn"]),
        ("containers_hr", nums["testbed_containers_hr"]),
        ("gateway_port_sn", port(sn["url"])), ("gateway_port_hr", port(hr["url"])),
        ("jaeger_port_sn", port(sn["jaeger"])), ("jaeger_port_hr", port(hr["jaeger"])))]) \
        .to_csv(os.path.join(OUT, "fig_deployment_data.csv"), index=False)
    save(fig, "fig_deployment",
         "Testbed deployment: the host, the Docker Desktop VM with the application stack, "
         "Jaeger and Pumba containers, and the host-side Locust and campaign runner",
         "paper/figures/fig_deployment_data.csv",
         "paper/numbers.csv + tools/run_pilot.py (APPS)", "paper/make_figures.py")

def fig_service_graph(app, short, label):
    import networkx as nx
    g = json.load(open(os.path.join(REPO, "data", "graphs", "%s_CANONICAL.json" % short),
                       encoding="utf-8"))
    G = nx.node_link_graph(g, edges="edges")
    gateway = [n for n in G.nodes if G.in_degree(n) == 0]
    level = {n: 0 for n in G.nodes}
    for n in nx.topological_sort(G):            # layered by longest path from the gateway
        for m in G.successors(n):
            level[m] = max(level[m], level[n] + 1)
    layers = defaultdict(list)
    for n, lv in level.items():
        layers[lv].append(n)
    order = {lv: sorted(ns) for lv, ns in layers.items()}
    for _ in range(4):                          # barycentre ordering to reduce crossings
        for lv in sorted(order)[1:]:
            idx = {n: i - (len(order[l2]) - 1) / 2
                   for l2 in order if l2 < lv for i, n in enumerate(order[l2])}

            def bary(n):
                ps = [idx[q] for q in G.predecessors(n) if q in idx]
                return (sum(ps) / len(ps)) if ps else 0
            order[lv] = sorted(order[lv], key=lambda n: (bary(n), n))
    pos = {}
    for lv, ns in order.items():
        for k, n in enumerate(ns):
            pos[n] = (lv * 3.0, -(k - (len(ns) - 1) / 2) * 0.9)
    tall = max(len(v) for v in order.values())
    fig, ax = plt.subplots(figsize=(7.2, 0.42 * tall + 0.9))
    texts = {}
    for n, (x, y) in pos.items():
        gw = n in gateway
        texts[n] = ax.text(x, y, n + ("\n(gateway)" if gw else ""), ha="center",
                           va="center", fontsize=6.5, zorder=3,
                           bbox=dict(boxstyle="round,pad=0.3",
                                     fc="#f6d7b0" if gw else "#eef3fb",
                                     ec="#b5651d" if gw else "#4a6fa5", lw=0.9))
    xs = [p[0] for p in pos.values()]
    ys = [p[1] for p in pos.values()]
    ax.set_xlim(min(xs) - 1.4, max(xs) + 1.4)
    ax.set_ylim(min(ys) - 0.6, max(ys) + 0.6)
    ax.axis("off")
    # Arrows run from the edge of the caller's label box to the edge of the callee's.
    fig.canvas.draw()
    inv = ax.transData.inverted()
    boxes = {n: inv.transform(t.get_bbox_patch().get_window_extent())
             for n, t in texts.items()}

    def exit_point(n, other):
        (x0, y0), (x1, y1) = boxes[n]
        cx, cy = pos[n]
        dx, dy = other[0] - cx, other[1] - cy
        ts = [t for t in ((x1 - cx) / dx if dx > 0 else (x0 - cx) / dx if dx < 0 else 9,
                          (y1 - cy) / dy if dy > 0 else (y0 - cy) / dy if dy < 0 else 9)
              if t > 0]
        t = min(ts)
        return cx + t * dx, cy + t * dy
    for u, v in G.edges:
        a = exit_point(u, pos[v])
        b = exit_point(v, pos[u])
        ax.annotate("", xy=b, xytext=a, zorder=2,
                    arrowprops=dict(arrowstyle="-|>", lw=0.7, color="#555555",
                                    shrinkA=0, shrinkB=0, mutation_scale=8))
    pd.DataFrame([{"caller": u, "callee": v, "call_count": d.get("call_count")}
                  for u, v, d in G.edges(data=True)]) \
        .to_csv(os.path.join(OUT, "fig_graph_%s_data.csv" % short), index=False)
    save(fig, "fig_graph_%s" % short,
         "%s dependency graph as observed in traces: %d services and %d caller-to-callee "
         "edges, gateway marked" % (label, G.number_of_nodes(), G.number_of_edges()),
         "paper/figures/fig_graph_%s_data.csv" % short,
         "data/graphs/%s_CANONICAL.json" % short, "paper/make_figures.py")

def fig_weight_sensitivity():
    ws = pd.read_csv(os.path.join(FINAL, "weight_sensitivity.csv"))
    panels = [("socialnetwork", "kill", "ancestor_affected_count",
               "(a) Social Network,\ndegraded callers Y"),
              ("hotelreservation", "kill", "ancestor_affected_count",
               "(b) Hotel Reservation,\ndegraded callers Y"),
              ("socialnetwork", "kill", "delta_error_rate",
               "(c) Social Network,\ngateway error rate (exploratory)"),
              ("hotelreservation", "kill", "delta_error_rate",
               "(d) Hotel Reservation,\ngateway error rate (exploratory)")]
    fig, axes = plt.subplots(2, 2, figsize=(5.2, 4.9))
    s3 = np.sqrt(3) / 2
    for ax, (app, fault, outcome, title) in zip(axes.flat, panels):
        d = ws[(ws.architecture == app) & (ws.fault_type == fault) & (ws.outcome == outcome)]
        x = d.w_out + d.w_btw / 2
        y = d.w_btw * s3
        ok = d.spearman_rho.notna()
        sc = ax.scatter(x[ok], y[ok], c=d.spearman_rho[ok], cmap="RdBu_r", vmin=-1, vmax=1,
                        s=11, linewidths=0)
        ax.scatter(x[~ok], y[~ok], marker="x", c="#555555", s=16, linewidths=0.9)
        r = d[d.is_reported_triplet]
        ax.scatter(r.w_out + r.w_btw / 2, r.w_btw * s3, marker="o", s=55,
                   facecolors="none", edgecolors="black", linewidths=1.2)
        ax.plot([0, 1, 0.5, 0], [0, 0, s3, 0], color="#444444", lw=0.6)
        ax.text(0.0, -0.05, "$w_{in}$=1", fontsize=6.5, ha="center", va="top")
        ax.text(1.0, -0.05, "$w_{out}$=1", fontsize=6.5, ha="center", va="top")
        ax.text(0.5, s3 + 0.03, "$w_{btw}$=1", fontsize=6.5, ha="center", va="bottom")
        ax.set_title(title, fontsize=7)
        ax.set_xlim(-0.12, 1.12)
        ax.set_ylim(-0.16, 1.0)
        ax.set_aspect("equal")
        ax.axis("off")
    fig.subplots_adjust(right=0.86, hspace=0.30, wspace=0.05)
    cax = fig.add_axes([0.89, 0.25, 0.025, 0.5])
    cb = fig.colorbar(sc, cax=cax)
    cb.set_label("Spearman rho", fontsize=7)
    cb.ax.tick_params(labelsize=6.5)
    save(fig, "fig_weight_sensitivity",
         "Post hoc weight sensitivity: Spearman's rho of the hybrid metric against degraded "
         "callers (a, b) and the gateway error rate (c, d) for all 231 weight triplets under "
         "kill faults (latency faults give identical results for degraded callers); circled: "
         "the reported weights 0.4/0.4/0.2; cross: metric constant",
         "analysis/final/weight_sensitivity.csv", "analysis/final/weight_sensitivity.csv",
         "paper/make_figures.py")

def fig_attribution_replay():
    """Share of pairs flagged under each attribution scope, from the post hoc replay."""
    s = pd.read_csv(os.path.join(FINAL, "attribution_replay_summary.csv"))
    s = s[(s.app == "all") & (s.fault_type != "all")]
    s.to_csv(os.path.join(OUT, "fig_attribution_replay_data.csv"), index=False)
    rels = (("ancestor", "callers"), ("descendant", "callees"), ("unrelated", "unrelated"))
    scopes = ((-0.2, "own_flagged", "#2c6fbb", "", "own spans of the service"),
              (0.2, "end_to_end_flagged", "#c0392b", "///", "end-to-end root span of the trace"))

    fig, axes = plt.subplots(1, 2, figsize=(7.0, 3.0), sharey=True)
    x = np.arange(len(rels))
    for ax, ft in zip(axes, ("kill", "latency")):
        g = s[s.fault_type == ft].set_index("relation")
        for off, col, color, hatch, label in scopes:
            share = [100.0 * g.loc[r, col] / g.loc[r, "pairs"] for r, _ in rels]
            ax.bar(x + off, share, width=0.36, color=color, hatch=hatch, edgecolor="black",
                   linewidth=0.6, label=label)
            for xi, h, (r, _) in zip(x, share, rels):
                # Labels are wider than bars, so each one grows away from its neighbour.
                ax.text(xi + off + (0.17 if off < 0 else -0.17), h + 2,
                        "%d/%d" % (g.loc[r, col], g.loc[r, "pairs"]),
                        ha="right" if off < 0 else "left", va="bottom", fontsize=7)
        ax.set_xticks(x)
        ax.set_xticklabels([lab for _, lab in rels], fontsize=9)
        ax.set_xlim(-0.78, 2.78)
        ax.set_ylim(0, 118)
        ax.set_title("%s faults" % ft, fontsize=10)
        ax.grid(axis="y", alpha=0.25, lw=0.6)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("pairs flagged as degraded (%)", fontsize=9)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=2, fontsize=9,
               frameon=False)
    save(fig, "fig_attribution_replay",
         "Share of run-service pairs flagged as degraded under own-span and end-to-end "
         "attribution, on the same traces, by relation to the faulted service",
         "paper/figures/fig_attribution_replay_data.csv",
         "analysis/final/attribution_replay_summary.csv",
         "analysis/final/attribution_direction_replay.py")


def fig_gateway_outcomes(svc):
    """Social Network service medians against the gateway outcomes, for two predictors."""
    d = svc[(svc.app == "socialnetwork") & (svc.in_analysis_set)]
    exp = pd.read_csv(os.path.join(FINAL, "exploratory_family.csv"))
    d[["service", "fault_type", "ancestor_count", "hybrid_criticality", "delta_error_rate",
       "delta_p95_ms"]].to_csv(os.path.join(OUT, "fig_gateway_outcomes_data.csv"), index=False)
    columns = (("kill", "delta_error_rate", "gateway error rate (kill)"),
               ("latency", "delta_p95_ms", "gateway Δp95, ms (latency)"))
    rows = (("ancestor_count", "caller count X"), ("hybrid_criticality", "hybrid metric HC"))

    fig, axes = plt.subplots(2, 2, figsize=(7.0, 5.2), sharey="col")
    for i, (pred, xlabel) in enumerate(rows):
        for j, (ft, outcome, ylabel) in enumerate(columns):
            ax = axes[i][j]
            g = d[d.fault_type == ft].sort_values("service")
            t = exp[(exp.architecture == "socialnetwork") & (exp.fault_type == ft) &
                    (exp.outcome == outcome) & (exp.predictor == pred)].iloc[0]
            # The caller count takes few values, so tied points are spread sideways.
            spread = np.linspace(-0.07, 0.07, len(g)) if pred == "ancestor_count" else 0 * g[pred]
            xs = g[pred].to_numpy() + np.asarray(spread)
            is_cp = (g.service == "compose-post-service").to_numpy()
            ax.scatter(xs[~is_cp], g[outcome].to_numpy()[~is_cp], s=45, color="#2c6fbb",
                       edgecolor="white", linewidth=0.6, zorder=3)
            ax.scatter(xs[is_cp], g[outcome].to_numpy()[is_cp], s=70, marker="D",
                       color="#c0392b", edgecolor="black", linewidth=0.8, zorder=4)
            # The label sits on the side of the point that faces the middle of the panel.
            left = pred != "ancestor_count"
            ax.annotate("compose-post", (xs[is_cp][0], g[outcome].to_numpy()[is_cp][0]),
                        textcoords="offset points", xytext=(-7, -3) if left else (6, 5),
                        ha="right" if left else "left", fontsize=8)
            ax.set_title(("ρ = %.3f, adjusted p = %.4f" % (t.spearman_rho, t.p_bh_adjusted)
                          ).replace("-", "−"), fontsize=9)
            if pred == "ancestor_count":
                ax.set_xticks(sorted(g[pred].unique()))
            ax.set_xlabel(xlabel, fontsize=9)
            ax.set_ylabel(ylabel, fontsize=9)
            ax.tick_params(labelsize=8)
            ax.grid(alpha=0.25, lw=0.6)
            ax.set_axisbelow(True)
    fig.tight_layout()
    save(fig, "fig_gateway_outcomes",
         "Social Network service medians of the gateway outcomes against caller count and "
         "the hybrid metric",
         "paper/figures/fig_gateway_outcomes_data.csv",
         "analysis/final/service_level_data.csv + exploratory_family.csv", RCA)


# Methods in a fixed order and colour, with hatching so they stay apart in grey print.
METHOD_STYLE = (("end_to_end", "end-to-end", "#7a7a7a", ""),
                ("inclusive", "inclusive own span", "#d4882b", "..."),
                ("decomposed", "decomposed (self + edge)", "#2c6fbb", "///"))


def fig_decomposition():
    """Schematic of one request: where self time and edge time sit. Not measured data."""
    from matplotlib.patches import Rectangle
    fig, ax = plt.subplots(figsize=(7.0, 2.6))
    rows = [("gateway", 0.0, 10.0), ("service x", 1.6, 7.2), ("service y", 3.6, 3.0)]
    for i, (name, a, w) in enumerate(rows):
        y = 2 - i
        ax.add_patch(Rectangle((a, y + 0.15), w, 0.5, fc="#dfe9f5", ec="#333333", lw=0.8))
        ax.text(-0.25, y + 0.4, name, ha="right", va="center", fontsize=9)
    # client spans (the calls) drawn as thin bars inside the caller's row
    for y, a, w in ((2, 1.0, 8.4), (1, 3.0, 4.2)):
        ax.add_patch(Rectangle((a, y + 0.05), w, 0.12, fc="#555555", ec="none"))
    # self time of x (x's span minus its call to y) and edge time (call minus callee span)
    ax.add_patch(Rectangle((1.6, 1 + 0.15), 1.4, 0.5, fc="#2c6fbb", ec="none", alpha=0.85))
    ax.add_patch(Rectangle((7.2, 1 + 0.15), 1.6, 0.5, fc="#2c6fbb", ec="none", alpha=0.85))
    ax.add_patch(Rectangle((3.0, 1 + 0.05), 0.6, 0.12, fc="#c0392b", ec="none"))
    ax.add_patch(Rectangle((6.6, 1 + 0.05), 0.6, 0.12, fc="#c0392b", ec="none"))
    ax.annotate("self time of x", (2.3, 1.2), (1.4, 0.3), ha="center", fontsize=8.5,
                arrowprops=dict(arrowstyle="-", lw=0.6))
    ax.annotate("edge time x→y\n(network and queueing)", (6.9, 1.1), (8.6, 0.25),
                ha="center", fontsize=8.5, arrowprops=dict(arrowstyle="-", lw=0.6))
    ax.text(5.0, -0.55, "client span (call) = edge time + callee's server span;   "
            "server span = self time + calls", ha="center", fontsize=8.5)
    ax.set_xlim(-2.2, 10.6)
    ax.set_ylim(-0.8, 3.1)
    ax.axis("off")
    save(fig, "fig_decomposition",
         "Schematic of one request across three services: the server span of x splits into "
         "its self time and its call to y, and the call splits into edge time and y's server span",
         "", "measurement/attribution.py", "paper/make_figures.py")


def fig_pilot_localisation():
    """Pilot (Study 1 latency runs): top-1 credit by method, and delay magnitude recovered."""
    P = os.path.join(REPO, "analysis", "pilot_v4")
    s = pd.read_csv(os.path.join(P, "p1_localisation_summary.csv"))
    r = pd.read_csv(os.path.join(P, "p1_localisation_runs.csv"))
    s = s[s.fault_type == "latency"]
    r = r[r.fault_type == "latency"].copy()
    injected = float(numbers()["fault_latency_delay_ms"])
    s.to_csv(os.path.join(OUT, "fig_pilot_localisation_data.csv"), index=False)

    fig, (a1, a2) = plt.subplots(1, 2, figsize=(7.2, 3.0), gridspec_kw={"width_ratios": [1.2, 1]})
    apps = [("socialnetwork", "Social\nNetwork"), ("hotelreservation", "Hotel\nReservation"),
            ("all", "both")]
    x = np.arange(len(apps))
    for j, (m, label, color, hatch) in enumerate(METHOD_STYLE):
        g = s.set_index("app").loc[[a for a, _ in apps]]
        val, lo, hi = g[f"{m}_top1"], g[f"{m}_top1_lo"], g[f"{m}_top1_hi"]
        a1.bar(x + (j - 1) * 0.26, val, width=0.24, color=color, hatch=hatch, edgecolor="black",
               linewidth=0.5, label=label,
               yerr=[val - lo, hi - val], error_kw=dict(lw=0.8, capsize=2))
    a1.set_xticks(x)
    a1.set_xticklabels([n for _, n in apps], fontsize=8.5)
    a1.set_ylim(0, 1.08)
    a1.set_ylabel("top-1 localisation credit", fontsize=9)
    a1.set_title("(a) injected service ranked first", fontsize=9.5)
    a1.grid(axis="y", alpha=0.25, lw=0.6)
    a1.set_axisbelow(True)

    vals = []
    for j, (app, name) in enumerate(apps[:2]):
        g = r[r.app == app]
        v = np.concatenate([g.edge_out_increase_ms.dropna(), g.edge_in_increase_ms.dropna()])
        vals.append(v)
        jit = np.linspace(-0.18, 0.18, len(v))
        a2.scatter(np.full(len(v), j) + jit, v, s=10, color="#2c6fbb", alpha=0.7, lw=0)
    a2.axhline(injected, color="#c0392b", lw=1.2, ls="--", label="injected delay")
    a2.set_xticks([0, 1])
    a2.set_xticklabels([n for _, n in apps[:2]], fontsize=8.5)
    a2.set_xlim(-0.6, 1.6)
    a2.set_ylabel("edge-time increase on the\ninjected service's calls (ms)", fontsize=9)
    a2.set_title("(b) delay magnitude recovered", fontsize=9.5)
    a2.legend(fontsize=7.5, frameon=False, loc="lower center")
    a2.grid(axis="y", alpha=0.25, lw=0.6)
    a2.set_axisbelow(True)
    h, l = a1.get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=3, fontsize=7.5,
               frameon=False)
    fig.tight_layout()
    save(fig, "fig_pilot_localisation",
         "Pilot on Study 1 latency runs: top-1 localisation credit of the three attribution "
         "methods with cluster-bootstrap intervals, and the median edge-time increase on the "
         "injected service's calls in each run against the injected delay",
         "paper/figures/fig_pilot_localisation_data.csv",
         "analysis/pilot_v4/p1_localisation_runs.csv", "analysis/pilot_v4/pilot_v4.py")


def fig_study3():
    """Study 3: top-1 credit by fault type and method, per system."""
    sm = pd.read_csv(os.path.join(REPO, "analysis", "study3", "study3_summary.csv"))
    sm.to_csv(os.path.join(OUT, "fig_study3_data.csv"), index=False)
    systems = [("RE2-OB", "Online Boutique"), ("RE2-TT", "Train Ticket")]
    faults = sorted(f for f in sm.fault.unique() if f != "all")
    fig, axes = plt.subplots(1, 2, figsize=(7.2, 3.0), sharey=True)
    for ax, (sysid, name) in zip(axes, systems):
        g = sm[(sm.system == sysid)].set_index("fault")
        cols = faults + ["all"]
        x = np.arange(len(cols))
        for j, (m, label, color, hatch) in enumerate(METHOD_STYLE):
            v = [g.loc[f, f"{m}_top1"] if f in g.index else np.nan for f in cols]
            ax.bar(x + (j - 1) * 0.26, v, width=0.24, color=color, hatch=hatch,
                   edgecolor="black", linewidth=0.5, label=label)
        u = [g.loc[f, "uniform_top1"] if f in g.index else np.nan for f in cols]
        ax.scatter(x, u, marker="_", s=180, color="black", zorder=4, label="uniform random")
        ax.set_xticks(x)
        ax.set_xticklabels(cols, fontsize=8, rotation=30)
        ax.set_title(name, fontsize=9.5)
        ax.set_ylim(0, 1.05)
        ax.grid(axis="y", alpha=0.25, lw=0.6)
        ax.set_axisbelow(True)
    axes[0].set_ylabel("top-1 localisation credit", fontsize=9)
    h, l = axes[0].get_legend_handles_labels()
    fig.legend(h, l, loc="upper center", bbox_to_anchor=(0.5, 0.02), ncol=4, fontsize=7.5,
               frameon=False)
    fig.tight_layout()
    save(fig, "fig_study3",
         "Study 3 on RCAEval RE2: top-1 localisation credit of the three attribution methods by "
         "fault type and system, with the uniform-random reference",
         "paper/figures/fig_study3_data.csv", "analysis/study3/study3_summary.csv",
         "analysis/study3/study3_rcaeval.py")


def main():
    os.makedirs(OUT, exist_ok=True)
    svc = pd.read_csv(os.path.join(FINAL, "service_level_data.csv"))
    ranks = pd.read_csv(os.path.join(FINAL, "sn_predictor_ranks.csv"))
    loo = pd.read_csv(os.path.join(FINAL, "leave_one_out.csv"))

    fig_primary(svc)
    fig_rank_inversion(ranks)
    fig_leave_one_out(loo)
    fig_q3()
    fig_pipeline()
    fig_deployment()
    fig_service_graph("socialnetwork", "sn", "Social Network")
    fig_service_graph("hotelreservation", "hr", "Hotel Reservation")
    fig_weight_sensitivity()
    fig_attribution_replay()
    fig_gateway_outcomes(svc)
    fig_decomposition()
    fig_pilot_localisation()
    if os.path.exists(os.path.join(REPO, "analysis", "study3", "study3_summary.csv")):
        fig_study3()

    pd.DataFrame(INDEX).to_csv(os.path.join(OUT, "figures_index.csv"), index=False)
    print("wrote %d figures and figures_index.csv" % len(INDEX))


if __name__ == "__main__":
    main()
