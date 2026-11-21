# Study 2 — preregistered confirmatory fault-injection campaign (DRAFT, NOT LOCKED)

| | |
|---|---|
| **Status** | **Draft for the principal investigator's review.** It is locked by a signed commit and a pushed tag `study2-lock` before the first campaign run. Nothing below may change after the lock except through a logged deviation. |
| **Design file** | `design/study2.yaml`; run manifest and budget from `tools/v4/make_manifest.py` (`design/study2_manifest.csv`, `design/study2_budget.csv`) |
| **Code frozen at lock** | `measurement/attribution.py`, the Study 2 runner and analysis scripts, all pinned by commit hash in the lock commit |
| **Pilot** | Study 1 (`data/campaign/`), analysed as a pilot in `analysis/pilot_v4/`; Study 1 data never enter a Study 2 test |
| **Power** | `analysis/v4/power_analysis.md` |
| **Labels** | Changed on 2026-11-21, before lock and before any Study 2 data: the ranking hypothesis is H4 (it was H3) and the families are named, not numbered, so that no label collides with Study 3's registered H3a and H3b or with the failure labels F1 to F14 of the Study 1 failure catalogue. No hypothesis, test or threshold changed. |

## 0. Why a new study

Study 1 was preregistered, but its primary outcome counted a subset of its own predictor, its
graph contained two edges its workload never exercised, its baselines were not shown to be
stationary, its thresholds were chosen without a null distribution, and it had 18 services in
two applications on one host (`analysis/pilot_v4/pilot_v4.md`, and the failure study in the
manuscript). Its re-reporting as a pilot was decided after the results were known. Study 2
replaces that post hoc reframing with a design fixed before any of its data exist.

## 1. Principal question and hypotheses

The principal contribution is methodological: whether decomposing traces into exclusive
service time and edge time locates and sizes injected faults correctly, across applications,
environments, resilience mechanisms, workloads and fault types. Two further questions use the
same runs: which way degradation travels, and whether any pre-fault predictor anticipates
user-visible impact.

| Family | Hypothesis | Unit | Test | Correction |
|---|---|---|---|---|
| Attribution | **H1a** decomposed (M3) beats end-to-end (M1) in top-1 localisation | run | one-sided exact sign test on per-run credit differences | Holm across H1a, H1b, H1c at α = 0.05 |
| | **H1b** M3 beats inclusive own-span (M2) | run | same | |
| | **H1c** for delay faults, the estimated added edge time on the target's edges is equivalent to the injected delay within ±20% | run | TOST on the mean log ratio, 90% cluster-bootstrap interval inside [log 0.8, log 1.25] | |
| Direction | **H2** among pairs able to show it, a callee of the faulted service degrades less often than a caller | run-service pair | GEE logistic, exchangeable, clustered by faulted service; one-sided Wald test of the relation contrast | single test, α = 0.05 |
| Ranking | **H4** under leave-one-application-out, a traffic-weighted predictor ranks services by client-observed impact better than the hybrid metric HC | held-out (application, fault) cell | one-sided exact sign test over cells on the difference in held-out Spearman ρ | single test, α = 0.05 |

H1a and H1b use the runs whose faulted service stays alive (delay, loss, bandwidth, cpu,
memory, partial); a killed or paused service emits no spans, so those faults enter the attribution family only
through the exploratory extension E4. H1c uses delay runs. H2 uses all fault runs, with
degradation judged on decomposed self time and edge time against thresholds calibrated on
the null runs (§5). H4 uses all fault runs.

## 2. Applications, environments and scope

Four applications with 39 non-gateway services in total (`design/study2.yaml`): DeathStarBench
Social Network and Media Microservices (C++ and Thrift), DeathStarBench Hotel Reservation (Go
and gRPC) and Google Online Boutique v0.10.7 (polyglot gRPC). Two deployment environments:
Docker Compose, and Kubernetes (kind, one control-plane and two worker nodes). Online Boutique
has no upstream Compose deployment and runs on Kubernetes only.

