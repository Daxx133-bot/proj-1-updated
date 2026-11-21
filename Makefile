# One-command reproduction. Every target regenerates its outputs from logged data with fixed
# seeds; none needs Docker except study2-*.
#   make tests      unit tests that need no Docker
#   make paper      Study 1 numbers, tables, figures, ledger check and the LaTeX manuscript
#   make pilot      Study 1 pilot analyses for Study 2
#   make power      a priori power analysis
#   make study3     download and verify RCAEval RE2, then the registered Study 3 analysis
#   make manifest   Study 2 run manifest and budget from design/study2.yaml
#   make all        everything above except the RCAEval download, if its data is present

PY ?= python

.PHONY: all tests paper pilot power study3 study3-data manifest

all: tests pilot power manifest study3 paper

tests:
	$(PY) -m pytest -q -m "not integration" tests/test_attribution.py tests/test_v4_runner_parts.py tests/test_study3_pipeline.py

paper:
	$(PY) paper/build_all.py

pilot:
	$(PY) analysis/pilot_v4/pilot_v4.py

power:
	$(PY) analysis/v4/power_analysis.py

study3-data:
	$(PY) analysis/study3/fetch_rcaeval.py

study3: study3-data
	$(PY) analysis/study3/study3_rcaeval.py
	$(PY) analysis/study3/study3_rcaeval.py --sensitivity q50
	$(PY) analysis/study3/study3_rcaeval.py --sensitivity w120
	$(PY) analysis/study3/check_duplicate.py
	$(PY) analysis/study3/diagnose_orphans.py

manifest:
	$(PY) tools/v4/make_manifest.py
