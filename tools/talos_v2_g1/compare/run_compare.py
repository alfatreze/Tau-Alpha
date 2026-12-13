#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Run every neutral stimulus through both models and record the differences.

  python3 run_compare.py [stimulus/*.jsonl ...]     (default: every stimulus/*.jsonl)
Writes results/<file>.results.jsonl (one line per stimulus: id, tags, outcome, diffs) and results/summary.json.
"""
import glob
import json
import os
import sys
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.abspath(os.path.join(HERE, "..", "..", "..")), "work", "talos_v2_g1", "compare")
sys.path.insert(0, HERE)
import adapters as AD  # noqa: E402


def main(files):
    os.makedirs(os.path.join(OUT, "results"), exist_ok=True)
    summary = {}
    for f in files:
        t0 = time.time()
        tot = {}
        out = []
        for line in open(f):
            s = json.loads(line)
            try:
                r = AD.compare_stim(s)
            except Exception as ex:                                     # a model crash is itself a finding
                r = dict(outcome="crash", diffs={"crash": "%s: %s" % (type(ex).__name__, ex)},
                         tb=traceback.format_exc()[-600:])
            r["id"] = s["id"]
            r["tags"] = s.get("tags", [])
            r["free"] = s.get("free", False)
            r["rules"] = s.get("rules", [])
            out.append(r)
            tot[r["outcome"]] = tot.get(r["outcome"], 0) + 1
        base = os.path.basename(f).replace(".jsonl", "")
        with open(os.path.join(OUT, "results", base + ".results.jsonl"), "w") as fh:
            for r in out:
                fh.write(json.dumps(r, default=str, separators=(",", ":")) + "\n")
        summary[base] = dict(total=len(out), **tot)
        print("%-28s %4d  %s  (%.0f s)" % (base, len(out), tot, time.time() - t0), flush=True)
    path = os.path.join(OUT, "results", "summary.json")
    old = json.load(open(path)) if os.path.exists(path) else {}
    old.update(summary)
    json.dump(old, open(path, "w"), indent=1)


if __name__ == "__main__":
    fs = sys.argv[1:] or sorted(glob.glob(os.path.join(OUT, "stimulus", "*.jsonl")))
    main(fs)
