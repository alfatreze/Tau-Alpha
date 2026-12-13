#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""For a stimulus, compare A and B each against the same model built with FEAT_OVERLAP = 0 (C-OVL-2 probe).

  python3 ovl_probe.py <stimulus.jsonl> <id> ...
"""
import json, os, sys
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import adapters as AD

def mem_of(cls, s):
    side, _ = AD.run_side(cls, s)
    w, g = side.memory()
    return w, g

def diff(x, y):
    (wa, ga), (wb, gb) = x, y
    return sum(1 for a in set(wa) | set(wb) if ga(a) != gb(a))

path = sys.argv[1]
want = set(sys.argv[2:])
for line in open(path):
    s = json.loads(line)
    if s["id"] not in want:
        continue
    s = dict(s, init=AD.expand_init(s.get("init")))
    s.setdefault("decode_bits", None)
    if s["decode_bits"] is None:
        s["decode_bits"] = 10 if s["params"].get("VIEW_ENABLE") else 9
    s0 = dict(s, params=dict(s["params"], FEAT_OVERLAP=0))
    A1, B1, A0, B0 = mem_of(AD.SideA, s), mem_of(AD.SideB, s), mem_of(AD.SideA, s0), mem_of(AD.SideB, s0)
    print(s["id"], "A1-B1", diff(A1, B1), "A1-A0", diff(A1, A0), "B1-B0", diff(B1, B0), "A0-B0", diff(A0, B0))
