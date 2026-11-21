"""
graph_edges.py -- FOLLOW-ON TO PILOT P5 (post hoc, descriptive): which edges of the frozen
dependency graphs never occur in campaign traffic, and what that does to ancestor counts.

P5 found the Social Network graph's edge set differs from every campaign window by the same
two edges. This script names them and the services whose ancestor counts they change. It was
written after P5's result was seen and is labelled post hoc.

Output: analysis/pilot_v4/graph_edges.csv (one row per graph edge with whether any campaign
window contains it) and analysis/pilot_v4/graph_ancestors.csv (ancestor counts from the frozen
graph and from campaign traffic, per service).
Run: python analysis/pilot_v4/graph_edges.py
"""
from __future__ import annotations

import glob
import gzip
import json
import os
import sys

import networkx as nx
import pandas as pd

HERE = os.path.dirname(os.path.abspath(__file__))
REPO = os.path.dirname(os.path.dirname(HERE))
sys.path.insert(0, HERE)
from pilot_v4 import GRAPHS, edges_of  # noqa: E402

INFRA = ("mongo", "redis", "memcached", "jaeger")


def main():
    erows, arows = [], []
    for app, rel in GRAPHS.items():
        with open(os.path.join(REPO, rel), encoding="utf-8") as fh:
            meta = json.load(fh)
        G = nx.node_link_graph(meta, edges="edges")
        seen = set()
        for f in sorted(glob.glob(os.path.join(REPO, "data", "campaign", "runs", f"run_{app}_*.json"))):
            r = json.load(open(f, encoding="utf-8"))
            for w in ("baseline_window", "fault_window"):
                with gzip.open(os.path.join(REPO, r["raw_spans"][w]["path"]), "rt",
                               encoding="utf-8") as fh:
                    seen |= edges_of(json.load(fh)["traces"])
        canon = [(u, v) for u, v in G.edges() if not any(i in v for i in INFRA)]
        for u, v in canon:
            erows.append({"app": app, "caller": u, "callee": v,
                          "in_campaign_traffic": (u, v) in seen,
                          "graph_captured_at": meta.get("graph", {}).get("captured_at", "")})
        T = nx.DiGraph([e for e in canon if e in seen])
        for s in G.nodes():
            if any(i in s for i in INFRA) or G.in_degree(s) == 0:
                continue
            arows.append({"app": app, "service": s,
                          "ancestors_frozen_graph": len(nx.ancestors(G, s)),
                          "ancestors_campaign_traffic": len(nx.ancestors(T, s)) if s in T else 0})
    e, a = pd.DataFrame(erows), pd.DataFrame(arows)
    e.to_csv(os.path.join(HERE, "graph_edges.csv"), index=False)
    a.to_csv(os.path.join(HERE, "graph_ancestors.csv"), index=False)
    print(e[~e.in_campaign_traffic].to_string(index=False))
    print(a[a.ancestors_frozen_graph != a.ancestors_campaign_traffic].to_string(index=False))


if __name__ == "__main__":
    main()