**Single physical host.** All of it runs on one laptop (Table of testbed values recorded at
lock). The Kubernetes nodes are containers on that host, so the study does not test networks
between physical machines. A cloud replication of block A on three virtual machines is
specified in §11 and runs only if the resources are granted; its absence is a stated limit.

## 3. Instrumentation (identical for every application)

- All services export spans to one OpenTelemetry Collector (contrib, image pinned by digest)
  with 100% sampling. The collector writes every span to newline-delimited JSON with no query
  limit, and also forwards to Jaeger for viewing. Study 1 read windows through Jaeger's query
  API with a 500-trace limit; that path is not used.
- Online Boutique's tracing is switched on with its OpenTelemetry settings; the DeathStarBench
  applications keep their Jaeger clients, received by the collector's Jaeger receiver.
- Span roles follow one rule (`measurement/attribution.roles`). Service time is measured on
  entry spans only; client and internal spans never enter a service's latency.
- Collector drop counters are read after every run; a run losing more than 1% of spans is invalid.
- Parentless spans (added 2026-11-21, before lock, after Study 3 showed that a lost parent link
  moves a callee's wait into its caller's self time): for every run and window, the number of
  spans whose parent is absent and the number of parentless calls (a parentless span with a
  child in another service) are counted per caller-callee pair with the definitions of
  `analysis/study3/diagnose_orphans.py`, and reported with the results. They are a data-quality
  record. They do not exclude runs and do not enter any confirmatory test.

## 4. Run protocol

