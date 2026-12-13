#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Score A and B against R (old model) on final memory only. Writes results.jsonl + summary printed."""
import glob, json, os, sys, importlib.util, multiprocessing as mp
import numpy as np

ROOT = "/Users/abel.santos/Downloads/DEV PROJECTS/Tau Alpha/tau-alpha"
CMP = os.path.join(ROOT, "tools/talos_v2_g1/compare")
OUT = os.path.join(ROOT, "work/talos_v2_g1/score")
sys.path.insert(0, CMP)
import adapters as AD  # noqa
spec = importlib.util.spec_from_file_location("talos_model_r", os.path.join(ROOT, "tools/talos_v2_model/talos_v2_model.py"))
MR = importlib.util.module_from_spec(spec); sys.modules["talos_model_r"] = MR; spec.loader.exec_module(MR)

_mem = None
PUSHF = ("op", "addr", "w", "h", "fg", "bg", "glyph", "sx", "sy", "glyph_hi", "subop")


def run_r(stim):
    """-> (engine, notes). Raises MR.ElaborationError. Untranslatable actions are listed in notes."""
    global _mem
    if _mem is None:
        _mem = MR.Memory()
    params = dict(stim["params"])
    params["SOC_DECODE_BITS"] = stim["decode_bits"]
    init = stim["init"]
    ri = {"regions": [(a, w) for a, w in init.get("regions", [])]}
    if init.get("clut") is not None:
        ri["clut"] = [v for v in init["clut"]]
    if init.get("corners") is not None:
        ri["rc"] = init["corners"]
    if init.get("font") is not None:
        ri["font_ram"] = init["font"]
    if init.get("font_rom") is not None:
        ri["font_rom"] = init["font_rom"]
    if ri.get("clut") and any(v is None for v in ri["clut"]):
        ri["clut"] = [0 if v is None else v for v in ri["clut"]]
    e = MR.Talos(params, ri, memory=_mem)
    notes = []
    hang = False
    for act in stim["actions"]:
        k = act[0]
        try:
            if k == "push":
                f = {x: act[1][x] for x in PUSHF if x in act[1]}
                if act[1].get("rev"):
                    notes.append("rev")
                for _ in range(act[2] if len(act) > 2 else 1):
                    e.push(f)
            elif k == "mmio_w":
                for _ in range(act[3] if len(act) > 3 else 1):
                    e.mmio_write(act[1], act[2])
                if e.p["VIEW_ENABLE"] and e._decode(act[1]) == MR.R_VID_MODE and e.p["SOC_DECODE_BITS"] >= 10:
                    e.view_in["en"] = act[2] & 1
            elif k in ("mmio_r", "status", "late_lines", "sys_cycles"):
                pass
            elif k == "wait_idle":
                e.drain()
            elif k == "fence":
                e.push({"op": MR.OP_FENCE}); e.drain()
            elif k == "fill":
                e.fill(act[1])
            elif k == "vblank":
                e.vblank()
            elif k == "flip":
                e.flip_request()
            elif k == "reset":
                e.reset()
            elif k == "cpu_reset":
                e.fb_addr = e.fb_size = e.fb_color = 0
            elif k == "mem":
                e.stalled = not act[1]
            elif k == "text_light":
                e.mmio_write(MR.R_TEXT_MODE, act[1])
            elif k == "dbuf_cpu":
                e.mmio_write(MR.R_DBUF_CPU, act[1])
            elif k == "view_en":
                e.view_in["en"] = act[1] & 1
            else:
                notes.append("untranslatable:" + k)
        except MR.ModelHang:
            hang = True
    if not e.stalled and not hang:
        e.drain()
    return e, notes


def work(stim):
    sid = stim["id"]
    free = stim.get("free", False) or bool(set(stim.get("tags", [])) & {"timing", "ood"})
    if stim.get("elab_only"):
        return dict(id=sid, status="elab_only")
    if free:
        return dict(id=sid, status="free")
    stim = dict(stim, init=AD.expand_init(stim.get("init")))
    db = stim.get("decode_bits")
    if db is None:
        db = 10 if stim["params"].get("VIEW_ENABLE") else 9
    stim["decode_bits"] = db
    ea = AD.elab_a(stim["params"], db)[0]; eb = AD.elab_b(stim["params"], db)[0]
    if not (ea and eb):
        return dict(id=sid, status="ab_reject")
    try:
        e, notes = run_r(stim)
    except MR.ElaborationError as ex:
        return dict(id=sid, status="r_cannot", why="elab: %s" % ex)
    except Exception as ex:
        return dict(id=sid, status="r_cannot", why="%s: %s" % (type(ex).__name__, ex))
    bad_notes = [n for n in notes if n.startswith("untrans")]
    if bad_notes:
        return dict(id=sid, status="r_cannot", why=bad_notes[0])
    rdirty = np.unique(np.concatenate(e.mem.dirty)) if e.mem.dirty else np.zeros(0, dtype=np.int64)
    res = dict(id=sid, status="compared", tags=stim.get("tags", []), rules=stim.get("rules", []))
    for name, cls in (("A", AD.SideA), ("B", AD.SideB)):
        try:
            s, tr = AD.run_side(cls, stim)
        except Exception as ex:
            res[name] = dict(equal=False, crash="%s: %s" % (type(ex).__name__, ex)); continue
        w, get = s.memory()
        addrs = sorted(set(int(a) for a in w) | set(int(a) for a in rdirty))
        bad = [a for a in addrs if get(a) != int(e.mem.a[a])]
        res[name] = dict(equal=not bad, n=len(bad), first=bad[0] if bad else None,
                         sample=[(a, get(a), int(e.mem.a[a])) for a in bad[:3]], ops=sorted(set(s.ops)))
    return res


def main():
    files = sorted(glob.glob(os.path.join(ROOT, "work/talos_v2_g1/compare/stimulus/*.jsonl")))
    stims = [json.loads(l) for f in files for l in open(f)]
    with mp.Pool(min(8, os.cpu_count() or 4)) as pool:
        out = pool.map(work, stims, chunksize=8)
    with open(os.path.join(OUT, "results.jsonl"), "w") as fh:
        for r in out:
            fh.write(json.dumps(r, default=str) + "\n")
    from collections import Counter
    print(Counter(r["status"] for r in out))
    print(Counter(r.get("why", "")[:60] for r in out if r["status"] == "r_cannot"))


if __name__ == "__main__":
    main()
