"""
make_manifest.py -- expand design/study2.yaml into the Study 2 run manifest and its budget.

Each run is one (block, application, environment, resilience condition, service, fault, load,
mix, repetition). Services for blocks with `services_per_app` are chosen by a stratified rule
fixed here: sort the application's services by out-degree then name in the frozen graph and
take evenly spaced positions, so the subset spans low and high fan-out. Null runs (no fault)
are added per application and environment at `null_run_share`. The run order is randomised
within each (environment, application, condition) group with the design seed, because
redeploying a stack between runs costs minutes.

Outputs: design/study2_manifest.csv, design/study2_budget.csv
Run: python tools/v4/make_manifest.py
"""
from __future__ import annotations

import os

import numpy as np
import pandas as pd
import yaml

REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
DESIGN = os.path.join(REPO, "design", "study2.yaml")


def spaced(services, k):
    """k evenly spaced picks from a list, deterministic."""
    if k >= len(services):
        return list(services)
    idx = np.unique(np.round(np.linspace(0, len(services) - 1, k)).astype(int))
    return [services[i] for i in idx]


def main():
    d = yaml.safe_load(open(DESIGN, encoding="utf-8"))
    rng = np.random.default_rng(d["seed"])
    t = d["timing_s"]
    run_s = sum(t.values())
    rows = []
    for name, b in d["blocks"].items():
        variants = b.get("variants") or [{"load": b.get("load", "medium"), "mix": b.get("mix", "default")}]
        conditions = b.get("resilience", "none")
        conditions = conditions if isinstance(conditions, list) else [conditions]
        for app in b["applications"]:
            a = d["applications"][app]
            services = sorted(a["services"])
            if "services_per_app" in b:
                services = spaced(services, b["services_per_app"])
            for cond in conditions:
                for v in variants:
                    for svc in services:
                        for fault in b["faults"]:
                            envs = d["faults"][fault].get("environments")
                            if envs and b["environment"] not in envs:
                                continue
                            for rep in range(1, b["repetitions"] + 1):
                                rows.append({"block": name, "environment": b["environment"],
                                             "application": app, "resilience": cond,
                                             "load": v["load"], "mix": v["mix"], "service": svc,
                                             "fault": fault, "repetition": rep})
    m = pd.DataFrame(rows)
    nulls = []
    for (env, app, cond, load, mix), g in m.groupby(["environment", "application", "resilience",
                                                     "load", "mix"]):
        for rep in range(1, int(np.ceil(len(g) * d["null_run_share"])) + 1):
            nulls.append({"block": "null", "environment": env, "application": app,
                          "resilience": cond, "load": load, "mix": mix, "service": "",
                          "fault": "none", "repetition": rep})
    m = pd.concat([m, pd.DataFrame(nulls)], ignore_index=True)
    m["order_key"] = rng.random(len(m))
    m = m.sort_values(["environment", "application", "resilience", "order_key"]).reset_index(drop=True)
    m.insert(0, "run_id", ["r%04d" % i for i in range(1, len(m) + 1)])
    m = m.drop(columns="order_key")
    m.to_csv(os.path.join(REPO, "design", "study2_manifest.csv"), index=False)

    budget = (m.groupby("block").size().rename("runs").reset_index())
    budget.loc[len(budget)] = ["total", len(m)]
    budget["hours"] = budget.runs * run_s / 3600
    budget["run_seconds"] = run_s
    budget.to_csv(os.path.join(REPO, "design", "study2_budget.csv"), index=False)
    svc = sum(len(a["services"]) for a in d["applications"].values())
    print(budget.to_string(index=False))
    print("applications", len(d["applications"]), "services", svc,
          "faults", len(d["faults"]), "resilience conditions", len(d["resilience_conditions"]))


if __name__ == "__main__":
    main()
