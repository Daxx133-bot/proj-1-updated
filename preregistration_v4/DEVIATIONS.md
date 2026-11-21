# Deviations and registration notes, revised study (Studies 2 and 3)

Each entry gives the date, what differs from the registered text, why, and the effect on the
confirmatory results. Registered results stay in the paper whatever follows.

## Study 3

**S3-N1, 2026-11-20 — case count (note, not a change of procedure).** The registration describes
RE2 as "90 per system". The operative rule in §2 is "every `{service}_{fault}/{repetition}`
directory with a `traces.csv`". On unpacking, the directory listing (names only, before any trace
file was read) shows 30 Online Boutique cells, one of which, `checkoutservice_cpu`, has four
repetitions, so RE2-OB holds 91 cases and RE2-TT 90. Following the operative rule, all 181 are
analysed. The power analysis assumed 180; the difference is negligible. Effect on the
confirmatory results: none beyond one additional case.

**S3-N2, 2026-11-20 — worker count (execution only).** The registered script ran four worker
processes. On this laptop the first attempt brought committed memory to 97% of the limit while
still on the smaller Online Boutique cases, so it was stopped before any output was written and
restarted with one worker, set by the environment variable `STUDY3_WORKERS`. Each case is
analysed independently and deterministically, so the worker count cannot change a result. No
output of the stopped attempt was read.

**S3-N3, 2026-11-21 — the extra Online Boutique case is a copy (note; registered result kept).**
Found after the registered results were committed (commit `3f25b34`), while running the post-hoc
diagnostic `analysis/study3/diagnose_orphans.py`. The fourth directory of `checkoutservice_cpu`
counted in S3-N1 is named `multi-source-data`, not a repetition number, and its `traces.csv` and
`inject_time.txt` are byte-identical to repetition 1 (sha256 `ccc0c678…` for the traces). The
registered rule counts it, so the registered analysis includes repetition 1 twice. The
registered result (181 cases) stays the primary result. `analysis/study3/check_duplicate.py`
repeats the registered analysis without the copy (180 cases, same seed, no trace re-read):
decomposed top-1 0.872 against 0.873, H3a mean difference 0.560 against 0.563, H3b 0.544
against 0.541, both still significant after Holm. Effect on the confirmatory results: none of
substance. S3-N1's description of a "fourth repetition" is superseded by this note.

**S3-N4, 2026-11-21 — the sensitivity path of the registered script crashed (execution fix).**
The p50 sensitivity run computed every case and wrote `study3_cases_q50.csv`, then stopped in
`analyse()`, which looked up the MicroRank and TraceRCA columns that only the main analysis
produces. The fix skips a baseline whose columns are absent, and a new option `--from-cases`
analyses the saved per-case file without recomputing it. Running `--from-cases` on the main
analysis reproduced `study3_tests.csv` and `study3.md` byte for byte and `study3_summary.csv` to
within 1e-16 (floating-point rounding of the uniform reference through the CSV), and the
committed main outputs were left untouched. The p50 and 120 s analyses were produced with
`--sensitivity <variant> --from-cases` from their saved per-case files. No per-case value, test or
summary rule changed. Effect on the confirmatory results: none.

## Study 2

None yet (the draft's labels were renamed on 2026-11-21 before lock; see its header). Study 2 is a draft and has not been locked.
