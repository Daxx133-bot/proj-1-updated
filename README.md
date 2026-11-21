# Identifying Failure-Prone Microservices Using Graph Centrality Metrics

This repository contains a fault-injection study testing whether dependency-graph
centrality predicts how far a microservice failure spreads. We reconstructed service
dependency graphs from distributed traces for two DeathStarBench applications (Social
Network and Hotel Reservation), then ran a preregistered campaign of 180 fault-injection
runs — every non-gateway service, two fault types (process kill and 500 ms network delay),
five repetitions each, fully balanced — and measured which other services degraded. The
analysis plan, including the hypotheses, the primary predictor and outcome, the test
statistic and the multiple-comparisons correction, was written and locked before any
campaign data was collected.

## Revision of 2026-11-20: three studies

After a further review, the work is refocused on one methodological question: does decomposing
trace time into a service's exclusive self time and the edge time of each call locate an injected
fault, and recover its size, better than the attributions used before?

| Study | Role | Where | State |
|---|---|---|---|
| 1 | the 180-run campaign below, reported as the pilot the method was developed on and as a failure study of its fourteen failures | `analysis/pilot_v4/`, `analysis/pilot_v4/failure_catalogue.csv` | done |
| 2 | new confirmatory campaign: 4 applications, 39 services, Docker Compose and Kubernetes, 8 fault types, 6 resilience conditions, 1,246 runs | `preregistration_v4/study2_campaign.md`, `design/study2.yaml`, `design/study2_budget.csv` | registered as a draft; to be locked before the first run |
| 3 | external replication on RCAEval RE2 (Online Boutique, Train Ticket), registered ahead of any download (commit `0dd33c4` of the authors' working repository, of which this is a mirror) | `preregistration_v4/study3_rcaeval.md`, `analysis/study3/` | run; both confirmatory tests held (`analysis/study3/study3.md`) |

The attribution is implemented once, in `measurement/attribution.py`. `python repro.py all`
regenerates every output that needs no Docker; `python repro.py study3-data` fetches and verifies
the RCAEval files (about 4 GB, 30 GB unpacked; checksums in `data/external/rcaeval/CHECKSUMS.txt`).
Deviations and registration notes are in `preregistration_v4/DEVIATIONS.md`. The response to the
review, point by point, is `_audit/REVIEW_RESPONSE_2026-11-20.md`.

The sections below describe Study 1 as originally reported.

## Outcome

**The preregistered confirmatory test was null after correction.** The primary test
(Social Network, `ancestor_count` versus measured `ancestor_affected_count`, kill faults)
gives rho = 0.785 with an uncorrected permutation p of 0.0080, which becomes a
Benjamini-Hochberg adjusted p of 0.3451 across the 44-test confirmatory family. **None of
the 44 confirmatory tests, and none of the 44 replication-family tests, is significant at
q = 0.05.** The hybrid criticality metric that this work set out to evaluate has a negative
correlation with measured blast radius in all four architecture-by-fault cells and is
distinguishable from zero in none of them.

The study also records a structural observation that required no inference: no descendant
of a faulted service degraded in 179 of the 180 runs, and the service-level median
descendant count is zero for every service in every condition. Because that outcome has no
variance, it cannot be expressed as a correlation, and 88 of the 154 attempted exploratory
tests are undefined rather than null. That count has a smaller real denominator: 120 of the
runs fault a service with no descendants, so 59 of the 60 runs able to show the effect show none.

**The IEEE manuscript is reported as a methodological pilot (Deviation 14, 2026-11-04).** After
review, and with all results known, it leads with two findings: on the same stored spans,
attributing a trace's end-to-end latency and errors to all services it touches flags all 95 callee
pairs under network delay where own-span attribution flags none; and with own-span attribution 349 of
370 caller pairs degrade against 2 of 190 callee pairs. Against the gateway error rate and end-to-end
p95, `ancestor_count` shows no association. Those outcomes were registered as exploratory and remain
so. Claims are limited to deployments with no failure containment. No run was added and no locked
output changed. The earlier advice to rank services by callers is withdrawn. The PeerJ drafts in
`paper/draft/` predate this change and are not reframed.

`paper/CLAIMS_LEDGER.md` is the authority on what these data do and do not support. It
marks every claim the manuscript might make as SUPPORTED, UNSUPPORTED or POST-HOC, and
names the `paper/numbers.csv` row backing each supported one. Claims marked UNSUPPORTED
there should not be made from this repository's results.

## What this copy is

This is a reduced copy, assembled for review. It contains the files needed to reproduce the
paper's numbers, tables and figures, and nothing else. `share_manifest.txt` lists every
included file together with the script that consumes it; a file with no consumer was not
copied.

Three categories of material were deliberately left out, and the "Audit history" section
below says what they are. The complete original repository, including all of it and the
full git history of the work, is archived locally and available on request.

**Commit hashes cited anywhere in this copy — including `5976178` for the campaign and the
`commit` column of `paper/numbers.csv` — refer to that archived original repository.** This
copy has its own, new history beginning at a single initial commit, so those hashes will not
resolve here.

## Directory map

| Path | Contents |
|---|---|
| `data/campaign/` | The 180 campaign run records, one JSON per run, plus the run manifest. |
| `data/spans/` | Raw Jaeger spans persisted per run, gzipped, for both the baseline and the fault window. 366 files, ~53 MB. These make every metric definition replayable without re-running the experiment. |
| `data/graphs/` | The two frozen service dependency graphs reconstructed from traces. Every structural predictor is computed from these. |
| `data/pilot/` | Pilot runs that precede the campaign. Two of them (the 2026-09-26 Hotel Reservation latency runs) back Figure 4; the rest support the absolute-floor threshold evidence. |
| `data/analysis/` | The predictor table derived from the graphs, used to size the test family. |
| `analysis/final/` | The preregistered analysis and its outputs, plus the supplementary leave-one-out, exact-p and blind-recomputation checks. |
| `paper/` | Everything the manuscript cites. `numbers.csv` holds one row per citable number with its source file and producing script; `tables/` and `figures/` hold the table- and figure-ready outputs; `draft/` holds the PeerJ section drafts; `latex/` holds the IEEE Access manuscript in LaTeX, built by `paper/build_latex.py`; `CLAIMS_LEDGER.md` holds the claim-by-claim verdict. |
| `_audit/` | The audit report, the confirmatory analysis report, and the frozen v3 preregistration. |
| `_quarantine/` | `QUARANTINE_LOG.md`, which records what was withdrawn and why, and `QUARANTINE_INDEX.txt`, a one-line-per-file listing of the withdrawn material. The withdrawn files themselves are not in this copy. |
| `tools/`, `measurement/`, `centrality/`, `faultinjection/`, `infra/`, `sdg/` | The campaign runner, the metric collection and blast-radius code, the centrality implementation, the fault specifications, the stack and load-generation scripts, and the expected-service manifest. |
| `tests/` | The test suite. |

## Reproducing the results

Two of the three stages need only the data in this copy. Only data collection needs Docker.

### Offline — no Docker required

These read exclusively from inside this folder and write only inside it.

```bash
python -m pip install -r requirements.txt

# Unit tests. 100 selected; 37 marked `integration` are deselected.
python -m pytest -q -m "not integration"

# Rebuild every number, table and figure the paper cites, from analysis/final/
python paper/build_all.py

# Re-run the full preregistered analysis from the 180 campaign run records.
# Rewrites analysis/final/*.csv, analysis/final/figures/ and _audit/CONFIRMATORY_ANALYSIS.md.
python analysis/final/run_confirmatory_analysis.py

# Supplementary checks, independent of each other
python analysis/final/leave_one_out.py        # post-hoc leave-one-out sensitivity
python analysis/final/exact_p_supplement.py   # exact-enumeration p-values
python analysis/final/blind_recompute.py      # independent recomputation from raw spans
python paper/check_draft_ids.py               # verifies the drafting markers in paper/draft/
```

`paper/build_all.py` regenerates `paper/numbers.csv`, `numbers.tex`, `numbers.json`,
`tables/`, `figures/` and `INDEX.csv`, then checks that every claim in
`paper/CLAIMS_LEDGER.md` resolves to a real row. It fails if any does not.

Timings: `run_confirmatory_analysis.py` takes about a minute; `leave_one_out.py` and
`blind_recompute.py` take several minutes each, the first because it enumerates permutations
exactly and the second because it reads all 366 span files; the rest are faster.

### Data collection — requires Docker

Re-running the campaign needs Docker, roughly 8 GB of memory available to the Docker VM, and
a separate DeathStarBench checkout (see below). **This stage is not verified here**, because
it needs the live stacks:

```bash
python tools/run_campaign.py --status        # inspect the run manifest
python tools/run_campaign.py --max-runs 1    # execute a single pending run
```

## Tests

The suite contains 137 tests. 37 are marked `integration` and are deselected by the command
above, leaving **100 that run against this copy alone** and cover the statistics, the metric
definitions, the blast-radius rule and the container-resolution logic.

**The 37 integration tests require Docker and a separate DeathStarBench clone at commit
`6ecb097`, placed as a sibling of this folder.** 23 of them drive the live benchmark stacks.
The other 14, in `tests/test_campaign_runner.py`, are written against fakes and need no
running containers, but they drive the campaign runner far enough to reach its
stack-lifecycle helpers, which shell out to `docker compose` with the working directory set
to `<parent>/DeathStarBench/<app>`. Without that directory they fail with
`NotADirectoryError`, which is why they carry the marker. The expected layout is:

```
<parent>/
├── microservice-failure-analysis/    this folder
└── DeathStarBench/                   separate clone, commit 6ecb097
```

With that checkout present, run the whole suite by dropping the filter: `python -m pytest -q`.

## Environment

- **Python 3.11 or newer.** Developed and verified on 3.13.2.
- **Packages:** `pip install -r requirements.txt`, which pins the direct dependencies
  including **numpy** and **statsmodels**. Verified with numpy 2.1.2, pandas 2.2.3,
  scipy 1.14.1, statsmodels 0.14.6, matplotlib 3.9.2, networkx 3.6.1, pytest 9.0.3.
  `statsmodels` provides the Cox and log-rank models; `lifelines` is not required.
- **Docker** is required only for data collection and for the 37 tests marked `integration`.
  The offline analysis does not use it.
- **DeathStarBench is not included** and must be cloned separately, as a sibling folder, at
  commit `6ecb097` (`6ecb09706140f8730b5385c08f1386c654c3c526`). The two compose override
  files in `infra/` pin the Jaeger version and the port assignments; Hotel Reservation is
  reached on host port 16687 rather than the default 16686.

## Audit history

An earlier version of this analysis was withdrawn. A self-audit of the pipeline found that
part of what the earlier manuscript presented as experimental findings had not been
measured: impact values and recovery times were produced by code drawing from hard-coded
numeric ranges, and the metric weights carrying the headline correlation had been selected by
a grid search maximising that same correlation against the same outcome the manuscript then
reported, with no held-out data.

That earlier work is a real part of this project's history and is not disowned here. Its
results were withdrawn in full, and the files were **not deleted**: they were moved to a
quarantine directory in the original repository, where each of 14 numbered items is
documented with what was removed and why. The audit findings themselves are in
`_audit/AUDIT_REPORT.md`, which is included.

**Three categories of material are not included in this copy:**

1. **Withdrawn material.** The quarantined scripts and data. `_quarantine/QUARANTINE_LOG.md`
   and `_quarantine/QUARANTINE_INDEX.txt` are included so that what was withdrawn remains
   inspectable, but the 74 withdrawn files themselves are not copied.
2. **Superseded measurement batches.** Earlier real measurement runs, including the 18–20
   September controlled batches and the `EVIDENCE_FREEZE/` forensic snapshot of them. These
   are genuine measurements, not fabrications. They were collected under the older
   per-service metric definition, which attributed each trace's end-to-end latency to every
   service on that trace, so they are not comparable to the corrected outcome definitions the
   paper uses. They are superseded, not invalid as records.
3. **Supporting audit artifacts.** Gate outputs, validation dumps and run logs. The
   human-readable reports are included; the machine outputs behind them are not.

**Nothing from the withdrawn material is used in the current results, with one exception:
the hybrid metric's weights.** The measurement pipeline, the metric implementation and the
analysis were rebuilt, and the campaign in `data/campaign/` was collected fresh under the
locked preregistration. The weights 0.4, 0.4 and 0.2 (`centrality/metric_constants.py`) were
inherited from the original proposal. In the earlier, withdrawn analysis they had been chosen
by an empirical search, so they are not a priori. We did not re-tune them on the campaign
data. The preregistered protocol, which tuned weights on Social Network and froze them for
Hotel Reservation, was not carried out (Deviation 10). Because the original search favoured
the metric, this is unlikely to explain a failure to find an association. Deviations from
the locked plan are logged in `PREREGISTRATION.md` §12 and tabulated in
`paper/tables/tbl_deviations.csv`; there are fourteen, and the 17 runs invalidated across them
were quarantined and re-collected rather than
analysed or dropped.

The campaign was collected at commit `5976178` of the archived original repository.

## Reading order

For an assessor: `paper/CLAIMS_LEDGER.md` first, then the preregistration for what was
committed to in advance. Two files in `_audit/preregistration_versions/` hold it:
`PREREGISTRATION_v3_FROZEN_95d37e5.md` is the text as locked, and
`PREREGISTRATION_v3_LOCKED.md` is the lock plus its amendment log
(`PREREGISTRATION_v3_AT_LOCK_eaadaf1.md` is the pre-lock draft at the commit the lock header
names; that directory's README explains all three). Then `_audit/CONFIRMATORY_ANALYSIS.md`
for the full analysis narrative, then `paper/draft/` for the manuscript sections.
`paper/numbers.csv` connects any number in those documents back to the file and script that
produced it, and `share_manifest.txt` connects every file present at this copy's first
commit to the script that needs it.

## Licence

Code is released under the MIT licence (`LICENSE`), copyright 2026 Dakshrajsinh Tank.
The contents of `data/` and `paper/figures/` are released under the Creative Commons
Attribution 4.0 International licence (CC BY 4.0; `LICENSE-DATA`). To cite this work,
see `CITATION.cff`.
