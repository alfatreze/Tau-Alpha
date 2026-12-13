#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Differential adapters: drive model A (talos-g1-cold) and model B (talos-g1-cold-b) with one neutral stimulus.

Neutral stimulus (one JSON object per line in stimulus/*.jsonl):
  {"id", "origin": "A-vec"|"B-vec"|"own", "tags": [...], "free": bool (result FREE per the contract),
   "params": {contract build parameters}, "decode_bits": 9|10|None,
   "init": {"regions": [[addr, [words]]], "clut": [256 or null entries] | null, "font": [6112] | null,
            "font_rom": [3040] | null, "corners": [16] | null},
   "actions": [[kind, args...], ...]}
Action kinds: push {fields} [repeat] | mmio_w off val [repeat] | mmio_r off | wait_idle | fence | fill line | vblank |
  flip | reset | cpu_reset | mem 0/1 | text_light v | dbuf_cpu v | view_en v | late_lines n | sys_cycles n |
  step n | dispatch | status
At the end both models are run to idle (no extra FENCE) when memory is available.

Translations made here (the models are not edited):
  * fills: A serves a fill at the request (when memory is available); B queues it until its next step. The adapter
    serves B's fill queue right after a fill request and after memory becomes available (B's own fill-first rule).
  * view_en: A drives view_en from VID_MODE[0]; B has a separate input. A VID_MODE write is also given to B as
    set_view_en; a "view_en" action sets A's VID_MODE request bit and B's input.
  * text_light / dbuf_cpu: A through its TEXT_MODE / DBUF_CPU registers, B through its inputs.
  * dispatch: A.dispatch(); B: one _step1() when nothing runs and a command is held (B's dispatch is one step).
  * step n: each model's own step (units differ; such stimuli are tagged "timing").
"""
import importlib.util
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
G1 = os.path.dirname(HERE)                      # tools/talos_v2_g1
ROOT = os.path.abspath(os.path.join(HERE, "..", "..", ".."))
WORK = os.path.join(ROOT, "work", "talos_v2_g1")      # generated vectors, stimuli and results (gitignored)
PATH_A = os.path.join(G1, "a", "model", "talos_v2_model.py")
PATH_B = os.path.join(G1, "b", "model", "talos_v2_model.py")


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


MA = _load("talos_model_a", PATH_A)
MB = _load("talos_model_b", PATH_B)

VID_MODE = 0x280
STATUS_FIELDS = ("idle", "fence", "free", "ovf", "full", "caps", "disp", "pending", "fill_done_line",
                 "fill_done_count", "fill_seen", "view_active")
A_STATUS = dict(idle="gfx_idle", fence="gfx_fence", free="gfx_free", ovf="gfx_ovf", full="cmd_full", caps="gfx_caps",
                disp="dbuf_disp_buf", pending="dbuf_flip_pending", fill_done_line="fill_done_line",
                fill_done_count="fill_done_inc", fill_seen="fill_seen", view_active="view_active")


class Rejected(Exception):
    pass


def status_a(e):
    s = e.status()
    return {k: int(s[A_STATUS[k]]) for k in STATUS_FIELDS}


def status_b(m):
    s = m.status()
    return {k: int(s[k]) for k in STATUS_FIELDS}


def elab_a(params, decode_bits):
    kw = dict(params)
    kw["SOC_DECODE_BITS"] = decode_bits
    try:
        p = MA.Params(**kw).validate()
        return True, p.caps(), None
    except MA.ElaborationError as ex:
        return False, None, str(ex)


def elab_b(params, decode_bits):
    try:
        p = MB.elaborate(params)
        MB.TalosV2(params, decode_bits)
        return True, MB.caps_of(p), None
    except MB.ElaborationError as ex:
        return False, None, str(ex)


class SideA:
    name = "A"

    def __init__(self, stim):
        kw = dict(stim["params"])
        kw["SOC_DECODE_BITS"] = stim.get("decode_bits")
        init = stim.get("init") or {}
        e = MA.TalosV2(MA.Params(**kw), font_rom=init.get("font_rom"))
        for a, words in init.get("regions", []):
            e.mem.load(a, words)
        if init.get("clut") is not None:
            e.clut = list(init["clut"])
        if init.get("font") is not None:
            e.font = list(init["font"])
        if init.get("corners") is not None:
            e.corners = list(init["corners"])
        self.e = e
        self.hang = False
        self.ops = []
        orig = e.push

        def rec(**f):
            ok = orig(**f)
            if ok:
                self.ops.append(f.get("op", 0) & 15)
            return ok
        e.push = rec

    def push(self, f):
        return bool(self.e.push(**f))

    def per_cmd(self):
        """cmd index -> [rd requests, rd words, wr requests, wr words] (A seq starts at 0)."""
        out = {}
        for kind, addr, n, fill, seq in self.e.port.log:
            if fill or seq is None:
                continue
            c = out.setdefault(seq, [0, 0, 0, 0])
            j = 0 if kind == "rd" else 2
            c[j] += 1
            c[j + 1] += n
        return out

    def mmio_w(self, off, val, rep):
        self.e.mmio_write(off, val, rep)

    def mmio_r(self, off):
        return self.e.mmio_read(off)

    def wait_idle(self):
        try:
            self.e.wait_idle()
        except MA.ModelHang:
            self.hang = True

    def fence(self):
        self.e.push(op=9)
        self.wait_idle()

    def fill(self, line):
        self.e.fill_request(line)

    def vblank(self):
        self.e.vblank()

    def flip(self):
        self.e.flip_request()

    def reset(self):
        self.e.reset()

    def cpu_reset(self):
        self.e.cpu_reset()

    def mem(self, v):
        self.e.set_mem_available(v)

    def text_light(self, v):
        self.e.mmio_write(0x114, v)

    def dbuf_cpu(self, v):
        self.e.mmio_write(0x118, v)

    def view_en(self, v):
        self.e.vid_mode_req = v & 1

    def late_lines(self, n):
        self.e.late_lines = n

    def sys_cycles(self, n):
        self.e.sys_cycles(n)

    def step(self, n):
        self.e.step(n)

    def dispatch(self):
        self.e.dispatch()

    def available(self):
        return self.e.available

    def status(self):
        return status_a(self.e)

    def finish(self):
        if self.e.available:
            self.wait_idle()

    def memory(self):
        return self.e.mem.w, self.e.mem.get

    def fills(self):
        return [f[0] for f in self.e.fill_log]

    def lbs(self):
        lb = {i: v for i, v in enumerate(self.e.lb) if v is not None}
        vlb = {i: v for i, v in enumerate(self.e.vlb) if v is not None}
        return lb, vlb

    def reqs(self):
        out = {"cmd_rd": [0, 0], "cmd_wr": [0, 0], "fill_rd": [0, 0]}
        for kind, addr, n, fill, seq in self.e.port.log:
            k = "fill_rd" if fill else ("cmd_rd" if kind == "rd" else "cmd_wr")
            out[k][0] += 1
            out[k][1] += n
        return out

    def violations(self):
        # the write-rectangle and word-ceiling monitors are A's own; report protocol-class findings only
        return [v for v in self.e.monitor.violations]


class SideB:
    name = "B"

    def __init__(self, stim):
        m = MB.TalosV2(stim["params"], stim.get("decode_bits"))
        init = stim.get("init") or {}
        m.mem.load([[a, w] for a, w in init.get("regions", [])])
        if init.get("clut") is not None:
            for i, v in enumerate(init["clut"]):
                if v is not None:
                    m.clut[i] = v & 0xFFFF
        if init.get("font") is not None:
            m.load_font(init["font"])
        if init.get("font_rom") is not None:
            m.load_font_rom(init["font_rom"])
        if init.get("corners") is not None:
            m.load_corners(init["corners"])
        self.m = m
        self.hang = False
        self.ops = []
        orig = m.push

        def rec(op, *args, **kw):
            ok = orig(op, *args, **kw)
            if ok:
                self.ops.append(op & 15)
            return ok
        m.push = rec

    def per_cmd(self):
        """cmd index -> [rd requests, rd words, wr requests, wr words] (B seq starts at 1)."""
        out = {}
        for kind, addr, n, fill, seq in self.m.reqs:
            if fill:
                continue
            c = out.setdefault(seq - 1, [0, 0, 0, 0])
            j = 0 if kind == "rd" else 2
            c[j] += 1
            c[j + 1] += n
        return out

    def _serve_fills(self):
        while self.m.fill_q and self.m.mem_ready:
            self.m._step1()

    def push(self, f):
        g = dict(f)
        op = g.pop("op", 0)
        return bool(self.m.push(op, **g))

    def mmio_w(self, off, val, rep):
        for _ in range(rep):
            self.m.mmio_write(off, val)
        if self.m.p["VIEW_ENABLE"] and self.m._decode(off) == VID_MODE:
            self.m.set_view_en(val & 1)

    def mmio_r(self, off):
        return self.m.mmio_read(off)

    def wait_idle(self):
        try:
            self.m.wait_idle()
        except RuntimeError:
            self.hang = True

    def fence(self):
        self.m.push(9)
        self.wait_idle()

    def fill(self, line):
        self.m.fill_request(line)
        self._serve_fills()

    def vblank(self):
        self.m.vblank()

    def flip(self):
        self.m.flip_request()

    def reset(self):
        self.m.reset()

    def cpu_reset(self):
        self.m.cpu_reset()

    def mem(self, v):
        self.m.set_mem_ready(v)
        self._serve_fills()

    def text_light(self, v):
        self.m.set_text_light(v)

    def dbuf_cpu(self, v):
        self.m.set_dbuf_cpu(v)

    def view_en(self, v):
        self.m.set_view_en(v)

    def late_lines(self, n):
        self.m.set_late_lines(n)

    def sys_cycles(self, n):
        self.m.tick_sys(n)

    def step(self, n):
        self.m.step(n)

    def dispatch(self):
        if self.m.cur is None and self.m.held and self.m.mem_ready:
            self._serve_fills()
            self.m._step1()

    def available(self):
        return self.m.mem_ready

    def status(self):
        return status_b(self.m)

    def finish(self):
        if self.m.mem_ready:
            self.wait_idle()

    def memory(self):
        return self.m.mem.over, self.m.mem.read

    def fills(self):
        return list(self.m.fill_reports)

    def lbs(self):
        return dict(self.m.lb), dict(self.m.vlb)

    def reqs(self):
        out = {"cmd_rd": [0, 0], "cmd_wr": [0, 0], "fill_rd": [0, 0]}
        for kind, addr, n, fill, seq in self.m.reqs:
            k = "fill_rd" if fill else ("cmd_rd" if kind == "rd" else "cmd_wr")
            out[k][0] += 1
            out[k][1] += n
        return out

    def violations(self):
        return [repr(v) for v in self.m.violations]


def run_side(cls, stim):
    s = cls(stim)
    trace = {"reads": [], "accepted": [], "status": []}
    for act in stim["actions"]:
        k = act[0]
        if k == "push":
            rep = act[2] if len(act) > 2 else 1
            trace["accepted"].append(sum(s.push(act[1]) for _ in range(rep)))
        elif k == "mmio_w":
            s.mmio_w(act[1], act[2], act[3] if len(act) > 3 else 1)
        elif k == "mmio_r":
            trace["reads"].append(s.mmio_r(act[1]))
        elif k == "status":
            trace["status"].append(s.status())
        elif k in ("wait_idle", "fence", "vblank", "flip", "reset", "cpu_reset", "dispatch"):
            getattr(s, k)()
        elif k in ("fill", "mem", "text_light", "dbuf_cpu", "view_en", "late_lines", "sys_cycles", "step"):
            getattr(s, k)(act[1])
        else:
            raise ValueError("unknown action " + k)
    s.finish()
    trace["final_status"] = s.status()
    trace["hang"] = s.hang
    trace["fills"] = s.fills()
    trace["reqs"] = s.reqs()
    trace["violations"] = s.violations()
    return s, trace


def expand_init(init):
    """Generated init forms: regions may be [addr, {"seed": s, "n": n}] (seeded random words); "font_seed",
    "font_rom_seed", "clut_seed" give seeded random memories (random.Random(seed))."""
    import random
    out = dict(init or {})
    regs = []
    for a, w in out.get("regions", []):
        if isinstance(w, dict):
            r = random.Random(w["seed"])
            w = [r.getrandbits(16) for _ in range(w["n"])]
        regs.append([a, w])
    out["regions"] = regs
    if out.get("font_seed") is not None:
        r = random.Random(out.pop("font_seed"))
        out["font"] = [r.getrandbits(32) for _ in range(6112)]
    if out.get("font_rom_seed") is not None:
        r = random.Random(out.pop("font_rom_seed"))
        out["font_rom"] = [r.getrandbits(32) for _ in range(3040)]
    if out.get("clut_seed") is not None:
        r = random.Random(out.pop("clut_seed"))
        out["clut"] = [r.getrandbits(16) for _ in range(256)]
    return out


def compare_stim(stim):
    """-> dict(outcome, diffs: {aspect: detail}) ; outcome in identical | different | rejected | elab_disagree."""
    stim = dict(stim, init=expand_init(stim.get("init")))
    db = stim.get("decode_bits")
    if db is None:
        db = 10 if stim["params"].get("VIEW_ENABLE") else 9
        stim = dict(stim, decode_bits=db)
    ea, ca, xa = elab_a(stim["params"], db)
    eb, cb, xb = elab_b(stim["params"], db)
    if ea != eb:
        return dict(outcome="elab_disagree", diffs={"elaboration": "A %s (%s) B %s (%s)" % (ea, xa, eb, xb)})
    if not ea:
        return dict(outcome="rejected", diffs={}, reason=xa)
    if stim.get("elab_only"):
        if ca != cb:
            return dict(outcome="different", diffs={"caps": "A 0x%x B 0x%x" % (ca, cb)})
        return dict(outcome="identical", diffs={})
    sa, ta = run_side(SideA, stim)
    sb, tb = run_side(SideB, stim)
    d = {}
    wa, ga = sa.memory()
    wb, gb = sb.memory()
    bad = [a for a in set(wa) | set(wb) if ga(a) != gb(a)]
    if bad:
        bad.sort()
        d["memory"] = dict(words=len(bad), first=bad[0], last=bad[-1],
                           sample=[(a, ga(a), gb(a)) for a in bad[:4]])
    for k in ("reads", "accepted", "fills", "hang"):
        if ta[k] != tb[k]:
            if k == "reads":
                idx = [i for i, (x, y) in enumerate(zip(ta[k], tb[k])) if x != y]
                ids = [stim["_read_offs"][i] for i in idx] if stim.get("_read_offs") else []
                d[k] = dict(n=len(idx), first=[(hex(ids[j]) if ids else i, hex(ta[k][i]), hex(tb[k][i]))
                                               for j, i in enumerate(idx[:3])])
            else:
                d[k] = dict(A=str(ta[k])[:120], B=str(tb[k])[:120])
    for i, (x, y) in enumerate(zip(ta["status"], tb["status"])):
        if x != y:
            d.setdefault("checkpoint_status", {"at": i, "fields": {f: (x[f], y[f]) for f in x if x[f] != y[f]}})
    fs = {f: (ta["final_status"][f], tb["final_status"][f]) for f in STATUS_FIELDS
          if ta["final_status"][f] != tb["final_status"][f]}
    if fs:
        d["final_status"] = fs
    la, va = sa.lbs()
    lb, vb = sb.lbs()
    if la != lb:
        d["lb"] = sum(1 for k in set(la) | set(lb) if la.get(k) != lb.get(k))
    if va != vb:
        d["vlb"] = sum(1 for k in set(va) | set(vb) if va.get(k) != vb.get(k))
    if ta["reqs"] != tb["reqs"]:
        d["reqlog"] = dict(A=ta["reqs"], B=tb["reqs"])
        pa, pb = sa.per_cmd(), sb.per_cmd()
        cmds = []
        for i in sorted(set(pa) | set(pb)):
            x, y = pa.get(i, [0, 0, 0, 0]), pb.get(i, [0, 0, 0, 0])
            if x != y:
                op = sa.ops[i] if i < len(sa.ops) else -1
                cmds.append([i, op, x, y])
        d["reqlog"]["cmds"] = cmds[:6]
        d["reqlog"]["ops"] = sorted(set(c[1] for c in cmds))
    if ta["violations"] or tb["violations"]:
        if bool(ta["violations"]) != bool(tb["violations"]) or True:
            d_v = dict(A=ta["violations"][:2], B=tb["violations"][:2])
            if [bool(ta["violations"]), bool(tb["violations"])] != [False, False]:
                d["monitor"] = d_v
    func = [k for k in d if k not in ("reqlog", "monitor")]
    outcome = "identical" if not d else ("different" if func else "traffic_only")
    return dict(outcome=outcome, diffs=d)
