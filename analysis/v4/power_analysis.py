"""
power_analysis.py -- a priori power for the confirmatory tests of Studies 2 and 3.

Simulation-based (Arnold et al. 2011 style). Every number is computed here from stated
assumptions; the assumptions that come from data cite the pilot file they come from.

Paired localisation contrast (Study 3 H3a/H3b, Study 2 H1a/H1b)
    Each case is scored by two methods. A case's top-1 hit for a method is Bernoulli with a
    logit equal to the method's base logit plus a case-cell random effect shared by both
    methods (cells = application x faulted service x fault type; sigma = 1.0 on the logit
    scale, a deliberately strong within-cell correlation). The test is the one-sided exact
    sign test on discordant cases at alpha = 0.025, the first step of Holm with two tests.
    Reported: power over a grid of baseline accuracy and difference, and the minimum
    detectable difference (MDD) at 80% power.

Leave-one-application-out ranking contrast (Study 2 H2)
    For K held-out (application, fault) cells, a one-sided exact sign test that the
    challenger's held-out Spearman exceeds the hybrid metric's; power as a function of the
    probability pi that a cell favours the challenger.

Service-level Spearman (Study 2 secondary)
    Power of a two-sided permutation-free t-approximation test of Spearman's rho for n
    services, by simulation from a bivariate normal with Pearson r giving the target rho.

Seed 20261120; 4000 simulations per grid point.
Outputs: analysis/v4/power_analysis.csv, analysis/v4/power_analysis.md
Run: python analysis/v4/power_analysis.py
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
from scipy import stats

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
SEED, NSIM, ALPHA_ONE_SIDED, SIGMA = 20261120, 4000, 0.025, 1.0

STUDY3_CELLS, STUDY3_REPS = 60, 3          # 2 systems x 5 services x 6 faults, 3 repetitions
STUDY2_ALIVE_CELLS, STUDY2_REPS = 41 * 5, 2  # about 41 services x 5 faults with the target alive


def logit(p):
    return np.log(p / (1 - p))


def sign_test_power(p_base, diff, cells, reps, rng):
    if p_base + diff >= 0.999:
        diff = 0.999 - p_base
    b0, b1 = logit(p_base), logit(p_base + diff)
    hits = 0
    for _ in range(NSIM):
        u = rng.normal(0, SIGMA, cells).repeat(reps)
        # The shared random effect shrinks the marginal accuracies towards 0.5; they are
        # reported beside the base values in the output.
        a = 1 / (1 + np.exp(-(b0 + u))) > rng.random(u.size)
        b = 1 / (1 + np.exp(-(b1 + u))) > rng.random(u.size)
        pos, neg = int((b & ~a).sum()), int((a & ~b).sum())
        if pos + neg and stats.binomtest(pos, pos + neg, alternative="greater").pvalue < ALPHA_ONE_SIDED:
            hits += 1
    return hits / NSIM


def marginal(p, rng):
    """Marginal accuracy produced by base probability p after the random effect."""
    u = rng.normal(0, SIGMA, 200000)
    return float(np.mean(1 / (1 + np.exp(-(logit(p) + u)))))


def main():
    rng = np.random.default_rng(SEED)
    rows = []
    for study, cells, reps in (("Study 3 (RCAEval RE2-OB + RE2-TT)", STUDY3_CELLS, STUDY3_REPS),
                               ("Study 2 H1 (own campaign)", STUDY2_ALIVE_CELLS, STUDY2_REPS)):
        for p0 in (0.2, 0.3, 0.4, 0.5):
            for d in (0.05, 0.10, 0.15, 0.20, 0.30):
                pw = sign_test_power(p0, d, cells, reps, rng)
                rows.append({"analysis": study, "cases": cells * reps, "base_accuracy": p0,
                             "difference": d,
                             "marginal_base": marginal(p0, rng),
                             "marginal_challenger": marginal(min(p0 + d, 0.999), rng),
                             "power": pw})
    loc = pd.DataFrame(rows)
    mdd = (loc[loc.power >= 0.80].groupby(["analysis", "base_accuracy"]).difference.min()
           .rename("minimum_detectable_difference_80").reset_index())

    k_rows = []
    for K in (16, 20, 24, 28):
        for pi in (0.6, 0.65, 0.7, 0.75, 0.8, 0.85, 0.9):
            x = rng.binomial(K, pi, NSIM)
            pw = np.mean([stats.binomtest(int(v), K, alternative="greater").pvalue < 0.05 for v in x])
            k_rows.append({"cells": K, "pi": pi, "power": pw})
    loo = pd.DataFrame(k_rows)

    s_rows = []
    for n in (18, 30, 39, 41, 50):
        for rho in (0.3, 0.4, 0.5, 0.6):
            r = 2 * np.sin(np.pi * rho / 6)                  # Pearson r giving Spearman rho
            cov = [[1, r], [r, 1]]
            hits = 0
            for _ in range(NSIM // 4):
                x = rng.multivariate_normal([0, 0], cov, n)
                if stats.spearmanr(x[:, 0], x[:, 1]).pvalue < 0.05:
                    hits += 1
            s_rows.append({"services": n, "rho": rho, "power": hits / (NSIM // 4)})
    sp = pd.DataFrame(s_rows)

    loc.to_csv(os.path.join(HERE, "power_localisation.csv"), index=False)
    mdd.to_csv(os.path.join(HERE, "power_mdd.csv"), index=False)
    loo.to_csv(os.path.join(HERE, "power_loo_sign_test.csv"), index=False)
    sp.to_csv(os.path.join(HERE, "power_spearman.csv"), index=False)

    def md(df):
        h = list(df.columns)
        out = ["| " + " | ".join(h) + " |", "|" + "---|" * len(h)]
        out += ["| " + " | ".join(f"{v:.3f}" if isinstance(v, float) else str(v) for v in r) + " |"
                for r in df.itertuples(index=False)]
        return "\n".join(out)

    text = ["# A priori power analysis for Studies 2 and 3", "",
            "Generated by `analysis/v4/power_analysis.py` (seed %d, %d simulations per point). "
            "Paired sign test, one-sided alpha %.3f; within-cell logit random effect sigma %.1f."
            % (SEED, NSIM, ALPHA_ONE_SIDED, SIGMA), "",
            "## Minimum detectable difference in top-1 accuracy at 80% power", "", md(mdd), "",
            "## Leave-one-application-out sign test (alpha 0.05, one-sided)", "", md(loo), "",
            "## Service-level Spearman (alpha 0.05, two-sided)", "", md(sp), "",
            "## Full localisation grid", "", md(loc), ""]
    with open(os.path.join(HERE, "power_analysis.md"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write("\n".join(text))
    print("\n".join(text[:40]))


if __name__ == "__main__":
    main()
