# Study 3 — preregistered external replication on RCAEval RE2

| | |
|---|---|
| **Status** | Registered by the analyst before data access. Committed together with `analysis/study3/study3_rcaeval.py`; the RCAEval files are downloaded only after this commit. Principal-investigator approval: pending. |
| **Date** | 2026-11-20 |
| **Code** | `measurement/attribution.py` (sha256 `d6ab7156a380a11c249de1f4dd4efaf5c877737e2d7acc46110f9d59ae812109`), `analysis/study3/study3_rcaeval.py`, vendored baselines in `analysis/study3/vendor/` (hashes in their headers) |
| **Data** | RCAEval, Zenodo DOI 10.5281/zenodo.14590730, files `RE2-OB.zip` and `RE2-TT.zip`; checksums recorded in `data/external/rcaeval/CHECKSUMS.txt` at download |
| **Data access before registration** | None. The authors have read RCAEval's documentation and source code (to learn the trace schema and how its own methods split windows), and two public summaries of results on RCAEval (its README and a preprint by Buljić, 2026). No RCAEval trace file has been opened. |

## 1. Question

Does decomposing each trace into exclusive service time and inter-service edge time locate an
injected fault better than the two attributions Study 1 used, on data collected by other
researchers, on systems we did not deploy, with fault types we did not inject?

This is the principal methodological claim of the revised paper, tested out of sample. The
method was developed and calibrated on Study 1 data (pilot, `analysis/pilot_v4/`), where it
ranked the injected service first in 0.989 of 90 latency runs. The scoring rule was fixed
before any Study 1 pilot result was seen, by a unit-test case (commit `db195c2`).

## 2. Data and cases

- Systems: Online Boutique (RE2-OB) and Train Ticket (RE2-TT); Sock Shop (RE2-SS) has no traces.
- Cases: every `{service}_{fault}/{repetition}` directory with a `traces.csv`: 90 per system,
  six fault types (cpu, mem, disk, delay, loss, socket), five root-cause services per system,
  three repetitions.
- Ground truth: the service and fault named by the case directory.
- Exclusion: a case is excluded, and listed with the reason, if its traces cannot be read, lack
  any of `traceID, spanID, parentSpanID, serviceName, startTime, duration`, or have fewer than
  20 traces in either window. If more than 20% of a system's cases are excluded, that system's
  results are reported as not analysable and the confirmatory tests use the other system only.

## 3. Windows and units

- Time unit of `startTime` from its median magnitude: at least 1e17 is ns, 1e14 µs, 1e11 ms,
  otherwise seconds. `inject_time.txt` (seconds) is converted to that unit.
- A trace belongs to the normal window if its first span starts before the injection time,
  and to the anomalous window otherwise. All available data on each side is used, matching
  how RCAEval's own trace methods split their input.

## 4. Methods compared

All three use `measurement/attribution.py` unchanged, with p95 summaries:

- **M1 end-to-end**: increase in p95 root-span latency of traces that touch the service.
- **M2 inclusive**: increase in p95 of the service's own entry spans.
- **M3 decomposed**: increase in p95 exclusive self time, plus the sum of p95 edge-time
  increases on the service's incident edges divided by the square root of their number.

Span roles follow the module's rule (kind column if present, else `_server`/`_client` suffix,
else structure). Candidates are the services with at least one entry span in the normal
window. A true service absent from the candidates earns no credit.

Reference baselines, reported but never tested: uniform random (1 / number of candidates),
and the five-service prior that RCAEval's design implies (0.2), following Buljić (2026).
Published trace-based baselines, run with RCAEval's own code vendored unchanged: MicroRank
and TraceRCA. Their operation ranks are mapped to services by first appearance. A baseline
that fails on a case is recorded with the error and left out of that comparison only;
nothing is substituted.

## 5. Outcomes

Primary: expected top-1 hit per case under uniform random tie-breaking (`topk_credit`, k = 1).
Secondary: top-3 hit, mean rank, and for delay cases the median increase in edge time on the
true service's edges (descriptive).

## 6. Confirmatory hypotheses and tests

| | Hypothesis | Test |
|---|---|---|
| H3a | M3 has higher top-1 accuracy than M1 | one-sided exact sign test on per-case credit differences, cases with zero difference dropped |
| H3b | M3 has higher top-1 accuracy than M2 | the same |

The two tests form one family, corrected by Holm at α = 0.05. Effect sizes: mean paired
difference with a 95% cluster-bootstrap interval (2000 resamples, seed 20261120, clusters =
system × service × fault, so the three repetitions of a cell move together).

Power (`analysis/v4/power_analysis.md`): with 180 cases in 60 cells, the minimum difference
detectable at 80% power is about 0.15 to 0.20 on the logit-shifted scale, depending on M1's
accuracy. A difference smaller than that may be missed, and a null result is reported as such.

## 7. Secondary analyses (pre-specified, not confirmatory)

- Accuracy by system and by fault type, with cluster-bootstrap intervals.
- M3 against MicroRank and against TraceRCA: two-sided sign tests, uncorrected, labelled
  secondary.
- Sensitivity, run separately and reported beside the main result: p50 in place of p95
  (`--sensitivity q50`), and the anomalous window cut at 120 s (`--sensitivity w120`).

Expectations stated in advance: CPU faults should show in self time and delay, loss and socket
faults in edge time; memory and disk faults may leave no trace-visible signature, in which case
every method is expected to perform near chance on them.

## 8. What would count against the claim

H3a or H3b not significant after Holm, or M3 below MicroRank or TraceRCA. Either outcome is
reported in the paper with the same prominence as a positive one.

## 9. Deviations

Any change after the first run is logged in `preregistration_v4/DEVIATIONS.md` with its date,
reason and effect on the confirmatory results, and the registered result stays in the paper.
