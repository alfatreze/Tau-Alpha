#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Find the first action after which the two models' memories differ (both run to idle after every action).

  python3 first_divergence.py <stimulus.jsonl> <id> [--write-repro out.jsonl]
Prints the diverging action, the sticky state of both models, and optionally writes a minimal reproducer (initial
state + the sticky setup + the one diverging command) in the neutral format.
"""
import json
import sys
import os

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import adapters as AD  # noqa: E402


def load(path, sid):
    for line in open(path):
        s = json.loads(line)
        if s["id"] == sid:
            return s
    raise SystemExit("no such id")


def main():
    path, sid = sys.argv[1], sys.argv[2]
    s = load(path, sid)
    s = dict(s, init=AD.expand_init(s.get("init")))
    if s.get("decode_bits") is None:
        s["decode_bits"] = 10 if s["params"].get("VIEW_ENABLE") else 9
    a, b = AD.SideA(s), AD.SideB(s)
    for i, act in enumerate(s["actions"]):
        for side in (a, b):
            st = dict(s, actions=[act])
            k = act[0]
            if k == "push":
                [side.push(act[1]) for _ in range(act[2] if len(act) > 2 else 1)]
            elif k == "mmio_w":
                side.mmio_w(act[1], act[2], act[3] if len(act) > 3 else 1)
            elif k == "mmio_r":
                side.mmio_r(act[1])
            elif k == "status":
                pass
            elif k in ("wait_idle", "fence", "vblank", "flip", "reset", "cpu_reset", "dispatch"):
                getattr(side, k)()
            else:
                getattr(side, k)(act[1])
            if side.available():
                side.wait_idle()
        wa, ga = a.memory()
        wb, gb = b.memory()
        bad = sorted(x for x in set(wa) | set(wb) if ga(x) != gb(x))
        if bad:
            print("first divergence after action %d: %s" % (i, act))
            print("words", len(bad), "first", bad[0], [(x, ga(x), gb(x)) for x in bad[:6]])
            print("A sticky", a.e.blt)
            m = b.m
            print("B sticky", dict(src_base=m.src_base, src_stride=m.src_stride, dst_base=m.dst_base,
                                   dst_stride=m.dst_stride, key_en=m.key_en, key=m.key, blend_en=m.blend_en,
                                   mode=m.blend_mode, alpha=m.blend_alpha))
            return i
    print("no divergence")


if __name__ == "__main__":
    main()
