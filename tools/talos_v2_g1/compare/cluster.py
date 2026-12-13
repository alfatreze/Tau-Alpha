#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Cluster every non-identical result (results/*.results.jsonl) by cause; write results/clusters.json and one minimal
reproducer per cluster to repro/<cluster>.jsonl (the stimulus with the fewest actions).

  python3 cluster.py
"""
import glob
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.abspath(os.path.join(HERE, "..", "..", "..")), "work", "talos_v2_g1", "compare")

NAMES = {
    "F1": "fill request pending at an engine reset: A serves it after reset, B discards it",
    "F2": "VID_MODE read bit [1] (pending): A = requested != latched, B = 0",
    "F3": "FEAT_OVERLAP BLIT outside the C-OVL-1 domain with source/destination overlap: A top-down, B snapshot",
    "F4": "FEAT_OVERLAP BLIT with blend whose destination rows overlap each other "
          "(DST_STRIDE < w), source disjoint: A = FEAT_OVERLAP 0 result, B = snapshot",
    "X": "racing change or model-step granularity (step/dispatch, reset mid-command, DBUF/sticky/TEXT change "
         "without a fence): FREE (C-ORD-5, C-RST-2); see the C-DBUF-4 probe for the one rule that is not FREE",
    "T1a": "keyed BLIT: A pre-reads the destination for key alone (2wh read words), B does not (C-BLIT-7 FREE)",
    "T1b": "keyed BLIT: B skips keyed words (write requests split around them), A writes them back unchanged",
    "T2": "RRECT/CORNERS corner spans: A issues both spans per cut even when they coincide or overlap and per k; "
          "B merges per row (C-RRECT-2 FREE)",
    "T3": "row crossing a wrap point (2^19 frame offset, 2^25 blit class): A splits the request at the wrap, "
          "B issues one request whose words wrap",
    "T4": "DSBLIT/SBLIT read pattern (C-DSB-3 / C-SBLIT-5 FREE)",
    "T?": "other request-log difference",
    "E": "elaboration accepted by one model only",
    "C": "model crash",
}


def stim_index():
    idx = {}
    for f in glob.glob(os.path.join(OUT, "stimulus", "*.jsonl")):
        for line in open(f):
            s = json.loads(line)
            idx[s["id"]] = (os.path.basename(f), s)
    return idx


def classify(r, s):
    d = r["diffs"]
    tags = set(r.get("tags", []))
    acts = [a[0] for a in s["actions"]] if s else []
    out = set()
    if r["outcome"] == "elab_disagree":
        return {"E"}
    if r["outcome"] == "crash":
        return {"C"}
    if "timing" in tags:
        return {"X"}
    func = [k for k in d if k not in ("reqlog", "monitor")]
    if "reads" in d:
        offs = [x[0] for x in d["reads"]["first"]]
        if any(o in ("0x280", 0) for o in offs) and s and s["params"].get("VIEW_ENABLE"):
            out.add("F2")
    if ("fills" in d or "final_status" in d) and "reset" in acts:
        out.add("F1")
    if "memory" in d and s and s["params"].get("FEAT_OVERLAP"):
        out.add("F3" if ("ovl_ood" in tags or "ood" in tags) else "F4")
    if func and not out:
        out.add("?F")
    if "reqlog" in d:
        for i, op, x, y in d["reqlog"]["cmds"]:
            if op == 4 and x[1] > y[1]:
                out.add("T1a")
            if op == 4 and x[3] != y[3]:
                out.add("T1b")
            if op in (8, 10):
                out.add("T2")
            elif op in (6, 11) and x[1] != y[1]:
                out.add("T4")
            elif x[1] == y[1] and x[3] == y[3] and (x[0] != y[0] or x[2] != y[2]):
                out.add("T3")
        if not any(k.startswith("T") for k in out) and not (d["reqlog"]["cmds"] == [] and "F1" in out):
            out.add("T?")
    return out


def main():
    idx = stim_index()
    clusters = {}
    totals = {"run": 0}
    for f in sorted(glob.glob(os.path.join(OUT, "results", "*.results.jsonl"))):
        src = os.path.basename(f).replace(".results.jsonl", "")
        for line in open(f):
            r = json.loads(line)
            totals["run"] += 1
            totals[r["outcome"]] = totals.get(r["outcome"], 0) + 1
            if r["outcome"] in ("identical", "rejected"):
                continue
            fn, s = idx.get(r["id"], (None, None))
            for c in classify(r, s):
                e = clusters.setdefault(c, dict(name=NAMES.get(c, c), n=0, by_source={}, free=0, examples=[],
                                                best=None))
                e["n"] += 1
                e["by_source"][src] = e["by_source"].get(src, 0) + 1
                e["free"] += int(bool(r.get("free")))
                if len(e["examples"]) < 4:
                    e["examples"].append(r["id"])
                size = len(s["actions"]) if s else 10 ** 9
                if e["best"] is None or size < e["best"][0]:
                    e["best"] = (size, r["id"], fn)
    os.makedirs(os.path.join(OUT, "repro"), exist_ok=True)
    for c, e in clusters.items():
        size, sid, fn = e["best"]
        if fn:
            with open(os.path.join(OUT, "repro", c + ".jsonl"), "w") as fh:
                fh.write(json.dumps(idx[sid][1], separators=(",", ":")) + "\n")
            e["repro"] = "repro/%s.jsonl (%s)" % (c, sid)
        del e["best"]
    json.dump(dict(totals=totals, clusters=clusters), open(os.path.join(OUT, "results", "clusters.json"), "w"),
              indent=1)
    print(totals)
    for c in sorted(clusters):
        e = clusters[c]
        print("%-4s n=%-4d free=%-4d %s\n      %s\n      %s" % (c, e["n"], e["free"], e["by_source"], e["name"],
                                                             e.get("repro")))


if __name__ == "__main__":
    main()
