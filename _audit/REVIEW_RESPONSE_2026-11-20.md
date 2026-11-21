# Response to the guide's review of 2026-11-20

Every number below is copied from the file named beside it, which a script produced from logged
data. **Status:** DONE (done and evidenced now), REGISTERED (designed and written into the Study 2
registration; needs lab runs), PARTIAL (done in part; what remains and why is stated).

## The revised plan in one paragraph

The paper is refocused on one methodological contribution: decomposing trace time into a service's
exclusive self time and the edge time of each call, and validating that attribution against
injected ground truth. Study 1 (our 180-run campaign) is reported as the pilot the method was
developed on and as a failure study of its fourteen failures. Study 2 is a new confirmatory campaign
(4 applications, 39 services, 2 environments, 8 faults, 6 resilience conditions, 1,246 runs), whose
registration is drafted for the guide's approval and must be locked before its first run. Study 3
is an external replication on the RCAEval benchmark, registered at commit `0dd33c4` before its data
were downloaded and already run.

## Study 3 result (added 2026-11-21)

From `analysis/study3/study3_tests.csv` and `study3_summary.csv` (registered analysis, run once,
committed unedited at `3f25b34`):

- 181 cases (91 Online Boutique, 90 Train Ticket), none excluded.
- Top-1 credit: decomposed 0.873 (95% cluster-bootstrap 0.789 to 0.939), end-to-end 0.310,
  inclusive 0.331; uniform random 0.091.
- H3a (decomposed > end-to-end): 108 cases for, 6 against, mean difference 0.563 (0.436 to 0.685),
  Holm p ≈ 1.4e-25. H3b (decomposed > inclusive): 98 for, 0 against, 0.541 (0.429 to 0.656),
  Holm p ≈ 6.3e-30. **Both confirmatory hypotheses hold.**
- Published baselines (secondary, on the 164 cases where both ran; both raised a KeyError on the
  same 17 Train Ticket cases): MicroRank 0.067, TraceRCA 0.366. Sign counts against them:
  132 to 0 (MicroRank), 84 to 1 (TraceRCA).
- The registered expectation that memory and disk faults would be near chance was wrong
  (decomposed 0.80 to 1.00 on them).
- Misses (post hoc, exploratory, `analysis/study3/diag_orphans.md`): 15 of the 18 Online Boutique
  currencyservice cases ranked it second, because RCAEval records checkoutservice's calls to
  currencyservice with parent spans that are absent from the trace; 21 of the 23 misses involve such
  parentless calls.
- Data note S3-N3: one Online Boutique "repetition" (`multi-source-data`) is a byte-identical copy
  of repetition 1. Without it (`study3_dedup.md`): decomposed 0.872, H3a 0.560, H3b 0.544, both
  still significant.
- Registered sensitivity analyses: both keep H3a and H3b significant. 120 s window
  (`study3_tests_w120.csv`): decomposed 0.839, one case excluded for too few traces. p50 in place
  of p95 (`study3_tests_q50.csv`): decomposed 0.702 against 0.309 and 0.196, so accuracy depends
  on the summary statistic (weakest: Train Ticket loss 0.20). The script's sensitivity path crashed
  after its per-case step and was fixed without changing any value (note S3-N4).

## Point by point