Per run (`timing_s` in the design file): load starts; **90 s warm-up, discarded**; then a
**stationarity gate** on the client-side request log of the last 60 s of warm-up: the two
30-s halves must have p95 latency within a factor 1.25 of each other, request rates within a
factor 1.25, and no trend in latency (Kendall's τ against time, p > 0.01). On failure the
warm-up is extended by 60 s, at most three times; a run that never passes is invalid. Then a
**60 s baseline**, the **45 s fault**, **90 s of recovery observation** and a 15 s cooldown.

- **Client-side outcomes.** Locust (pinned, seeded from the design seed and the run id)
  records every request with its start time, latency and success. These records, not traces,
  give the user-visible outcomes.
- **Injectors.** Docker Compose runs use Pumba; Kubernetes runs use Chaos Mesh (pinned version)
  with the same parameters, because Pumba cannot reach the containerd-managed pods of kind. The
  environment contrast therefore includes the change of injector.
- **Fault tools pinned and verified.** Pumba and its network-tools image are pinned by digest
  and their version is printed into the run record. For network faults the runner reads
  `tc qdisc show` in the target's network namespace before injection (no netem may exist),
  5 s after injection (the expected netem rule must exist with the expected parameters) and
  after removal (no netem may remain). Any mismatch invalidates the run and stops the
  campaign until resolved. Chaos for `partial` uses kubectl and is verified by pod count.
- **Fault intensities** are fixed in the design file before lock. A calibration session before
  lock, on one service per application, checks that each fault is visible at the gateway;
  its runs are stored separately and never analysed.
- **Graphs.** A workload-matched dependency graph is reconstructed from the baseline windows
  of the null runs of each (application, environment, mix), frozen before any fault run of
  that cell is analysed. Study 1 used a graph captured from different traffic.
- **Invalid runs** (failed verification, unstable baseline, telemetry loss, unhealthy stack)
  are repeated in their own cell up to twice; a cell still missing is reported as missing.
- **Run order** is randomised within each (environment, application, condition) group with
  the design seed (`design/study2_manifest.csv`).

## 5. Outcomes and definitions

| Outcome | Definition, identical in baseline and fault windows |
|---|---|
| Localisation credit | expected top-1 (and top-3) hit of the faulted service among the application's services, uniform random tie-breaking (`topk_credit`) |
| Delay magnitude | median increase in edge time on the target's incident edges, divided by the injected delay |
| Degradation of a service | its p95 self time, or p95 edge time on an incident edge, exceeds the 99th percentile of the same change between consecutive null-run baselines of that service; or its own error rate rises by more than the null 99th percentile |
| Client-observed impact | change in client error rate (kill, pause, partial) or in client p95 latency (all other faults) between the 60-s baseline and the 45-s fault window, from the Locust request log |
| Gateway-trace impact (secondary) | the same changes computed from the gateway's root spans, with the same root-span definition in both windows |

Thresholds are calibrated on null runs, never tuned on fault runs. Sensitivity: the 95th and
99.9th percentiles, and the Study 1 rule.

## 6. Predictors for H4 (fixed before lock)

Computed from the workload-matched graph and the null-run baselines, before any fault run of
the application is analysed: hybrid metric HC (weights 0.4/0.4/0.2 as in Study 1, not
re-tuned), degree, in-degree, out-degree, betweenness, PageRank, ancestor count, descendant
count, **traffic share** (the share of baseline requests whose traces include the service;
the H4 challenger), traffic-weighted ancestor count, a learning-based ranker
(gradient-boosted trees on all of the above, trained on the other applications only), and a
random ranking. Leave-one-application-out: for each held-out application and fault, every
predictor's Spearman ρ with client-observed impact across that application's services.

**Ranking recommendation rule.** The paper recommends a ranking only if one predictor beats
HC and the best single graph baseline in held-out ρ in every application, for at least two
thirds of the fault types, and its pooled held-out interval excludes zero. Otherwise it states
that no ranking is supported.

## 7. Statistical analysis

- Paired comparisons of attribution methods: per-run credit differences; exact sign tests
  (confirmatory); effect sizes with 95% cluster-bootstrap intervals, resampling (application,
  service) clusters, 2000 resamples, seed from the design file.
- Dependence: runs are nested in services, services in applications, and pairs in runs. The
  attribution and direction hypotheses are additionally fitted as generalised estimating equations (logit, exchangeable,
  clustered by service) and, as a sensitivity analysis, as a Bayesian mixed logistic model
  with random intercepts for application and service (statsmodels BinomialBayesMixedGLM).
- Propagation proportions are reported with cluster-bootstrap intervals, by fault, environment
  and resilience condition.
- Missing data: no imputation; missing cells reported.

## 8. Power (from `analysis/v4/power_analysis.md`)

- Attribution (H1): about 830 target-alive runs. With 410 runs the minimum detectable difference in top-1
  accuracy at 80% power was 0.10 to 0.15; the pilot difference was 0.66.
- Ranking (H4): 28 held-out cells (4 applications × 7 fault types); power 0.86 if three quarters of
  cells favour the challenger, and 0.67 at 0.70.
- Service-level correlations with 39 services: 80% power for ρ of about 0.45 (Study 1's 18
  services had 0.55 power at ρ = 0.5).

## 9. Exploratory analyses (closed list; all labelled exploratory)

E1 moderators of H1 and H2: environment, resilience condition, load, mix, fault type.
E2 threshold sensitivity (§5). E3 graph sensitivity: per-run graphs, construction windows of
30, 60 and 120 s, trace subsampling at 10, 25 and 50%, incomplete traces dropped or kept, and
the write-heavy mix. E4 kill and pause localisation with a silence-and-error extension of M3.
E5 every predictor's held-out ρ, including the learning-based ranker. Nothing outside this
list is reported as a finding; anything else is described as a post hoc observation.

## 10. Data, code and artifact

Images by digest, Compose files and Kubernetes manifests, the Istio and Chaos configuration,
seeds, the run manifest, every span file and client request log, and all analysis scripts are
archived on Zenodo with a DOI before submission. `make study2` runs a block end to end;
`make analysis` regenerates every number from the archived data.

## 11. Optional cloud replication

If resources are granted before lock: block A on three cloud virtual machines (Kubernetes,
one node each), with the same manifest. If not granted, the single-host limit stands.

## 12. Deviations

Logged in `preregistration_v4/DEVIATIONS.md` with date, reason and effect, as in Study 1.
