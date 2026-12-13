#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Translate both authors' vector files into the neutral stimulus format of adapters.py.

  python3 translate.py      -> stimulus/from_A.jsonl, stimulus/from_B.jsonl, stimulus/translate_counts.json
Only the commands and the initial state are taken; the authors' expectations are not used (the comparison is A
against B). What cannot be translated is counted, not dropped silently.
"""
import glob
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import adapters as AD  # noqa: E402

ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WORK = os.path.join(ROOT, "work", "talos_v2_g1")
OUT = os.path.join(WORK, "compare")
os.makedirs(os.path.join(OUT, "stimulus"), exist_ok=True)
CONTRACT_PARAMS = set(AD.MB.DEFAULT_PARAMS)


def from_a(v):
    """A vector -> (neutral stimulus or None, reason)."""
    p = dict(v["params"])
    db = p.pop("SOC_DECODE_BITS", None)
    cap = p.pop("CAP_REV_BIT", 1)
    if cap != 1:
        return None, "CAP_REV_BIT=0 has no B equivalent"
    init = v.get("init", {})
    ni = {"regions": [[a, AD.MA.b64_to_words(s)] for a, s in init.get("regions", [])],
          "clut": init.get("clut"),
          "font": AD.MA.b64_to_words32(init["font"]) if init.get("font") else None,
          "font_rom": AD.MA.b64_to_words32(init["font_rom"]) if init.get("font_rom") else None,
          "corners": init.get("corners")}
    acts, offs = [], []
    tags = set()
    for a in v["actions"]:
        (k, val), = a.items()
        if k == "push":
            f = dict(val)
            rep = f.pop("repeat", 1)
            acts.append(["push", f, rep])
        elif k == "mmio_w":
            acts.append(["mmio_w", val[0], val[1], val[2] if len(val) > 2 else 1])
        elif k == "mmio_r":
            acts.append(["mmio_r", val])
            offs.append(val)
        elif k == "mem_available":
            acts.append(["mem", int(bool(val))])
        elif k in ("step",):
            acts.append(["step", val])
            tags.add("timing")
        elif k == "dispatch":
            acts.append(["dispatch"])
            tags.add("timing")
        elif k in ("wait_idle", "fence", "vblank", "flip", "reset", "cpu_reset"):
            acts.append([k])
        elif k in ("fill", "sys_cycles", "late_lines", "text_light", "dbuf_cpu"):
            acts.append([k, val])
        else:
            return None, "unknown A action " + k
    if v.get("compare") == "safety":
        tags.add("ood")
    return dict(id="A:" + v["id"], origin="A-vec", set=v["set"], tags=sorted(tags), free=v.get("compare") == "safety",
                params=p, decode_bits=db, init=ni, actions=acts, _read_offs=offs, rules=v.get("rules", [])), None


def from_b(v):
    params = dict(v.get("params") or {})
    db = v.get("decode_bits")
    if v.get("kind") == "elab":
        return dict(id="B:" + v["id"], origin="B-vec", set=v["set"], tags=["elab"], free=False, params=params,
                    decode_bits=db, elab_only=True, init={}, actions=[], rules=v.get("rules", [])), None
    init = v.get("init", {})
    ni = {"regions": [[a, AD.MB.expand_words(w)] for a, w in init.get("regions", [])],
          "clut": v.get("clut"), "font": None, "font_rom": None, "corners": v.get("corners")}
    if v.get("font"):
        img = [0] * AD.MB.FONT_WORDS
        for base, words in v["font"].get("regions", []):
            for i, x in enumerate(AD.MB.expand_words(words)):
                img[(base + i) % AD.MB.FONT_WORDS] = x
        ni["font"] = img
    if v.get("font_rom"):
        img = [0] * AD.MB.FONT_ROM_WORDS
        for base, words in v["font_rom"].get("regions", []):
            for i, x in enumerate(AD.MB.expand_words(words)):
                img[base + i] = x
        ni["font_rom"] = img
    acts, offs, tags = [], [], set()
    for a in v["actions"]:
        t = a["a"]
        if t == "push":
            f = {k: a[k] for k in ("op", "addr", "w", "h", "fg", "bg", "glyph", "sx", "sy", "glyph_hi", "subop", "rev")
                 if k in a}
            acts.append(["push", f, a.get("repeat", 1)])
        elif t == "mmio_w":
            acts.append(["mmio_w", a["off"], a["val"], 1])
        elif t == "mmio_r":
            acts.append(["mmio_r", a["off"]])
            offs.append(a["off"])
        elif t in ("text_light", "dbuf_cpu", "view_en", "late_lines"):
            acts.append([t, a["v"]])
        elif t == "flip_req":
            acts.append(["flip"])
        elif t == "fill":
            acts.append(["fill", a["line"]])
        elif t == "step":
            acts.append(["step", a.get("n", 1)])
            tags.add("timing")
        elif t == "mem":
            acts.append(["mem", int(bool(a["ready"]))])
        elif t == "tick_sys":
            acts.append(["sys_cycles", a.get("n", 1)])
        elif t == "expect":
            acts.append(["status"])
        elif t in ("vblank", "wait_idle", "fence", "reset", "cpu_reset"):
            acts.append([t])
        else:
            return None, "unknown B action " + t
    if (v.get("expect") or {}).get("free"):
        tags.add("ood")
    return dict(id="B:" + v["id"], origin="B-vec", set=v["set"], tags=sorted(tags),
                free=bool((v.get("expect") or {}).get("free")), params=params, decode_bits=db, init=ni,
                actions=acts, _read_offs=offs, rules=v.get("rules", [])), None


def main():
    counts = {}
    for name, pat, fn in (("A", "a/vectors/*.jsonl", from_a),
                          ("B", "b/vectors/*.jsonl", from_b)):
        out, n, bad = [], 0, []
        for f in sorted(glob.glob(os.path.join(WORK, pat))):
            for line in open(f):
                v = json.loads(line)
                if "header" in v:
                    continue
                n += 1
                s, why = fn(v)
                if s is None:
                    bad.append([v.get("id"), why])
                else:
                    out.append(s)
        with open(os.path.join(OUT, "stimulus", "from_%s.jsonl" % name), "w") as fh:
            for s in out:
                fh.write(json.dumps(s, separators=(",", ":")) + "\n")
        counts[name] = dict(vectors=n, translated=len(out), untranslated=bad)
        print("%s: %d vectors, %d translated, %d not" % (name, n, len(out), len(bad)))
    json.dump(counts, open(os.path.join(OUT, "stimulus", "translate_counts.json"), "w"), indent=1)


if __name__ == "__main__":
    main()