| # | Comment | What was done | Status | Where |
|---|---|---|---|---|
| 1 | New preregistered confirmatory study with gateway-level outcomes | Study 2 registered (draft) with client-observed gateway outcomes; Study 3 registered before data access and executed | REGISTERED (Study 2), DONE (Study 3) | `preregistration_v4/` |
| 2 | Beyond 18 services, 2 applications, one host | Study 2: 39 services in 4 applications (`design/study2.yaml`); Study 3 adds Online Boutique and Train Ticket deployed by others. Physical hosts: still one laptop; a 3-VM cloud replication is specified and runs only if resources are granted | PARTIAL | `design/study2.yaml` |
| 3 | Architectures, environments, workloads, intensities, mixes | Thrift/C++ and gRPC/Go/polyglot apps; Docker Compose and Kubernetes (kind); 3 load levels; 2 request mixes per app | REGISTERED | `design/study2.yaml` |
| 4 | Retries, timeouts, circuit breakers, bulkheads, autoscaling, service meshes | Istio mesh alone, + retries, + timeouts, + outlier detection with connection-pool bulkheads; HPA autoscaling; a no-containment baseline. Mesh L7 policies apply to the gRPC apps only (Thrift is opaque TCP to Istio) | REGISTERED | Study 2 §2, §4 |
| 5 | Outcome independent of graph; remove degraded-caller count | Client-side (Locust) error rate and p95, independent of graph and traces; degraded-caller count removed from every confirmatory test | DONE in design | Study 2 §5 |
| 6 | Exclusive service time; validate attribution against ground truth | `measurement/attribution.py` (unit-tested). Pilot: injected service ranked first in 0.989 of 90 delay runs (end-to-end 0.326, inclusive 0.256); 500 ms delay recovered as 492/501 ms on its calls | DONE (pilot), confirmatory in Studies 2 and 3 | `analysis/pilot_v4/p1_localisation_summary.csv` |
| 7 | Standardise server-span instrumentation; exclude client/internal spans | One role rule for all instrumentations; service time from entry spans only; one OpenTelemetry collector for all apps, 100% sampling, no query limits | DONE (code), REGISTERED (testbed) | `measurement/attribution.py`, `infra/v4/otel-collector.yaml` |
| 8 | Validate thresholds empirically; sensitivity analyses | Pilot A/A false-positive rate of the old rule 0–0.25%; threshold grid shows the callee share rises to 13.7% under a lenient rule. Study 2 sets thresholds from 118 no-fault runs | DONE (pilot), REGISTERED | `analysis/pilot_v4/p2_*.csv`, `p4_*.csv` |
| 9 | Separate warm-up; show baseline stationarity | Pilot: 70 of 180 old baselines trend. Study 2: 90 s warm-up discarded, then a stationarity gate on the client log (code and tests done) | DONE (code), REGISTERED | `measurement/stationarity.py` |
| 10 | Pin Pumba image; verify netem install and removal directly | `tc qdisc` read in the target's namespace before, during and after each network fault (code and tests done); images pinned by digest at lock | DONE (code), REGISTERED | `measurement/netem_verify.py` |
| 11 | Packet loss, bandwidth, CPU, memory, partial failures | Study 2: kill, pause, delay, loss, bandwidth, CPU, memory, partial (one of two replicas). Study 3 covers cpu, mem, disk, delay, loss, socket | REGISTERED, DONE (Study 3) | `design/study2.yaml` |
| 12 | Hierarchical / mixed-effects modelling of dependence | Cluster bootstrap over services, GEE clustered by service, Bayesian mixed logistic model as sensitivity; pilot already uses GEE and cluster bootstrap | DONE (pilot), REGISTERED | `analysis/pilot_v4/p6_gee.csv` |
| 13 | CIs for propagation proportions; paired comparison of attribution methods | Pilot: callers 94.3% degraded (cluster-bootstrap interval in `p6_proportions.csv`), callees 1.1% (0 to 1.7%); paired sign tests and paired bootstrap for methods | DONE | `analysis/pilot_v4/` |
| 14 | A priori power on independent outcomes; more services | Simulation power analysis: 39 services detect ρ = 0.5 with power 0.90 (18 services: 0.55); minimum detectable difference for the attribution test 0.10–0.15 | DONE | `analysis/v4/power_analysis.md` |
| 15 | Hybrid metric vs strong baselines, traffic-weighted and learning-based rankers | Study 2 H4: traffic share as challenger; graph centralities, caller/callee counts, gradient-boosted ranker, random. Study 3 compares the attribution with MicroRank and TraceRCA | REGISTERED, DONE (Study 3) | Study 2 §6 |
| 16 | Application holdout / train-on-one, test-on-another | Study 2: leave-one-application-out for ranking. The attribution method was built on Study 1 and tested unchanged on Study 3's systems | REGISTERED, DONE (Study 3) | |
| 17 | Sensitivity to dynamic graphs, windows, incomplete traces, sampling, workloads | Pilot: graph edges stable under subsampling, but the frozen Social Network graph had 2 edges absent from all campaign traffic. Study 2: graphs rebuilt per cell from no-fault traffic; E3 sensitivity analyses | DONE (pilot), REGISTERED | `analysis/pilot_v4/graph_edges.csv` |
| 18 | Gateway baseline/fault scope inconsistency | Quantified as at most 1.36 ms; Study 2 uses one definition in both windows and client-side outcomes as primary | DONE | Study 2 §5 |
| 19 | Independent replication; comparison with existing benchmarks | Study 3 on RCAEval with MicroRank and TraceRCA. A re-run of Study 2 by a second person via `repro.py` is recommended | DONE (Study 3), PARTIAL | `analysis/study3/` |
| 20 | Novelty positioning | Related work rewritten: Sage, MicroRank, TraceRCA, CIRCA, Groot, Eadro, Nezha, Canopy, Sifter, metastable failures, RCAEval and two 2026 RCAEval analyses | DONE | `paper/latex/sections/related_work.tex` |
| 21 | Fewer exploratory tests; separate confirmatory/exploratory/illustrative | Study 2: three confirmatory families, a closed list of five exploratory analyses, nothing else reported as a finding | REGISTERED | Study 2 §9 |
| 22 | One principal methodological contribution | Ground-truth validation of trace attribution | DONE | manuscript |
| 23 | Permanent archive; replace the Zenodo DOI | Needs the authors' Zenodo account (GitHub–Zenodo release). Cannot be done by the analyst | PENDING (authors) | |
| 24 | Images, manifests, seeds, traces, scripts, one-command workflow | `repro.py` and `Makefile`; seeds in the design file; run manifest generated; images pinned by digest at lock; all traces archived | PARTIAL until Study 2 runs | `repro.py` |
| 25 | No ranking recommendation unless confirmed | Removed; Study 2 states the conditions under which one would be made | DONE | Study 2 §6 |
| 26 | Add your failures study | Fourteen failures of Study 1, each with how it was found, its cost and the Study 2 fix | DONE | `analysis/pilot_v4/failure_catalogue.csv`, manuscript §IV |

## What this needs from the authors and the guide

1. **Approve or amend the Study 2 registration** (`preregistration_v4/study2_campaign.md`). It must be
   locked, with a pushed tag, before the first run.
2. **Machine time.** 1,246 runs ≈ 111 hours of continuous running on the laptop, plus about a week of
   engineering (Kubernetes, Istio, Chaos Mesh, Online Boutique tracing, Media Microservices, the
   runner). A cloud allocation would add the multi-host replication.
3. **Zenodo:** connect the GitHub repository to Zenodo and publish a release to obtain the DOI.
4. **Approve the Study 3 registration after the fact**, or note that it was registered by the analyst.

## Findings the guide should know about

- The one empirical departure behind Study 1's primary correlation came from two graph edges that
  never occurred in the campaign's traffic (`analysis/pilot_v4/graph_edges.csv`).
- Study 1's baselines trend in 70 of 180 runs, and Hotel Reservation's stored windows are thinned at
  their start; ramp-up and a 500-trace query limit cannot be separated in those data.
