#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Directed-vector generator for the Talos engine v2 model (contract v0.2). MIT licence.

Every vector is produced by THIS tree's model (talos_v2_model.py) and carries the generator name, version and seed.
Format: plan extract section 2.1, one JSON object per line, one file per set (model/vectors/V-*.jsonl):
  {"set", "id", "rules": [...], "generator": {"name", "version", "seed"}, "params": {...}, "decode_bits",
   "init": {"pattern": ..., "regions": [[addr, words]]}, "clut": [256], "font": {"regions"}, "font_rom": {"regions"},
   "corners": [16], "actions": [...], "check": [[addr, n]], "allowed": [[addr, n]], "requirement": {...},
   "expect": {"mem": [[addr, words]], "crc32", "status", "fills", "free": [[addr, n]], "rows_whole", "lb", "vlb",
              "write_order"}}
  "words" is a list of 16-bit words in which {"const": v, "n": k} stands for k copies of v.
  Elaboration vectors: {"kind": "elab", "params", "expect": {"elaborates", "caps"}}.
Actions: push (cmd_* fields, optional "repeat"), mmio_w, mmio_r (expect, mask), text_light, dbuf_cpu, view_en,
flip_req, vblank, fill, wait_idle, fence, step (n = engine work units of the model), reset, cpu_reset,
mem (ready = p0_available & sdram_init_complete), late_lines, tick_sys, expect (status checkpoint).

Usage: python3 model/gen_vectors.py [--seed N] [--out DIR]
"""
import argparse
import json
import os
import random
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import talos_v2_model as T  # noqa: E402

GEN_NAME = "talos-g1-cold-b/gen_vectors.py"
GEN_VERSION = "1.0.0"
DEFAULT_SEED = 20261211

TAU = dict(T.NAMED_SETS["TAU"])
GALLERY = dict(T.NAMED_SETS["GALLERY"])
ALLD = {}
B1 = T.BUF1
OP = {"RUN": 0, "RECT": 1, "CHAR": 2, "COPY": 3, "BLIT": 4, "BAR": 5, "SBLIT": 6, "CBLIT": 7, "RRECT": 8,
      "FENCE": 9, "CORNERS": 10, "DSBLIT": 11, "ESC": 15}
EXTREMES = [0x0000, 0xFFFF, 0xF800, 0x07E0, 0x001F, 0x0821, 0xF7DE, 0x8410, 0x7BEF]
MY_CORNERS = [0, 0, 1, 1, 2, 2, 3, 3, 4, 5, 5, 6, 7, 7, 8, 9]          # an invented monotone table (Helios' not here)


class Gen:
    def __init__(self, seed):
        self.seed = seed
        self.rng = random.Random(seed)
        self.sets = {}

    # -------------------------------------------------------------------------------------------- helpers
    def words(self, n):
        return [self.rng.randrange(65536) for _ in range(n)]

    def palette(self):
        return self.words(256)

    def font_image(self):
        img = [self.rng.getrandbits(32) for _ in range(T.FONT_WORDS)]
        g = 0x41 - 0x20                                        # glyph 'A': a coverage ramp, pixel p = coverage p
        for r in range(16):
            lo = sum(((p + r) & 15) << (4 * p) for p in range(8))
            hi = sum(((p + 8 + r) & 15) << (4 * p) for p in range(8))
            img[32 * g + 2 * r], img[32 * g + 2 * r + 1] = lo, hi
        g = 0x35 - 0x20                                        # glyph '5': coverage 5 everywhere (C-CHAR-4)
        for k in range(32):
            img[32 * g + k] = 0x55555555
        return img

    def rect_region(self, a, w, h, vals=None):
        """init regions for a w x h block at frame address a (pitch 512)."""
        out = []
        for y in range(h):
            out.append([a + 512 * y, vals[y * w:(y + 1) * w] if vals else self.words(w)])
        return out

    def add(self, set_, vid, rules, actions, params=TAU, init=None, clut=None, font=None, font_rom=None,
            corners=None, check=(), free=(), allowed=None, rows_whole=None, status_free=(), check_lb=False,
            check_vlb=False, check_write_order=False, requirement=None, decode_bits=None, note="",
            fills_merge=False, fills_free=False):
        v = {"set": set_, "id": "%s/%s" % (set_, vid), "rules": sorted(set(rules)),
             "generator": {"name": GEN_NAME, "version": GEN_VERSION, "seed": self.seed},
             "params": dict(params), "init": {"pattern": "(k * 0x9E37 + 0x1234) mod 2^16", "regions": init or []},
             "clut": clut if clut is not None else self.palette(),
             "corners": corners if corners is not None else list(MY_CORNERS), "actions": actions}
        if decode_bits:
            v["decode_bits"] = decode_bits
        if font is not None:
            v["font"] = {"regions": [[0, font]]}
        if font_rom is not None:
            v["font_rom"] = {"regions": [[0, font_rom]]}
        if check:
            v["check"] = [list(c) for c in check]
        if allowed is not None:
            v["allowed"] = [list(c) for c in allowed]
        if check_lb:
            v["check_lb"] = True
        if check_vlb:
            v["check_vlb"] = True
        if check_write_order:
            v["check_write_order"] = True
        if requirement:
            v["requirement"] = requirement
        if note:
            v["note"] = note
        v["expect"] = {"free": [list(f) for f in free]} if free else {}
        stepped = False
        for a in actions:                                  # checkpoints after a model "step" are model timing
            stepped = stepped or a["a"] == "step"
            if stepped and a["a"] in ("expect", "mmio_r"):
                a["timing"] = "model-step"
        if fills_merge or fills_free:
            status_free = tuple(status_free) + ("fill_done_count",)
        if fills_free:
            status_free = tuple(status_free) + ("fill_seen", "fill_done_line")
        obs, errs, m = T.run_vector(v, fill=True)
        assert not errs, (v["id"], errs)
        assert not obs["violations"], (v["id"], obs["violations"])
        exp = {"mem": obs["mem"], "crc32": None if (free or rows_whole) else obs["crc32"],
               "status": {k: s for k, s in obs["status"].items() if k not in status_free},
               "fills": obs["fills"]}
        if free:
            exp["free"] = [list(f) for f in free]
        if fills_merge:
            exp["fills_merge_repeats"] = True
        if fills_free:
            del exp["fills"]
        if rows_whole:
            exp["rows_whole"] = rows_whole
        for k in ("lb", "vlb", "write_order"):
            if k in obs:
                exp[k] = obs[k]
        v["expect"] = exp
        self.sets.setdefault(set_, []).append(v)
        return v

    def elab(self, vid, rules, params, decode_bits=None, note=""):
        v = {"set": "V-CAP", "id": "V-CAP/" + vid, "kind": "elab", "rules": sorted(set(rules)),
             "generator": {"name": GEN_NAME, "version": GEN_VERSION, "seed": self.seed}, "params": params}
        if decode_bits:
            v["decode_bits"] = decode_bits
        if note:
            v["note"] = note
        obs, _, _ = T.run_vector(v)
        v["expect"] = {"elaborates": obs["elaborates"]}
        if obs["elaborates"]:
            v["expect"]["caps"] = obs["caps"]
        self.sets.setdefault("V-CAP", []).append(v)


def dw(n, k):
    """Deterministic words that do not draw from the generator's random stream (keeps older vectors stable)."""
    return [(i * 37 + k * 1009 + 5) & 0xFFFF for i in range(n)]


def P(op, **kw):
    d = {"a": "push", "op": OP[op] if isinstance(op, str) else op}
    d.update(kw)
    return d


def sticky(src_base=None, src_stride=None, dst_base=None, dst_stride=None, key=None, blend=None, reindex=None):
    """BLT_IDX/BLT_DATA writes for the given fields (each preceded by its selector)."""
    acts = []
    for f, v in ((0, src_base), (1, src_stride), (2, dst_base), (3, dst_stride), (4, key), (5, blend), (6, reindex)):
        if v is not None:
            acts += [{"a": "mmio_w", "off": T.R_BLT_IDX, "val": f}, {"a": "mmio_w", "off": T.R_BLT_DATA, "val": v}]
    return acts


def key_val(en, colour):
    return (en << 16) | colour


def blend_val(en, mode, alpha):
    return en | (mode << 1) | (alpha << 8)


W = {"a": "wait_idle"}
FENCE = {"a": "fence"}


def S_of(src):
    """cmd fg/bg fields carrying a 19-bit source offset."""
    return {"fg": (src >> 16) & 7, "bg": src & 0xFFFF}


def fo_rect(a, w, h, buf=0):
    return [[(a + 512 * y) % (1 << 19) + (B1 if buf and (a + 512 * y) % (1 << 19) < T.DBUF_LIMIT else 0), w]
            for y in range(h)]


def bc_rect(base, off, stride, w, h):
    return [[(base + off + stride * y) % (1 << 25), w] for y in range(h)]


# =================================================================================================== sets
def v_cap(g):
    cfgs = {
        "all-defaults": {}, "all-off-base": dict(TAU), "corners": dict(TAU, FEAT_CORNERS=1),
        "dsblit": dict(TAU, FEAT_DSBLIT=1), "esc": dict(TAU, FEAT_ESC=1), "view": dict(TAU, VIEW_ENABLE=1),
        "view-dbl": dict(TAU, VIEW_ENABLE=1, VIEW_DBL_EN=1), "gallery": dict(GALLERY),
        "corners-dsblit": dict(TAU, FEAT_CORNERS=1, FEAT_DSBLIT=1), "tau-wide": dict(TAU, FEAT_WIDE=1),
        "tau-overlap": dict(TAU, FEAT_OVERLAP=1), "tau-wide-overlap": dict(TAU, FEAT_WIDE=1, FEAT_OVERLAP=1),
    }
    for n, p in cfgs.items():
        g.elab("caps-" + n, ["C-CAP-1"] + (["C-SOC-1"] if p.get("VIEW_ENABLE") else []), p)
    g.elab("cblit-burst-0", ["C-PAR-1"], dict(TAU, CBLIT_BURST=0))
    g.elab("cblit-burst-7", ["C-PAR-1"], dict(TAU, CBLIT_BURST=7))
    g.elab("fill512-noview", ["C-PAR-2"], dict(TAU, FILL_WORDS=512, VIEW_LINE_WORDS=1000))
    g.elab("fill512-view", ["C-PAR-2"], dict(TAU, FILL_WORDS=512, VIEW_ENABLE=1))
    g.elab("viewline-1000", ["C-PAR-2"], dict(TAU, VIEW_ENABLE=1, VIEW_LINE_WORDS=1000))
    g.elab("viewline-2000", ["C-PAR-2", "C-VIEW-6"], dict(TAU, VIEW_ENABLE=1, VIEW_LINE_WORDS=2000))
    g.elab("viewline-2400", ["C-PAR-2", "C-VIEW-6"], dict(TAU, VIEW_ENABLE=1, VIEW_LINE_WORDS=2400))
    g.elab("viewline-400", ["C-PAR-2"], dict(TAU, VIEW_ENABLE=1, VIEW_LINE_WORDS=400))
    g.elab("fill-450", ["C-PAR-2"], dict(TAU, FILL_WORDS=450))
    g.elab("dbl-without-view", ["C-PAR-2"], dict(TAU, VIEW_DBL_EN=1))
    bad = list(T.TEXT_W_DARK_V02)
    bad[7] = 17
    g.elab("dark-weight-17", ["C-PAR-3"], dict(TAU, TEXT_W_DARK=bad))
    bad2 = list(T.TEXT_W_LIGHT_V02)
    bad2[15] = 31
    g.elab("light-weight-31", ["C-PAR-3"], dict(TAU, TEXT_W_LIGHT=bad2))
    g.elab("weights-16-ok", ["C-PAR-3"], dict(TAU, TEXT_W_DARK=[16] * 16, TEXT_W_LIGHT=[0] * 16))
    g.elab("view-40mhz-not-engine", ["C-SOC-1"], dict(GALLERY),
           note="the engine elaborates with VIEW_ENABLE = 1 whatever the SoC video build; the check is the SoC's")
    # status reads of the capability bits
    for n, p, dec in (("tau", TAU, None), ("gallery", GALLERY, 10), ("wide-overlap-esc", dict(TAU, FEAT_WIDE=1,
                      FEAT_OVERLAP=1, FEAT_ESC=1), None)):
        g.add("V-CAP", "status-read-" + n, ["C-CAP-1"], [{"a": "mmio_r", "off": T.R_GFX_STATUS}], params=p,
              decode_bits=dec)
    # C-PAR-1 behaviour: CBLIT_BURST has no effect (two vectors, identical expected results)
    for b in (0, 1):
        src, dst = 512 * 400, 512 * 20 + 8
        g.rng.seed(g.seed + 11)
        g.add("V-CAP", "cblit-burst-%d-same" % b, ["C-PAR-1"], sticky(reindex=3) + [
            P("CBLIT", addr=dst, w=100, h=6, **S_of(src)), W], params=dict(TAU, CBLIT_BURST=b),
            init=g.rect_region(src, 100, 6), clut=g.palette())


def v_if(g):
    R = T
    a = 512 * 30 + 40
    g.add("V-IF", "rect-via-mmio", ["C-IF-1", "C-MEM-1"], [
        {"a": "mmio_w", "off": R.R_FB_ADDR, "val": a}, {"a": "mmio_w", "off": R.R_FB_SIZE, "val": 9 | (4 << 9)},
        {"a": "mmio_w", "off": R.R_FB_COLOR, "val": 0x1234 | (0xABCD << 16)},
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 0x0001}, W, {"a": "mmio_r", "off": R.R_FB_GO, "expect": 2}])
    g.add("V-IF", "fence-0x4001", ["C-IF-1", "C-FENCE-1"], [
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 0x4001}, W, {"a": "mmio_r", "off": R.R_GFX_FENCE, "expect": 1}])
    font = g.font_image()
    acts = [{"a": "mmio_w", "off": R.R_FB_ADDR, "val": 512 * 10 + 10},
            {"a": "mmio_w", "off": R.R_FB_COLOR, "val": 0xFFFF | (0x0000 << 16)}]
    for i, (code, sx, sy) in enumerate(((0x41, 0, 0), (0xC9, 1, 2), (0x35, 2, 1), (0x7E, 3, 0))):
        acts += [{"a": "mmio_w", "off": R.R_FB_ADDR, "val": 512 * 10 + 10 + 60 * i},
                 {"a": "mmio_w", "off": R.R_FB_GO,
                  "val": 2 | ((code & 127) << 3) | (sx << 10) | (sy << 12) | ((code >> 7) << 15)}]
    g.add("V-IF", "char-fields-via-mmio", ["C-IF-1", "C-CHAR-1", "C-CHAR-6"], acts + [W], font=font)
    lit = 300
    g.add("V-IF", "bar-lit-bits-via-mmio", ["C-IF-1", "C-BAR-1"], [
        {"a": "mmio_w", "off": R.R_FB_ADDR, "val": 512 * 2 + 3}, {"a": "mmio_w", "off": R.R_FB_SIZE, "val": 4 | (400 << 9)},
        {"a": "mmio_w", "off": R.R_FB_COLOR, "val": 0x07E0 | (0x001F << 16)},
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 5 | ((lit & 127) << 3) | ((lit >> 7) << 15)}, W])
    corners = [0, 0, 1, 3] + [0] * 12
    g.add("V-IF", "corners-0x4002", ["C-IF-1", "C-CORN-1"], [
        {"a": "mmio_w", "off": R.R_FB_ADDR, "val": 512 * 50 + 50}, {"a": "mmio_w", "off": R.R_FB_SIZE, "val": 20 | (9 << 9)},
        {"a": "mmio_w", "off": R.R_FB_COLOR, "val": 0x1111 | (0x2222 << 16)},
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 0x4002 | (3 << 3)}, W], params=GALLERY, decode_bits=10,
        corners=corners)
    src = 512 * 500
    g.add("V-IF", "dsblit-0x4003", ["C-IF-1", "C-DSB-1"], [
        {"a": "mmio_w", "off": R.R_FB_ADDR, "val": 512 * 40 + 8}, {"a": "mmio_w", "off": R.R_FB_SIZE, "val": 96 | (12 << 9)},
        {"a": "mmio_w", "off": R.R_FB_COLOR, "val": (src >> 16) | ((src & 0xFFFF) << 16)},
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 0x4003 | (1 << 10) | (0 << 12)}, W], params=GALLERY,
        decode_bits=10, init=g.rect_region(src, 98, 14))
    g.add("V-IF", "esc-0x4007-subops", ["C-IF-1", "C-ESC-1"], [
        {"a": "mmio_w", "off": R.R_FB_ADDR, "val": 512 * 5}, {"a": "mmio_w", "off": R.R_FB_SIZE, "val": 10 | (10 << 9)},
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 0x4007 | (1 << 17)},
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 0x4007 | (63 << 17)}, W,
        {"a": "mmio_r", "off": R.R_GFX_STATUS, "mask": 0x1FFFF}], params=dict(TAU, FEAT_ESC=1))
    # bit 23 = cmd_rev, bits 31:24 ignored
    src, dst = 512 * 600, 512 * 603
    acts = sticky() + [
        {"a": "mmio_w", "off": R.R_FB_ADDR, "val": dst}, {"a": "mmio_w", "off": R.R_FB_SIZE, "val": 50 | (8 << 9)},
        {"a": "mmio_w", "off": R.R_FB_COLOR, "val": (src >> 16) | ((src & 0xFFFF) << 16)},
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 0xFF800004}, W]
    g.add("V-IF", "go-bit23-rev-bits31-24-ignored", ["C-IF-6", "C-REV-2"], acts, init=g.rect_region(src, 50, 11),
          check_write_order=True)
    g.add("V-IF", "go-bit23-clear", ["C-IF-6", "C-REV-1"], acts[:-2] + [
        {"a": "mmio_w", "off": R.R_FB_GO, "val": 0x00000004}, W], init=g.rect_region(src, 50, 11),
        check_write_order=True)
    # FB_GO read, FB_STALL, CPU reset of the command registers
    g.add("V-IF", "go-read-stall-cpu-reset", ["C-IF-1", "C-RST-5", "C-Q-2"], [
        {"a": "mem", "ready": 0}, P("RUN", addr=0, w=1, repeat=255), {"a": "mmio_r", "off": R.R_FB_GO, "expect": 1},
        {"a": "tick_sys", "n": 7}, {"a": "mmio_r", "off": R.R_FB_STALL, "expect": 7}, {"a": "cpu_reset"},
        {"a": "mmio_r", "off": R.R_FB_STALL, "expect": 0}, {"a": "mmio_r", "off": R.R_GFX_STATUS, "mask": 0x101FF},
        {"a": "mem", "ready": 1}, W, {"a": "mmio_w", "off": R.R_FB_GO, "val": 1}, W])
    # viewer block: present with VIEW (10-bit decode), reads 0 without it; 9-bit alias of 0x254 onto FB_GO
    g.add("V-IF", "viewer-block-gallery", ["C-IF-5"], [
        {"a": "mmio_r", "off": R.R_VIEW_STRIDE, "expect": 1200},
        {"a": "mmio_w", "off": R.R_VIEW_BASE, "val": 0xFFFFFFFF}, {"a": "mmio_r", "off": R.R_VIEW_BASE},
        {"a": "mmio_w", "off": R.R_VIEW_STRIDE, "val": 0x12345678}, {"a": "mmio_r", "off": R.R_VIEW_STRIDE},
        {"a": "mmio_w", "off": R.R_VIEW_CTRL, "val": 3}, {"a": "mmio_r", "off": R.R_VIEW_CTRL},
        {"a": "mmio_r", "off": R.R_VIEW_CAPS, "mask": 0x8000000C},
        {"a": "mmio_r", "off": R.R_GFX_STATUS, "mask": 1 << 20}], params=GALLERY, decode_bits=10)
    g.add("V-IF", "viewer-block-absent", ["C-IF-5"], [
        {"a": "mmio_w", "off": R.R_VIEW_BASE, "val": 0x1234}] + [
        {"a": "mmio_r", "off": o, "expect": 0} for o in (0x280, 0x284, 0x288, 0x28C, 0x290)] + [
        {"a": "mmio_r", "off": R.R_GFX_STATUS, "mask": 1 << 20, "expect": 0}], params=dict(TAU), decode_bits=10)
    g.add("V-IF", "nine-bit-alias", ["C-IF-5", "C-IF-1"], [
        {"a": "mmio_w", "off": 0x248, "val": 512 * 7 + 7}, {"a": "mmio_w", "off": 0x24C, "val": 5 | (2 << 9)},
        {"a": "mmio_w", "off": 0x250, "val": 0xBEEF}, {"a": "mmio_w", "off": 0x254, "val": 1}, W,
        {"a": "mmio_r", "off": 0x288, "expect": 0}], params=TAU)


def v_reg(g):
    R = T
    src = 512 * 700
    # selector sequence 0..6 then back to 0; selector 7 writes REINDEX then returns to 0
    acts = [{"a": "mmio_w", "off": R.R_BLT_IDX, "val": 0}]
    for v in (src - 5, 512, 100, 512, key_val(0, 0), blend_val(0, 0, 0), 7):
        acts.append({"a": "mmio_w", "off": R.R_BLT_DATA, "val": v})
    acts.append({"a": "mmio_w", "off": R.R_BLT_DATA, "val": src})        # back at field 0: SRC_BASE
    acts.append(P("CBLIT", addr=512 * 3, w=40, h=3, bg=0, fg=0))
    acts += [W, {"a": "mmio_w", "off": R.R_BLT_IDX, "val": 7}, {"a": "mmio_w", "off": R.R_BLT_DATA, "val": 200},
             {"a": "mmio_w", "off": R.R_BLT_DATA, "val": src + 512}, P("CBLIT", addr=512 * 8, w=40, h=3), W]
    g.add("V-REG", "blt-selector-sequence-and-7", ["C-REG-1", "C-CBLIT-2"], acts, init=g.rect_region(src, 40, 5))
    # 4,097 font loads: wraps modulo 4,096; index above 6,111 goes to 0
    acts = [{"a": "mmio_w", "off": R.R_FONT_IDX, "val": 7000}, {"a": "mmio_r", "off": R.R_FONT_IDX, "expect": 0},
            {"a": "mmio_w", "off": R.R_FONT_IDX, "val": 6110}, {"a": "mmio_r", "off": R.R_FONT_IDX, "expect": 6110},
            {"a": "mmio_w", "off": R.R_FONT_CTRL, "val": 1}, {"a": "mmio_r", "off": R.R_FONT_IDX, "expect": 0}]
    for _ in range(4097):
        acts += [{"a": "mmio_w", "off": R.R_FONT_IDX, "val": 6111}, {"a": "mmio_w", "off": R.R_FONT_DATA, "val": 0}]
    acts += [{"a": "mmio_r", "off": R.R_FONT_CTRL}, {"a": "mmio_r", "off": R.R_FONT_IDX, "expect": 0}]
    g.add("V-REG", "font-loads-4097", ["C-REG-2"], acts)
    g.add("V-REG", "font-ctrl-absent", ["C-REG-2"], [{"a": "mmio_r", "off": R.R_FONT_CTRL, "expect": 0}],
          params=dict(TAU, FONT_RAM_ENABLE=0))
    # DBUF_CPU without DBUF_ENABLE: reads 0, engine ignores it
    g.add("V-REG", "dbuf-cpu-without-dbuf", ["C-REG-3"], [
        {"a": "mmio_w", "off": R.R_DBUF_CPU, "val": 1}, {"a": "mmio_r", "off": R.R_DBUF_CPU, "expect": 0},
        {"a": "mmio_r", "off": R.R_DBUF_DISP, "expect": 0}, P("RECT", addr=512 * 100, w=10, h=3, fg=0x5555), W],
        params=dict(TAU, DBUF_ENABLE=0))
    # TEXT_MODE read
    g.add("V-REG", "text-mode-read", ["C-ORD-4"], [
        {"a": "mmio_r", "off": R.R_TEXT_MODE, "expect": 1 << 31}, {"a": "mmio_w", "off": R.R_TEXT_MODE, "val": 3},
        {"a": "mmio_r", "off": R.R_TEXT_MODE, "expect": (1 << 31) | 1}])
    # sticky and memories kept over both resets
    pal = g.palette()
    acts = sticky(src_base=src, dst_base=512 * 2, reindex=17) + [
        {"a": "mmio_w", "off": R.R_CLUT_IDX, "val": 254}, {"a": "mmio_w", "off": R.R_CLUT_DATA, "val": 0xAAAA},
        {"a": "mmio_w", "off": R.R_CLUT_DATA, "val": 0xBBBB}, {"a": "mmio_w", "off": R.R_CLUT_DATA, "val": 0xCCCC},
        {"a": "mmio_w", "off": R.R_RC_IDX, "val": 15}, {"a": "mmio_w", "off": R.R_RC_DATA, "val": 4},
        {"a": "mmio_w", "off": R.R_RC_DATA, "val": 31},
        {"a": "reset"}, {"a": "cpu_reset"}, P("CBLIT", addr=0, w=60, h=4), P("RRECT", addr=512 * 20, w=30, h=20,
                                                                             glyph=15, fg=0x1111, bg=0x2222), W]
    g.add("V-REG", "kept-across-both-resets", ["C-RST-3", "C-RST-5"], acts, init=g.rect_region(src, 60, 4), clut=pal)
    # fence-then-change applies to later pushes (CLUT, sticky, text mode, DBUF_CPU, corner table, font)
    font = g.font_image()
    acts = sticky(src_base=src, dst_base=0) + [
        P("CBLIT", addr=512 * 3, w=20, h=2), FENCE, {"a": "mmio_w", "off": R.R_CLUT_IDX, "val": 0},
        ] + [{"a": "mmio_w", "off": R.R_CLUT_DATA, "val": (i * 0x0101) & 0xFFFF} for i in range(256)] + [
        P("CBLIT", addr=512 * 6, w=20, h=2), FENCE] + sticky(reindex=99) + [P("CBLIT", addr=512 * 9, w=20, h=2), W,
        P("CHAR", addr=512 * 12, glyph=0x41, fg=0xFFFF, bg=0), FENCE, {"a": "mmio_w", "off": R.R_TEXT_MODE, "val": 1},
        P("CHAR", addr=512 * 12 + 20, glyph=0x41, fg=0x0000, bg=0xFFFF), FENCE,
        {"a": "mmio_w", "off": R.R_DBUF_CPU, "val": 1}, P("RECT", addr=512 * 40, w=8, h=2, fg=0x7777), FENCE,
        {"a": "mmio_w", "off": R.R_DBUF_CPU, "val": 0},
        P("RRECT", addr=512 * 50, w=20, h=10, glyph=3, fg=1, bg=2), FENCE,
        {"a": "mmio_w", "off": R.R_RC_IDX, "val": 1}, {"a": "mmio_w", "off": R.R_RC_DATA, "val": 6},
        P("RRECT", addr=512 * 50 + 30, w=20, h=10, glyph=3, fg=1, bg=2), FENCE,
        {"a": "mmio_w", "off": R.R_FONT_IDX, "val": 32 * 33}] + [
        {"a": "mmio_w", "off": R.R_FONT_DATA, "val": 0xF0F0F0F0} for _ in range(32)] + [
        P("CHAR", addr=512 * 70, glyph=0x41, fg=0xFFFF, bg=0), W]
    g.add("V-REG", "fence-then-change", ["C-ORD-4", "C-FONT-1"], acts, init=g.rect_region(src, 20, 2), font=font)
    # C-ORD-5: a change before a queued command retires: result FREE (retires, stays in its rectangle)
    dst = 512 * 80
    acts = sticky(src_base=src, dst_base=0) + [
        {"a": "mem", "ready": 0}, P("CBLIT", addr=dst, w=30, h=4), {"a": "mmio_w", "off": R.R_CLUT_IDX, "val": 0},
        {"a": "mmio_w", "off": R.R_CLUT_DATA, "val": 0x1234}, {"a": "mem", "ready": 1}, W]
    g.add("V-REG", "change-before-retire-free", ["C-ORD-5"], acts, init=g.rect_region(src, 30, 4),
          free=fo_rect(dst, 30, 4), allowed=fo_rect(dst, 30, 4), check=[[dst - 512, 600], [dst + 512 * 4, 600]])


def v_stat(g):
    R = T
    # 300 pushes into an unavailable memory: 255 kept, 45 dropped
    acts = [{"a": "mem", "ready": 0}]
    for i in range(300):
        acts.append(P("RUN", addr=512 * (i // 100) + (i % 100), w=1, fg=i))
    acts += [{"a": "expect", "status": {"free": 0, "full": 1, "ovf": 0, "idle": 0}},
             {"a": "mmio_r", "off": R.R_FB_GO}, {"a": "mmio_r", "off": R.R_GFX_COUNTS},
             {"a": "mmio_r", "off": R.R_GFX_STATUS, "mask": 0x101FF}, {"a": "mem", "ready": 1}, W,
             {"a": "mmio_r", "off": R.R_GFX_STATUS, "mask": 0x101FF}]
    g.add("V-STAT", "300-into-unavailable", ["C-Q-2", "C-Q-3", "C-FENCE-1", "C-RET-1"], acts)
    acts = [P("RECT", addr=512 * 200, w=50, h=2, fg=0xAAAA), {"a": "step", "n": 1}, {"a": "mem", "ready": 0}]
    for i in range(299):
        acts.append(P("RUN", addr=512 * (i // 100) + (i % 100), w=1, fg=i))
    acts += [{"a": "expect", "status": {"free": 0, "full": 1, "ovf": 0}}, {"a": "mem", "ready": 1}, W]
    g.add("V-STAT", "one-dispatched-plus-255", ["C-Q-2", "C-Q-3"], acts)
    acts = [{"a": "mem", "ready": 0}]
    for n in (1, 9, 245):
        acts += [P("FENCE", repeat=n), {"a": "expect", "status": {"free": 0, "full": 0}},
                 {"a": "mmio_r", "off": R.R_GFX_STATUS, "mask": 0x1FF}]
    acts += [{"a": "mem", "ready": 1}, W]          # no checkpoint after a number of steps: how far a step gets is the engine's own unit (C-ORD-5 FREE, contract v0.3)
    g.add("V-STAT", "free-count", ["C-Q-4", "C-Q-2"], acts)
    acts = [{"a": "mem", "ready": 0}, P("FENCE", repeat=255), P("RUN", w=1, repeat=65600),
            {"a": "mmio_r", "off": R.R_GFX_COUNTS, "expect": 0xFFFF}, {"a": "mem", "ready": 1}, W,
            {"a": "late_lines", "v": 3}, {"a": "mmio_r", "off": R.R_GFX_COUNTS, "expect": (3 << 16) | 0xFFFF}]
    g.add("V-STAT", "overflow-saturates", ["C-Q-3"], acts)
    # push order; a later command sees an earlier one's writes; queue entry carries every field
    acts = [P("RECT", addr=512 * 10, w=30, h=10, fg=0x1111), P("RECT", addr=512 * 12 + 5, w=10, h=3, fg=0x2222),
            P("COPY", addr=512 * 30, w=30, h=10, **S_of(512 * 10)), P("RECT", addr=512 * 10, w=1, h=1, fg=0x3333), W]
    g.add("V-STAT", "push-order", ["C-Q-1", "C-RET-1"], acts)
    acts = [{"a": "mem", "ready": 0}]
    for i in range(255):
        acts.append(P("BAR", addr=(512 * (i // 50) * 12 + (i % 50) * 8) & 0x7FFFF, w=7, h=11, glyph=i & 127,
                      glyph_hi=(i >> 7) & 3, fg=(i * 0x0123) & 0xFFFF, bg=(i * 0x3210) & 0xFFFF, sx=i & 3, sy=(i >> 2) & 3,
                      subop=i & 63, rev=i & 1))
    acts += [{"a": "mem", "ready": 1}, W]
    g.add("V-STAT", "full-entry-round-trip", ["C-Q-5", "C-Q-1"], acts)
    # idle: a read after an accepted push sees 0 until retirement
    acts = [P("RECT", addr=512 * 5, w=8, h=8, fg=1), {"a": "mmio_r", "off": R.R_FB_GO, "mask": 2, "expect": 0},
            {"a": "mmio_r", "off": R.R_GFX_STATUS, "mask": 1 << 16, "expect": 0}, {"a": "step", "n": 3},
            {"a": "expect", "status": {"idle": 0}}, W, {"a": "mmio_r", "off": R.R_FB_GO, "mask": 2, "expect": 2},
            {"a": "mem", "ready": 0}, P("FENCE"), {"a": "step", "n": 10}, {"a": "expect", "status": {"idle": 0}},
            {"a": "mem", "ready": 1}, W, {"a": "expect", "status": {"idle": 1, "fence": 1}}]
    g.add("V-STAT", "idle-definition", ["C-IDLE-1", "C-RET-1"], acts)
    for n, acts in (("fence-on-idle", [P("FENCE"), W]), ("rect1x1-on-idle", [P("RECT", addr=0, w=1, h=1, fg=9), W])):
        g.add("V-STAT", "latency-" + n, ["C-IDLE-2"], acts,
              requirement={"fence_in_gfx_fence_max_clk_sys": 12, "idle_after_rect_1x1_max_clk_sys": 20,
                           "fence_dispatch_to_retire_max_clk_sdram": 4,
                           "note": "timing only; this transaction model checks the result, the bench the cycles"})


def v_mem(g):
    src = 512 * 520 + 1000
    acts = sticky(src_base=0, dst_base=0, src_stride=512, dst_stride=512, key=0, blend=0) + [
        P("RECT", addr=512 * 3, w=511, h=1, fg=0x1357), P("BLIT", addr=512 * 6, w=127, h=3, **S_of(src)),
        P("CHAR", addr=512 * 20, glyph=0x41, fg=0xFFFF, bg=0), W]
    g.add("V-MEM", "request-kinds", ["C-MEM-1", "C-MEM-3", "C-MEM-4", "C-MEM-5"], acts,
          init=g.rect_region(src, 127, 3), font=g.font_image())
    acts = [P("RECT", addr=512 * 40, w=100, h=20, fg=0x4444), {"a": "step", "n": 5}, {"a": "mem", "ready": 0},
            {"a": "step", "n": 50}, {"a": "expect", "status": {"idle": 0}}, {"a": "mem", "ready": 1}, W]
    g.add("V-MEM", "memory-unavailable-mid-command", ["C-MEM-2"], acts)
    # a row crossing a 1,024-word page (page-crossing requests allowed)
    acts = sticky(src_base=0, dst_base=0) + [P("BLIT", addr=1024 * 300 - 60, w=127, h=2, **S_of(1024 * 400 - 30)), W]
    g.add("V-MEM", "page-crossing", ["C-MEM-6"], acts, init=g.rect_region(1024 * 400 - 30, 127, 2))
    acts = [{"a": "fill", "line": 7}, P("RECT", addr=512 * 400, w=200, h=4, fg=0x2), {"a": "step", "n": 2},
            {"a": "fill", "line": 8}, W]
    g.add("V-MEM", "fill-marking", ["C-MEM-7", "C-FILL-1"], acts, check_lb=True)
    acts = [P("RECT", addr=512 * 33, w=64, h=2, fg=0xCAFE), FENCE,
            {"a": "expect", "status": {"idle": 1, "fence": 1}}]
    g.add("V-MEM", "write-complete-before-fence", ["C-MEM-8", "C-FENCE-1"], acts)
    g.add("V-MEM", "fill-512-words", ["C-MEM-5", "C-FILL-1"], [{"a": "fill", "line": 3}, {"a": "fill", "line": 4}, W],
          params=dict(TAU, FILL_WORDS=512), check_lb=True)


def v_rect(g):
    ws, hs = (0, 1, 2, 127, 128, 400, 511), (0, 1, 2, 16, 359, 360, 511)
    for w in ws:
        for h in hs:
            if w * h > 70000:
                continue
            g.add("V-RECT", "w%d-h%d" % (w, h), ["C-RECT-1", "C-GEN-1"] if 0 in (w, h) else ["C-RECT-1"],
                  [P("RECT", addr=512 * 2 + 1, w=w, h=h, fg=0x8001 + w + h), W], allowed=fo_rect(512 * 2 + 1, w, h))
    g.add("V-RECT", "w511-h511", ["C-RECT-1", "C-MAP-1"], [P("RECT", addr=0, w=511, h=511, fg=0x0F0F), W])
    g.add("V-RECT", "w400-h360-buf1", ["C-RECT-1", "C-DBUF-1"], [{"a": "dbuf_cpu", "v": 1},
          P("RECT", addr=0, w=400, h=360, fg=0x3C3C), W])
    g.add("V-RECT", "row-end-512", ["C-RECT-1", "C-MAP-1"], [P("RECT", addr=512 * 5 + 100, w=412, h=3, fg=7), W],
          check=[[512 * 6, 1]])
    g.add("V-RECT", "stash-rows-and-columns", ["C-MAP-1", "C-RECT-1"], [
        P("RECT", addr=512 * 700 + 3, w=100, h=4, fg=0xE0E0), P("RECT", addr=512 * 10 + 400, w=112, h=5, fg=0x0E0E),
        P("COPY", addr=512 * 20, w=100, h=4, **S_of(512 * 700 + 3)), W])
    for buf in (0, 1):
        g.add("V-RECT", "straddle-359-360-buf%d" % buf, ["C-RECT-1", "C-DBUF-1"], [
            {"a": "dbuf_cpu", "v": buf}, P("RECT", addr=512 * 355 + 10, w=20, h=10, fg=0x5A5A), W], params=TAU)
    a_last = (1 << 19) - 512 * 1 - 10
    g.add("V-RECT", "last-legal-before-2^19", ["C-GEN-3", "C-RECT-1"], [P("RECT", addr=a_last, w=10, h=2, fg=1), W],
          check=[[a_last - 2, 14], [(1 << 19) - 12, 14]])
    al = [[((a_last + 1 + 512 * y + x) % (1 << 19)), 1] for y in range(2) for x in range(10)]
    g.add("V-RECT", "one-past-2^19-ood", ["C-GEN-3", "C-GEN-2"], [P("RECT", addr=a_last + 1, w=10, h=2, fg=1), W],
          allowed=al, free=al)
    for n, h in (("run-h5", 5), ("run-h0", 0)):
        g.add("V-RECT", n, ["C-RUN-1"], [P("RUN", addr=512 * 4 + 4, w=100, h=h, fg=0x6060), W])
    g.add("V-RECT", "run-w0", ["C-RUN-1", "C-GEN-1"], [P("RUN", addr=512 * 4 + 4, w=0, h=3, fg=0x6060), W])
    # zero extents for every class: no access, retires
    src = 512 * 600
    z = sticky(src_base=0, dst_base=0) + [
        P("BAR", addr=10, w=0, h=10, glyph=5), P("BAR", addr=10, w=10, h=0, glyph=5),
        P("COPY", addr=10, w=0, h=5, **S_of(src)), P("BLIT", addr=10, w=5, h=0, **S_of(src)),
        P("CBLIT", addr=10, w=0, h=5, **S_of(src)), P("SBLIT", addr=10, w=0, h=5, sx=3, sy=3, **S_of(src)),
        P("RRECT", addr=10, w=0, h=5, glyph=3), P("RECT", addr=10, w=5, h=0), W]
    g.add("V-RECT", "zero-every-class", ["C-GEN-1"], z)
    g.add("V-RECT", "zero-gallery-classes", ["C-GEN-1"], sticky(src_base=0, dst_base=0) + [
        P("DSBLIT", addr=10, w=1, h=8, sx=0, sy=0, **S_of(src)), P("CORNERS", addr=10, w=0, h=5, glyph=3),
        P("CORNERS", addr=10, w=5, h=5, glyph=0), W], params=GALLERY, decode_bits=10)


def v_bar(g):
    for h in (1, 10, 200, 511):
        acts, allowed = [], []
        for i, lit in enumerate(sorted(set((0, 1, max(0, h - 1), h, h + 1, 127, 128, 511)))):
            a = 512 * 0 + 9 * i + 1 if h < 400 else 9 * i + 1
            acts.append(P("BAR", addr=a, w=8, h=h, glyph=lit & 127, glyph_hi=lit >> 7, fg=0xF800 + i, bg=0x001F))
            allowed += fo_rect(a, 8, h)
        acts.append(P("BAR", addr=200, w=0, h=h, glyph=3))
        acts.append(P("BAR", addr=300, w=1, h=h, glyph=h // 2, fg=1, bg=2))
        allowed += fo_rect(300, 1, h)
        acts.append(W)
        g.add("V-BAR", "h%d" % h, ["C-BAR-1"], acts, allowed=allowed)
    g.add("V-BAR", "w511", ["C-BAR-1"], [P("BAR", addr=512 * 3, w=511, h=7, glyph=3, fg=5, bg=6), W])


def v_char(g):
    font = g.font_image()
    rom = [g.rng.getrandbits(32) for _ in range(T.FONT_ROM_WORDS)]
    for light in (0, 1):
        acts = [{"a": "text_light", "v": light}]
        for c in range(256):
            acts.append(P("CHAR", addr=(c % 16) * 16 + (c // 16) * 16 * 512, glyph=c & 127, glyph_hi=c >> 7,
                          fg=0xFFFF if not light else 0x0000, bg=0x0000 if not light else 0xFFFF, w=3, h=9))
        acts.append(W)
        g.add("V-CHAR", "ram-all-codes-%s" % ("light" if light else "dark"),
              ["C-CHAR-1", "C-CHAR-2", "C-CHAR-3", "C-FONT-1"] + (["C-CHAR-7"] if light else ["C-CHAR-4"]), acts,
              font=font)
    acts = [P("CHAR", addr=(c % 16) * 16 + (c // 16) * 16 * 512, glyph=c, glyph_hi=1, fg=0x07E0, bg=0xF81F)
            for c in range(128)] + [W]
    g.add("V-CHAR", "rom-all-codes", ["C-CHAR-1", "C-CHAR-2", "C-CHAR-3", "C-FONT-1"], acts,
          params=dict(TAU, FONT_RAM_ENABLE=0), font_rom=rom)
    codes = [0x20, 0x35, 0x41, 0x5A, 0x7E, 0x7F, 0xA0, 0xC9, 0xFF, 0x10]
    for sy in range(4):
        acts = []
        for sx in range(4):
            for k, c in enumerate(codes):
                acts.append(P("CHAR", addr=512 * 48 * sx + 48 * k, glyph=c & 127, glyph_hi=c >> 7, sx=sx, sy=sy,
                              fg=0xFFDF, bg=0x18E3))
        acts.append(W)
        g.add("V-CHAR", "scales-sy%d" % sy, ["C-CHAR-6", "C-CHAR-2", "C-CHAR-3"], acts, font=font)
    pairs = [(0x0000, 0xFFFF), (0xFFFF, 0x0000), (0xF800, 0x07E0), (0x001F, 0xF800), (0x07E0, 0x0000),
             (0x8410, 0x7BEF), (0xE71C, 0x2104), (0x2945, 0xD69A)]
    for light in (0, 1):
        acts = [{"a": "text_light", "v": light}]
        for i, (fg, bg) in enumerate(pairs):
            acts.append(P("CHAR", addr=512 * 20 + 16 * i, glyph=0x41, fg=fg, bg=bg))
            acts.append(P("CHAR", addr=512 * 40 + 16 * i, glyph=0x35, fg=fg, bg=bg))
        acts.append(W)
        g.add("V-CHAR", "ramp-and-c5-%s" % ("light" if light else "dark"),
              ["C-CHAR-3", "C-CHAR-7" if light else "C-CHAR-4"], acts, font=font)
    shipped = {"TEXT_W_DARK": [0, 4, 6, 7, 8, 10, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16],
               "TEXT_W_LIGHT": [0, 1, 1, 2, 3, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 16]}
    for light in (0, 1):
        g.add("V-CHAR", "shipped-tables-class-%s" % ("light" if light else "dark"),
              ["C-CHAR-3", "C-PAR-3", "C-CHAR-7" if light else "C-CHAR-4"],
              [{"a": "text_light", "v": light}, P("CHAR", addr=512 * 20, glyph=0x41, fg=0xFFFF, bg=0),
               P("CHAR", addr=512 * 20 + 16, glyph=0x35, fg=0x0000, bg=0xFFFF), W], params=dict(TAU, **shipped),
              font=font, note="parameter override with the shipped tables: the classified-differential reference")
    for buf in (0, 1):
        g.add("V-CHAR", "rows-top-down-straddle-buf%d" % buf, ["C-CHAR-5", "C-DBUF-1"], [
            {"a": "dbuf_cpu", "v": buf}, P("CHAR", addr=512 * 340 + 30, glyph=0x41, sx=3, sy=3, fg=0xFFFF, bg=0x0010), W],
            font=font)
    a = (1 << 19) - 512 * 10
    al = [[(a + 512 * y + x) % (1 << 19), 1] for y in range(16) for x in range(16)]
    g.add("V-CHAR", "cell-crossing-2^19-ood", ["C-GEN-3", "C-GEN-2"], [P("CHAR", addr=a, glyph=0x41, fg=1, bg=2), W],
          font=font, allowed=al, free=al)


def v_copy(g):
    for w in (1, 2, 126, 127):
        for h in (1, 7, 20):
            src = 512 * 400 + 3
            g.add("V-COPY", "w%d-h%d" % (w, h), ["C-COPY-1"], [P("COPY", addr=512 * 10 + 5, w=w, h=h, **S_of(src)), W],
                  init=g.rect_region(src, w, h))
    base = 512 * 100 + 50
    for n, d in (("left1", -1), ("right1", 1), ("right5", 5), ("up1", -512), ("down1", 512), ("down3", 1536)):
        for buf in (0, 1):
            g.add("V-COPY", "overlap-%s-buf%d" % (n, buf), ["C-COPY-1", "C-ORD-1", "C-ORD-2", "C-DBUF-1"],
                  [{"a": "dbuf_cpu", "v": buf}, P("COPY", addr=base + d, w=64, h=12, **S_of(base)), W],
                  init=g.rect_region(base - 1536, 80, 30) + g.rect_region(base - 1536 + B1, 80, 30))
    g.add("V-COPY", "src-and-dst-straddle-buf1", ["C-COPY-1", "C-DBUF-1"], [
        {"a": "dbuf_cpu", "v": 1}, P("COPY", addr=512 * 350, w=30, h=15, **S_of(512 * 355 + 100)), W],
        init=g.rect_region(512 * 355 + 100, 30, 15) + g.rect_region(512 * 355 + 100 + B1, 30, 5))


def v_blit(g):
    src_img = None
    for base in (0, 1 << 24, (1 << 25) - (1 << 16)):
        for stride in (0, 1, 511, 512, 513, 1023):
            S = 1000
            init = [[(base + S + stride * y) % (1 << 25), g.words(127)] for y in range(6)]
            acts = sticky(src_base=base, src_stride=stride, dst_base=base + 30000, dst_stride=stride if stride else 512,
                          key=0, blend=0) + [P("BLIT", addr=7, w=127, h=6, **S_of(S)), W]
            g.add("V-BLIT", "base%x-stride%d" % (base, stride), ["C-BLIT-1"], acts, init=init)
    for w in (1, 2, 126, 127):
        g.add("V-BLIT", "w%d" % w, ["C-BLIT-1", "C-BLIT-6"], sticky(src_base=512 * 500, dst_base=0) + [
            P("BLIT", addr=512 * 4, w=w, h=3), W], init=g.rect_region(512 * 500, w, 3))
    g.add("V-BLIT", "w128-ood", ["C-BLIT-6", "C-GEN-2"], sticky(src_base=512 * 500, dst_base=0) + [
        P("BLIT", addr=512 * 4, w=128, h=3), W], init=g.rect_region(512 * 500, 128, 3),
        free=fo_rect(512 * 4, 128, 3), allowed=fo_rect(512 * 4, 128, 3), check=[[512 * 3, 512], [512 * 7, 512]])
    # key: row start, row end, every word
    K = 0xF81F
    for n, pos in (("row-start", [0]), ("row-end", [99]), ("every-word", list(range(100))), ("scattered", [3, 4, 50, 98])):
        vals = []
        for y in range(4):
            row = g.words(100)
            for p in pos:
                row[p] = K
            vals += row
        g.add("V-BLIT", "key-" + n, ["C-BLIT-2", "C-BLIT-7"], sticky(src_base=512 * 500, dst_base=0, key=key_val(1, K)) + [
            P("BLIT", addr=512 * 10, w=100, h=4), W], init=g.rect_region(512 * 500, 100, 4, vals))
    g.add("V-BLIT", "key-disabled", ["C-BLIT-2"], sticky(src_base=512 * 500, dst_base=0, key=key_val(0, K)) + [
        P("BLIT", addr=512 * 10, w=20, h=2), W], init=g.rect_region(512 * 500, 20, 2, [K] * 40))
    # blend modes and alphas over channel extremes
    ext = EXTREMES
    srcv = [ext[i % 9] for i in range(81)]
    dstv = [ext[i // 9] for i in range(81)]
    for mode in range(8):
        for alpha in ((0, 1, 127, 128, 254, 255) if mode == 0 else (77,)):
            rules = ["C-BLIT-3"] if mode == 0 else ["C-BLIT-4"]
            g.add("V-BLIT", "blend-m%d-a%d" % (mode, alpha), rules, sticky(
                src_base=512 * 500, dst_base=0, blend=blend_val(1, mode, alpha), key=0) + [
                P("BLIT", addr=512 * 10, w=81, h=2), W],
                init=g.rect_region(512 * 500, 81, 2, srcv + g.words(81)) + g.rect_region(512 * 10, 81, 2, dstv + g.words(81)))
    g.add("V-BLIT", "blend-enable-without-param", ["C-BLIT-3"], sticky(
        src_base=512 * 500, dst_base=0, blend=blend_val(1, 0, 128)) + [P("BLIT", addr=512 * 10, w=81, h=1), W],
        params=dict(TAU, BLIT_BLEND_ENABLE=0), init=g.rect_region(512 * 500, 81, 1, srcv))
    vals = g.words(200)
    for i in range(0, 200, 7):
        vals[i] = K
    g.add("V-BLIT", "key-plus-blend", ["C-BLIT-5", "C-BLIT-7"], sticky(
        src_base=512 * 500, dst_base=0, key=key_val(1, K), blend=blend_val(1, 0, 100)) + [
        P("BLIT", addr=512 * 10, w=100, h=2), W], init=g.rect_region(512 * 500, 100, 2, vals))
    # overlaps: A left (one pass), B down in one command, C down in chunks bottom first
    base = 512 * 100 + 50
    img = g.rect_region(base - 1536, 80, 40)
    g.add("V-BLIT", "overlap-A-left", ["C-ORD-1", "C-BLIT-1"], sticky(src_base=0, dst_base=0, key=0, blend=0) + [
        P("BLIT", addr=base - 3, w=64, h=12, **S_of(base)), W], init=img)
    g.add("V-BLIT", "overlap-B-down-one-command", ["C-ORD-1", "C-ORD-2"], sticky(src_base=0, dst_base=0) + [
        P("BLIT", addr=base + 512 * 2, w=64, h=12, **S_of(base)), W], init=img)
    acts = sticky(src_base=0, dst_base=0)
    for k in range(5, -1, -1):
        acts.append(P("BLIT", addr=base + 512 * (2 + 2 * k), w=64, h=2, **S_of(base + 512 * 2 * k)))
    g.add("V-BLIT", "overlap-C-down-in-chunks", ["C-ORD-1"], acts + [W], init=img)
    g.add("V-BLIT", "overlap-blend-in-row", ["C-ORD-1", "C-BLIT-3"], sticky(
        src_base=0, dst_base=0, blend=blend_val(1, 0, 200)) + [P("BLIT", addr=base + 2, w=64, h=4, **S_of(base)), W],
        init=img)


def v_sblit(g):
    S0 = 512 * 600
    for sz in (1, 2, 3, 42, 43, 63, 64, 127, 128, 200):
        acts = sticky(src_base=0, dst_base=1 << 20, key=0, blend=0)
        init = g.rect_region(S0, min(sz, 511), min(sz, 60)) if sz <= 128 else g.rect_region(S0, 200, 60)
        for sel in range(4):
            acts.append(P("SBLIT", addr=512 * 130 * sel, w=sz, h=min(sz, 60), sx=sel, sy=sel, **S_of(S0)))
        acts.append(W)
        g.add("V-SBLIT", "size%d" % sz, ["C-SBLIT-1", "C-SBLIT-2", "C-SBLIT-3", "C-SBLIT-5"], acts, init=init)
    acts = sticky(src_base=0, dst_base=1 << 20)
    for sx in range(4):
        for sy in range(4):
            acts.append(P("SBLIT", addr=512 * 50 * sy + 128 * sx, w=13, h=11, sx=sx, sy=sy, **S_of(S0)))
    g.add("V-SBLIT", "selector-combos", ["C-SBLIT-1", "C-SBLIT-3"], acts + [W], init=g.rect_region(S0, 13, 11))
    g.add("V-SBLIT", "clamp-60x60-3x", ["C-SBLIT-1", "C-SBLIT-2"], sticky(src_base=0, dst_base=1 << 20) + [
        P("SBLIT", addr=0, w=60, h=60, sx=3, sy=3, **S_of(S0)), W], init=g.rect_region(S0, 60, 60),
        allowed=bc_rect(1 << 20, 0, 512, 127, 127))
    g.add("V-SBLIT", "key-blend-no-effect", ["C-SBLIT-4"], sticky(
        src_base=0, dst_base=1 << 20, key=key_val(1, 0x1111), blend=blend_val(1, 0, 10)) + [
        P("SBLIT", addr=0, w=20, h=6, sx=2, sy=2, **S_of(S0)), W],
        init=g.rect_region(S0, 20, 6, [0x1111] * 60 + g.words(60)))
    g.add("V-SBLIT", "page-cross-top-stride0", ["C-SBLIT-5", "C-SBLIT-1"], sticky(
        src_base=(1 << 25) - 1024 - 20, src_stride=0, dst_base=1 << 21) + [
        P("SBLIT", addr=0, w=40, h=5, sx=2, sy=3), W], init=[[(1 << 25) - 1024 - 20, g.words(40)]])
    g.add("V-SBLIT", "source-at-top-of-2^25", ["C-SBLIT-5"], sticky(src_base=(1 << 25) - 512 * 4, src_stride=512,
                                                                     dst_base=1 << 21) + [
        P("SBLIT", addr=0, w=512 - 1, h=4, sx=0, sy=2), W], init=[[(1 << 25) - 512 * 4, g.words(2048)]])
    g.add("V-SBLIT", "self-overlap-one-row-down", ["C-ORD-1", "C-SBLIT-1"], sticky(src_base=0, dst_base=0) + [
        P("SBLIT", addr=S0 + 512, w=30, h=10, sx=2, sy=2, **S_of(S0)), W], init=g.rect_region(S0, 60, 22))


def v_cblit(g):
    S0 = 512 * 700
    for ri in (0, 1, 200, 255):
        vals = g.words(80 * 5)
        g.add("V-CBLIT", "reindex%d" % ri, ["C-CBLIT-1", "C-CBLIT-2", "C-CBLIT-4"] if ri else ["C-CBLIT-1", "C-CBLIT-4"],
              sticky(src_base=0, dst_base=0, reindex=ri) + [P("CBLIT", addr=512 * 5, w=80, h=5, **S_of(S0)), W],
              init=g.rect_region(S0, 80, 5, vals))
    g.add("V-CBLIT", "key-blend-ignored", ["C-CBLIT-1"], sticky(
        src_base=0, dst_base=0, key=key_val(1, 0x0003), blend=blend_val(1, 1, 10)) + [
        P("CBLIT", addr=512 * 5, w=10, h=2, **S_of(S0)), W], init=g.rect_region(S0, 10, 2, [3, 0x0103] * 10))
    g.add("V-CBLIT", "no-clip-to-frame", ["C-CBLIT-3"], sticky(src_base=0, dst_base=0) + [
        P("CBLIT", addr=512 * 355 + 390, w=60, h=10, **S_of(S0)), W], init=g.rect_region(S0, 60, 10))
    g.add("V-CBLIT", "w127", ["C-CBLIT-1", "C-BLIT-6"], sticky(src_base=0, dst_base=0) + [
        P("CBLIT", addr=512 * 5, w=127, h=2, **S_of(S0)), W], init=g.rect_region(S0, 127, 2))


def v_rrect(g):
    tables = {"zero": [0] * 16, "mine": MY_CORNERS, "steep": [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15]}
    for tn, tab in tables.items():
        acts = []
        for i, r in enumerate(list(range(16)) + [16, 64, 127]):
            acts.append(P("RRECT", addr=512 * 40 * (i // 6) + 70 * (i % 6), w=40, h=32, glyph=r, fg=0x1234, bg=0x4321))
        acts.append(W)
        g.add("V-RRECT", "radii-" + tn, ["C-RRECT-1", "C-RRECT-2"], acts, corners=tab)
    g.add("V-RRECT", "domain-edges", ["C-RRECT-1"], [P("RRECT", addr=512 * 10, w=9, h=15, glyph=15, fg=1, bg=2),
                                                     P("RRECT", addr=512 * 10 + 20, w=1, h=1, glyph=1, fg=1, bg=2), W],
          corners=[0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6, 7, 8, 9])
    a = 512 * 10 + 50
    g.add("V-RRECT", "ood-r-above-h-cut-above-w", ["C-RRECT-1", "C-GEN-2"],
          [P("RRECT", addr=a, w=5, h=4, glyph=15, fg=1, bg=2), W], corners=[0] + [31] * 15,
          allowed=fo_rect(a, 5, 4), free=fo_rect(a, 5, 4), check=[[a - 512 - 2, 10], [a + 512 * 4 - 2, 10]])


def v_corn(g):
    c1 = [0, 0, 1, 3] + [0] * 12
    g.add("V-CORN", "gallery-10x6-r2", ["C-CORN-1"], [P("CORNERS", addr=512 * 20 + 20, w=10, h=6, glyph=2, bg=0xAAAA), W],
          params=GALLERY, decode_bits=10, corners=c1)
    g.add("V-CORN", "gallery-20x9-r3", ["C-CORN-1"], [P("CORNERS", addr=512 * 40 + 20, w=20, h=9, glyph=3, bg=0xBBBB), W],
          params=GALLERY, decode_bits=10, corners=c1)
    g.add("V-CORN", "queued-after-corners", ["C-CORN-1", "C-Q-1"], [
        P("CORNERS", addr=512 * 40 + 20, w=20, h=9, glyph=3, bg=0xBBBB), P("RECT", addr=512 * 40 + 20, w=2, h=1, fg=5), W],
        params=GALLERY, decode_bits=10, corners=c1)
    g.add("V-CORN", "radius-clamped-127", ["C-CORN-1"], [P("CORNERS", addr=512 * 60, w=40, h=40, glyph=127, bg=9), W],
          params=GALLERY, decode_bits=10, corners=MY_CORNERS)
    acts = []
    for i, r in enumerate(range(16)):
        acts.append(P("CORNERS", addr=512 * 40 * (i // 6) + 70 * (i % 6), w=40, h=32, glyph=r, fg=0x1234, bg=0x4321))
    g.add("V-CORN", "sweep", ["C-CORN-1"], acts + [W], params=GALLERY, decode_bits=10, corners=MY_CORNERS)
    g.add("V-CORN", "feature-off-noop", ["C-CORN-1", "C-OP-1"], [P("CORNERS", addr=512 * 60, w=40, h=40, glyph=5), W],
          params=TAU, corners=MY_CORNERS)
    for buf in (0, 1):
        g.add("V-CORN", "dbuf-buf%d" % buf, ["C-CORN-1", "C-DBUF-1"], [
            {"a": "dbuf_cpu", "v": buf}, P("CORNERS", addr=512 * 355, w=20, h=10, glyph=4, bg=0x7777), W],
            params=GALLERY, decode_bits=10, corners=MY_CORNERS)


def v_dsb(g):
    S0 = 512 * 600
    gp = GALLERY
    g.add("V-DSB", "96x12-2:3-by-3:4", ["C-DSB-1"], sticky(src_base=0, dst_base=0) + [
        P("DSBLIT", addr=512 * 10, w=96, h=12, sx=1, sy=0, **S_of(S0)), W], params=gp, decode_bits=10,
        init=g.rect_region(S0, 98, 14))
    g.add("V-DSB", "120x120-1:2", ["C-DSB-1"], sticky(src_base=0, dst_base=0) + [
        P("DSBLIT", addr=512 * 10, w=120, h=120, sx=2, sy=2, **S_of(S0)), W], params=gp, decode_bits=10,
        init=g.rect_region(S0, 122, 122))
    acts = sticky(src_base=0, dst_base=0)
    for sx in range(4):
        for sy in range(4):
            acts.append(P("DSBLIT", addr=512 * 30 * sy + 40 * sx, w=37, h=29, sx=sx, sy=sy, **S_of(S0)))
    g.add("V-DSB", "ratio-combos", ["C-DSB-1", "C-DSB-3"], acts + [W], params=gp, decode_bits=10,
          init=g.rect_region(S0, 39, 31))
    for n, (w, sx) in (("e0", (1, 0)), ("e1", (2, 2)), ("e126", (168, 0)), ("e127", (254, 2)), ("clamped", (400, 2))):
        g.add("V-DSB", "extent-" + n, ["C-DSB-1"], sticky(src_base=0, dst_base=0, src_stride=1023) + [
            P("DSBLIT", addr=512 * 50, w=w, h=4, sx=sx, sy=2, **S_of(S0)), W], params=gp, decode_bits=10,
            init=[[S0 + 1023 * y, g.words(min(w + 2, 511))] for y in range(5)])
    for stride in (512, 1023):
        g.add("V-DSB", "stride%d" % stride, ["C-DSB-1"], sticky(src_base=1 << 22, src_stride=stride, dst_base=1 << 23) + [
            P("DSBLIT", addr=0, w=60, h=30, sx=1, sy=3), W], params=gp, decode_bits=10,
            init=[[(1 << 22) + stride * y, g.words(62)] for y in range(32)])
    ext = [EXTREMES[i % 9] for i in range(60)]
    g.add("V-DSB", "key-blend-ignored-extremes", ["C-DSB-2", "C-DSB-1"], sticky(
        src_base=0, dst_base=0, key=key_val(1, 0xFFFF), blend=blend_val(1, 2, 50)) + [
        P("DSBLIT", addr=512 * 10, w=60, h=4, sx=2, sy=2, **S_of(S0)), W], params=gp, decode_bits=10,
        init=g.rect_region(S0, 60, 4, ext * 4))
    g.add("V-DSB", "self-overlap", ["C-ORD-1", "C-DSB-1"], sticky(src_base=0, dst_base=0) + [
        P("DSBLIT", addr=S0 + 512, w=60, h=20, sx=0, sy=0, **S_of(S0)), W], params=gp, decode_bits=10,
        init=g.rect_region(S0, 62, 22))
    g.add("V-DSB", "feature-off-noop", ["C-OP-1"], sticky(src_base=0, dst_base=0) + [
        P("DSBLIT", addr=512 * 10, w=60, h=20, sx=0, sy=0, **S_of(S0)), W], params=TAU)


def v_fence(g):
    S0 = 512 * 600
    acts = [P("FENCE"), W, {"a": "expect", "status": {"fence": 1}}]
    classes = [P("RUN", addr=1, w=3, fg=1), P("RECT", addr=512, w=3, h=3, fg=2), P("CHAR", addr=1024, glyph=0x41),
               P("COPY", addr=512 * 5, w=4, h=2, **S_of(S0)), P("BLIT", addr=512 * 8, w=4, h=2, **S_of(S0)),
               P("BAR", addr=512 * 11, w=2, h=4, glyph=2), P("SBLIT", addr=512 * 15, w=3, h=3, sx=2, sy=2, **S_of(S0)),
               P("CBLIT", addr=512 * 22, w=4, h=2, **S_of(S0)), P("RRECT", addr=512 * 25, w=8, h=8, glyph=3),
               P(12), P(13), P(14), P("ESC"), P("CORNERS", addr=0, w=5, h=5, glyph=2), P("DSBLIT", addr=0, w=8, h=8)]
    for c in classes:
        acts += [c, P("FENCE")]
    acts += [W, {"a": "expect", "status": {"fence": 1 + len(classes)}}]
    acts += [P("FENCE", repeat=50), W, {"a": "mmio_r", "off": T.R_GFX_FENCE}]
    acts += [{"a": "mem", "ready": 0}]
    for i in range(300):
        acts.append(P("FENCE") if i % 3 == 0 else P("RUN", addr=512 * 40 + i, w=1, fg=i))
    acts += [{"a": "mem", "ready": 1}, W, {"a": "mmio_r", "off": T.R_GFX_FENCE}, {"a": "mmio_r", "off": T.R_GFX_COUNTS}]
    g.add("V-FENCE", "storm", ["C-FENCE-1", "C-RET-1", "C-OP-1"], acts, init=g.rect_region(S0, 8, 8),
          font=g.font_image())


def v_esc(g):
    for name, p in (("off", dict(TAU)), ("on", dict(TAU, FEAT_CORNERS=1, FEAT_DSBLIT=1, FEAT_ESC=1))):
        for op in range(10, 16):
            for sub in ((0, 1, 63) if op == 15 else (0,)):
                if op in (10, 11) and name == "on":
                    continue
                g.add("V-ESC", "op%d-sub%d-%s" % (op, sub, name), ["C-ESC-1", "C-OP-1"] if op == 15 else ["C-OP-1"],
                      [P(op, addr=512 * 3, w=50, h=10, fg=0xFFFF, bg=0x1234, glyph=5, subop=sub), W,
                       {"a": "expect", "status": {"idle": 1, "fence": 0}}], params=p)


def v_dbuf(g):
    marks = []
    for row in (0, 100, 355, 359, 360, 361):
        marks.append([512 * row, [0x1000 + row] * 40])
        marks.append([B1 + 512 * row, [0x2000 + row] * 40])
    S0 = 512 * 600
    font = g.font_image()
    for buf in (0, 1):
        acts = [{"a": "dbuf_cpu", "v": buf}]
        a = 512 * 356 + 2
        acts += [P("RUN", addr=512 * 359 + 2, w=10, fg=1), P("RECT", addr=a, w=8, h=8, fg=2),
                 P("BAR", addr=a + 10, w=4, h=8, glyph=3, fg=3, bg=4), P("CHAR", addr=512 * 352 + 20, glyph=0x41),
                 P("COPY", addr=a + 40, w=8, h=8, **S_of(512 * 100)), P("RRECT", addr=a + 50, w=8, h=8, glyph=2, fg=5, bg=6),
                 P("BLIT", addr=512 * 356 + 70, w=8, h=8, **S_of(512 * 100)),
                 P("CBLIT", addr=512 * 356 + 80, w=8, h=8, **S_of(512 * 100)),
                 P("SBLIT", addr=512 * 356 + 90, w=4, h=4, sx=2, sy=2, **S_of(512 * 100)), W]
        g.add("V-DBUF", "every-class-straddle-buf%d" % buf, ["C-DBUF-1", "C-MAP-1"], sticky(src_base=0, dst_base=0) + acts,
              init=marks + g.rect_region(512 * 100, 10, 10), font=font)
    g.add("V-DBUF", "row-at-359x512+500-moves-whole", ["C-DBUF-1", "C-DBUF-4"], [
        {"a": "dbuf_cpu", "v": 1}, P("RECT", addr=512 * 359 + 500, w=20, h=2, fg=0xABCD), W], init=marks)
    g.add("V-DBUF", "per-word-mutant-killer", ["C-DBUF-1"], [
        {"a": "dbuf_cpu", "v": 1}, P("COPY", addr=512 * 359 + 500, w=30, h=1, **S_of(512 * 100)), W], init=marks)
    g.add("V-DBUF", "dbuf-disabled-ignored", ["C-DBUF-1", "C-DBUF-2"], [
        {"a": "dbuf_cpu", "v": 1}, {"a": "flip_req"}, {"a": "vblank"}, P("RECT", addr=512 * 100, w=8, h=2, fg=1),
        {"a": "fill", "line": 100}, W, {"a": "mmio_r", "off": T.R_DBUF_DISP, "expect": 0}], params=ALLD, init=marks,
        check_lb=True)
    for n in (0, 1, 2):
        acts = [{"a": "flip_req"}] * n + [{"a": "mmio_r", "off": T.R_DBUF_DISP}, {"a": "fill", "line": 100}, W,
                                          {"a": "vblank"}, {"a": "mmio_r", "off": T.R_DBUF_DISP},
                                          {"a": "fill", "line": 101}, W, {"a": "vblank"},
                                          {"a": "mmio_r", "off": T.R_DBUF_DISP}]
        g.add("V-DBUF", "flips-%d-before-edge" % n, ["C-DBUF-2", "C-FILL-5"], acts, init=marks, check_lb=True)
    g.add("V-DBUF", "flip-via-register", ["C-DBUF-2"], [
        {"a": "mmio_w", "off": T.R_DBUF_DISP, "val": 1}, {"a": "mmio_r", "off": T.R_DBUF_DISP, "expect": (1 << 31) | 2},
        {"a": "vblank"}, {"a": "mmio_r", "off": T.R_DBUF_DISP, "expect": (1 << 31) | 1},
        {"a": "mmio_w", "off": T.R_DBUF_DISP, "val": 0}, {"a": "vblank"},
        {"a": "mmio_r", "off": T.R_DBUF_DISP, "expect": (1 << 31) | 1}])
    a = 512 * 100 + 200
    g.add("V-DBUF", "racing-change-rows-whole", ["C-DBUF-4", "C-ORD-5"], [
        {"a": "dbuf_cpu", "v": 0}, P("RECT", addr=a, w=30, h=40, fg=0x0BAD), {"a": "step", "n": 15},
        {"a": "dbuf_cpu", "v": 1}, W], rows_whole=[[a, 30, 40, 0x0BAD]],
        free=fo_rect(a, 30, 40) + fo_rect(a, 30, 40, 1), check=[[a - 512, 40], [a + 512 * 40, 40]])
    g.add("V-DBUF", "reset-with-displayed-1", ["C-DBUF-3", "C-RST-1"], [
        {"a": "flip_req"}, {"a": "vblank"}, {"a": "reset"}, {"a": "fill", "line": 359}, W],
        status_free=("disp", "pending"), init=marks)
    g.add("V-DBUF", "cpu-buffer-after-fence", ["C-DBUF-1", "C-ORD-4"], [
        P("RECT", addr=512 * 50, w=10, h=3, fg=1), FENCE, {"a": "mmio_w", "off": T.R_DBUF_CPU, "val": 1},
        {"a": "mmio_r", "off": T.R_DBUF_CPU}, P("RECT", addr=512 * 60, w=10, h=3, fg=2), W])


def v_fill(g):
    marks = []
    for row in (0, 1, 2, 100, 101, 358, 359, 360, 361, 600, 1023):
        marks.append([512 * row, g.words(400) if row < 2 else [0x1000 + row] * 512])
        marks.append([B1 + 512 * row, [0x2000 + row] * 512])
    for disp in (0, 1):
        acts = ([{"a": "flip_req"}, {"a": "vblank"}] if disp else [])
        for line in (0, 1, 358, 359, 360, 600, 1023):
            acts.append({"a": "fill", "line": line})
        acts.append(W)
        g.add("V-FILL", "lines-disp%d" % disp, ["C-FILL-1", "C-FILL-4"], acts, init=marks, check_lb=True)
    acts = [{"a": "flip_req"}, {"a": "vblank"}, {"a": "fill", "line": 360}, {"a": "fill", "line": 600}, W]
    g.add("V-FILL", "lines-360-600-read-buffer0", ["C-FILL-1"], acts, init=marks, check_lb=True)
    # requests during long commands of every class, and close requests (all served, in order, own line)
    for name, cmd in (("rect", P("RECT", addr=512 * 400, w=511, h=300, fg=0x7)),
                      ("blit", P("BLIT", addr=512 * 800, w=127, h=100, **S_of(512 * 400))),
                      ("char", P("CHAR", addr=512 * 400, glyph=0x41, sx=3, sy=3)),
                      ("sblit", P("SBLIT", addr=512 * 800, w=40, h=40, sx=3, sy=3, **S_of(512 * 400)))):
        acts = sticky(src_base=0, dst_base=0) + [cmd, {"a": "step", "n": 4}, {"a": "fill", "line": 100},
                                                 {"a": "fill", "line": 101}, {"a": "step", "n": 2},
                                                 {"a": "fill", "line": 101}, {"a": "fill", "line": 101},
                                                 {"a": "fill", "line": 358}, W]
        g.add("V-FILL", "during-" + name, ["C-FILL-3", "C-FILL-2", "C-FILL-1"], acts, init=marks, check_lb=True,
              fills_merge=True,
              font=g.font_image(), requirement={"fill_wait_max_clk_sdram_stub": 600,
                                                "fill_wait_max_engine_requests": 1})
    acts = [{"a": "fill", "line": 5}, {"a": "fill", "line": 6}, {"a": "fill", "line": 7}, W]
    g.add("V-FILL", "three-back-to-back", ["C-FILL-3", "C-FILL-4"], acts, init=marks, check_lb=True)
    acts = [{"a": "flip_req"}, {"a": "fill", "line": 100}, {"a": "vblank"}, {"a": "fill", "line": 101}, W]
    g.add("V-FILL", "buffer-at-read-time", ["C-FILL-5", "C-DBUF-2"], acts, init=marks, check_lb=True)
    acts = [{"a": "mem", "ready": 0}, P("RECT", addr=512 * 100, w=50, h=2, fg=0x9999), {"a": "fill", "line": 100},
            {"a": "mem", "ready": 1}, W]
    g.add("V-FILL", "fill-vs-unretired-free", ["C-FILL-6"], acts, init=marks,
          note="lb content of a fill that overlaps a not-yet-retired command is FREE: lb not compared")
    acts = [P("RECT", addr=512 * 100, w=50, h=2, fg=0x9999), W, {"a": "fill", "line": 100}, W]
    g.add("V-FILL", "fill-after-idle", ["C-FILL-6", "C-FILL-1"], acts, init=marks, check_lb=True)


def v_rst(g):
    acts = [{"a": "mem", "ready": 0}, P("RECT", addr=512 * 20, w=100, h=10, fg=1, repeat=255), P("FENCE"),
            {"a": "fill", "line": 9}, {"a": "fill", "line": 10}, {"a": "reset"},
            {"a": "expect", "status": {"idle": 1, "free": 255, "ovf": 0, "fence": 0}},
            {"a": "mem", "ready": 1}, W, P("RECT", addr=512 * 30, w=4, h=4, fg=2), FENCE]
    g.add("V-RST", "full-queue", ["C-RST-1", "C-RST-5"], acts, fills_free=True,
          note="fill requests pending at the engine reset: the contract is silent (REPORT ambiguity); fills not compared")
    acts = [{"a": "fill", "line": 77}, W, {"a": "fill", "line": 78}, {"a": "reset"},
            {"a": "expect", "status": {"fill_seen": 1, "fill_done_line": 77}}, {"a": "fill", "line": 79}, W]
    g.add("V-RST", "fill-outputs-kept", ["C-RST-4", "C-RST-1", "C-FILL-3"], acts, check_lb=True,
          note="v0.3: fill 78 is pending at the reset and is served and reported afterwards (was: discarded)")
    S0 = 512 * 700
    classes = {"rect": (P("RECT", addr=512 * 50, w=60, h=20, fg=3), fo_rect(512 * 50, 60, 20)),
               "char": (P("CHAR", addr=512 * 50, glyph=0x41, sx=2, sy=2), fo_rect(512 * 50, 32, 32)),
               "copy": (P("COPY", addr=512 * 50, w=60, h=20, **S_of(S0)), fo_rect(512 * 50, 60, 20)),
               "blit": (P("BLIT", addr=512 * 50, w=60, h=20, **S_of(S0)), fo_rect(512 * 50, 60, 20)),
               "sblit": (P("SBLIT", addr=512 * 50, w=20, h=10, sx=3, sy=3, **S_of(S0)), fo_rect(512 * 50, 60, 30)),
               "cblit": (P("CBLIT", addr=512 * 50, w=60, h=20, **S_of(S0)), fo_rect(512 * 50, 60, 20)),
               "rrect": (P("RRECT", addr=512 * 50, w=60, h=20, glyph=5), fo_rect(512 * 50, 60, 20)),
               "bar": (P("BAR", addr=512 * 50, w=60, h=20, glyph=5), fo_rect(512 * 50, 60, 20))}
    for n, (cmd, rect) in classes.items():
        g.add("V-RST", "during-" + n, ["C-RST-1", "C-RST-2"], sticky(src_base=0, dst_base=0) + [
            cmd, P("RECT", addr=512 * 200, w=5, h=5, fg=9), {"a": "step", "n": 6}, {"a": "reset"}, W,
            {"a": "expect", "status": {"idle": 1, "fence": 0}}],
            init=g.rect_region(S0, 60, 20), free=rect, allowed=rect, font=g.font_image(),
            check=[[512 * 200, 8], [512 * 49 + 50, 80]])
    g.add("V-RST", "cpu-reset-does-not-reach-engine", ["C-RST-5"], [
        {"a": "mem", "ready": 0}, P("RECT", addr=512 * 3, w=5, h=5, fg=4), P("FENCE"), {"a": "cpu_reset"},
        {"a": "expect", "status": {"idle": 0, "free": 253}}, {"a": "mem", "ready": 1}, W,
        {"a": "expect", "status": {"fence": 1}}])
    g.add("V-RST", "view-latch-cleared", ["C-VIEW-1", "C-RST-1"], [
        {"a": "mmio_w", "off": T.R_VIEW_BASE, "val": 512 * 900}, {"a": "view_en", "v": 1}, {"a": "vblank"},
        {"a": "reset"}, {"a": "expect", "status": {"view_active": 0}}, {"a": "fill", "line": 3}, W],
        params=GALLERY, decode_bits=10, check_lb=True, check_vlb=True)


def v_view(g):
    gp = GALLERY
    base = (1 << 22) + 17
    init = [[base + 1200 * p, g.words(1200)] for p in range(6)]
    acts = [{"a": "mmio_w", "off": T.R_VIEW_BASE, "val": base}, {"a": "mmio_w", "off": T.R_VIEW_STRIDE, "val": 1200},
            {"a": "fill", "line": 0}, W, {"a": "view_en", "v": 1}, {"a": "fill", "line": 1}, W,
            {"a": "vblank"}, {"a": "expect", "status": {"view_active": 1}},
            {"a": "fill", "line": 2}, {"a": "fill", "line": 3}, W]
    g.add("V-VIEW", "ui-then-viewer", ["C-VIEW-1", "C-VIEW-2"], acts, params=gp, decode_bits=10, init=init,
          check_lb=True, check_vlb=True)
    acts = [{"a": "mmio_w", "off": T.R_VIEW_BASE, "val": base}, {"a": "mmio_w", "off": T.R_VIEW_STRIDE, "val": 1200},
            {"a": "mmio_w", "off": T.R_VIEW_CTRL, "val": 1}, {"a": "view_en", "v": 1}, {"a": "vblank"},
            {"a": "fill", "line": 4}, {"a": "fill", "line": 5}, W]
    g.add("V-VIEW", "doubler", ["C-DBL-1", "C-VIEW-2"], acts, params=gp, decode_bits=10, init=init, check_vlb=True)
    g.add("V-VIEW", "doubler-not-built", ["C-DBL-1"], acts, params=dict(TAU, VIEW_ENABLE=1), decode_bits=10, init=init,
          check_vlb=True)
    acts = [{"a": "mmio_w", "off": T.R_VIEW_BASE, "val": base}, {"a": "mmio_w", "off": T.R_VIEW_STRIDE, "val": 1200},
            {"a": "view_en", "v": 1}, {"a": "vblank"}, {"a": "mmio_w", "off": T.R_VIEW_BASE, "val": base + 1200},
            {"a": "mmio_w", "off": T.R_VIEW_STRIDE, "val": 2400}, {"a": "fill", "line": 1}, W, {"a": "vblank"},
            {"a": "fill", "line": 1}, W]
    g.add("V-VIEW", "base-stride-changed-mid-frame", ["C-VIEW-1", "C-VIEW-2"], acts, params=gp, decode_bits=10,
          init=init, check_vlb=True)
    top = (1 << 25) - 1000
    acts = [{"a": "mmio_w", "off": T.R_VIEW_BASE, "val": top}, {"a": "mmio_w", "off": T.R_VIEW_STRIDE, "val": 0xFFFF},
            {"a": "view_en", "v": 1}, {"a": "vblank"}, {"a": "fill", "line": 0}, {"a": "fill", "line": 719}, W]
    g.add("V-VIEW", "base-near-2^25-wraps", ["C-VIEW-6", "C-VIEW-2"], acts, params=gp, decode_bits=10,
          init=[[top, g.words(1000)], [0, g.words(200)]], check_vlb=True)
    acts = [{"a": "mmio_w", "off": T.R_VIEW_BASE, "val": base}, {"a": "view_en", "v": 1}, {"a": "vblank"},
            P("RECT", addr=512 * 10, w=400, h=6, fg=0x1111), {"a": "step", "n": 3}, {"a": "fill", "line": 2},
            {"a": "fill", "line": 3}, W]
    g.add("V-VIEW", "commands-between-lines-not-chunks", ["C-VIEW-3", "C-VIEW-4"], acts, params=gp, decode_bits=10,
          init=init, check_vlb=True, requirement={"viewer_line_deadline_clk_sdram": 2250})
    acts = [{"a": "mmio_w", "off": T.R_VIEW_BASE, "val": base}, {"a": "view_en", "v": 1}, {"a": "fill", "line": 2},
            {"a": "vblank"}, W, {"a": "fill", "line": 3}, W]
    g.add("V-VIEW", "mode-change-during-fill-free", ["C-VIEW-5"], acts, params=gp, decode_bits=10, init=init,
          note="the line of the fill in flight across the mode change is FREE; vlb/lb not compared")
    acts = [{"a": "mmio_w", "off": T.R_VIEW_BASE, "val": base}, {"a": "mmio_w", "off": T.R_VIEW_STRIDE, "val": 2000},
            {"a": "view_en", "v": 1}, {"a": "vblank"}, {"a": "fill", "line": 1}, W]
    g.add("V-VIEW", "line-words-2000", ["C-VIEW-6", "C-VIEW-2"], acts, params=dict(gp, VIEW_LINE_WORDS=2000),
          decode_bits=10, init=[[base, g.words(4000)]], check_vlb=True)


def v_wide(g):
    S0 = 512 * 600
    for feat in (1, 0):
        p = dict(TAU, FEAT_WIDE=feat)
        for w in (127, 128, 129, 255, 256, 400, 511):
            for op in ("BLIT", "COPY", "CBLIT"):
                rect = fo_rect(512 * 10, w, 3) if op == "COPY" else bc_rect(0, 512 * 10, 512, w, 3)
                kw = dict(free=rect, allowed=rect) if (not feat and w > 127) else {}
                g.add("V-WIDE", "%s-w%d-wide%d" % (op.lower(), w, feat), (["C-WIDE-1"] if feat else ["C-BLIT-6"])
                      + ["C-WIDE-2"] + (["C-GEN-2"] if kw else []), sticky(src_base=0, dst_base=0, reindex=5) + [
                    P(op, addr=512 * 10, w=w, h=3, **S_of(S0)), W], params=p, init=g.rect_region(S0, w, 3), **kw)
    p = dict(TAU, FEAT_WIDE=1)
    K = 0x0F0F
    vals = g.words(400 * 2)
    for i in range(0, 800, 5):
        vals[i] = K
    g.add("V-WIDE", "key-blend-wide", ["C-WIDE-1", "C-BLIT-5"], sticky(
        src_base=0, dst_base=0, key=key_val(1, K), blend=blend_val(1, 0, 90)) + [
        P("BLIT", addr=512 * 10, w=400, h=2, **S_of(S0)), W], params=p, init=g.rect_region(S0, 400, 2, vals))
    for n, d in (("left3", -3), ("right3", 3), ("right200", 200)):
        for op in ("BLIT", "COPY"):
            g.add("V-WIDE", "in-row-overlap-%s-%s" % (n, op.lower()), ["C-WIDE-1", "C-ORD-1"],
                  sticky(src_base=0, dst_base=0) + [P(op, addr=512 * 50 + 100 + d, w=300, h=3, **S_of(512 * 50 + 100)), W],
                  params=p, init=g.rect_region(512 * 50, 511, 3))
    g.add("V-WIDE", "stride0-base-near-top", ["C-WIDE-1"], sticky(
        src_base=(1 << 25) - 600, src_stride=0, dst_base=(1 << 25) - 4096, dst_stride=512) + [
        P("BLIT", addr=0, w=500, h=4), W], params=p, init=[[(1 << 25) - 600, g.words(600)]])
    for feat in (0, 1):
        acts = sticky(src_base=0, dst_base=0)
        for w in range(0, 512, 1):
            acts.append(P(("BLIT", "COPY", "CBLIT")[w % 3], addr=512 * (w + 1), w=w, h=1, **S_of(512 * 600)))
        acts.append(P("SBLIT", addr=512 * 520, w=511, h=1, sx=3, sy=0, **S_of(512 * 600)))
        acts.append(P("RECT", addr=512 * 530, w=511, h=1, fg=1))
        acts.append(W)
        al = [[0, 512 * 540]]
        g.add("V-WIDE", "width-sweep-0-511-wide%d" % feat, ["C-WIDE-2", "C-MEM-5"], acts, params=dict(TAU, FEAT_WIDE=feat),
              init=g.rect_region(512 * 600, 511, 1), allowed=al, free=[] if feat else al)


def v_ovl(g):
    base = 512 * 100 + 60
    moves = (("left1", -1), ("right1", 1), ("right5", 5), ("up1", -512), ("down1", 512), ("down3", 1536))
    for ovl in (0, 1):
        for wide in (0, 1):
            p = dict(TAU, FEAT_OVERLAP=ovl, FEAT_WIDE=wide)
            for n, d in moves:
                for op in ("COPY", "BLIT"):
                    rules = ["C-OVL-1"] if ovl else ["C-ORD-2", "C-ORD-1"]
                    if ovl and n in ("left1", "right1", "right5", "up1"):
                        rules.append("C-OVL-2")
                    g.add("V-OVL", "%s-%s-ovl%d-wide%d" % (op.lower(), n, ovl, wide), rules,
                          sticky(src_base=0, dst_base=0, key=0, blend=0) + [
                              P(op, addr=base + d, w=64, h=12, **S_of(base)), W], params=p,
                          init=g.rect_region(base - 1600, 90, 32))
    K = 0x5A5A
    vals = g.words(90 * 32)
    for i in range(0, len(vals), 6):
        vals[i] = K
    for ovl in (0, 1):
        p = dict(TAU, FEAT_OVERLAP=ovl)
        for stride in (512, 511, 513):
            g.add("V-OVL", "blit-key-blend-down1-stride%d-ovl%d" % (stride, ovl), ["C-OVL-1" if ovl else "C-ORD-2",
                                                                                 "C-BLIT-5"],
                  sticky(src_base=0, dst_base=0, src_stride=stride, dst_stride=stride, key=key_val(1, K),
                         blend=blend_val(1, 0, 160)) + [P("BLIT", addr=base + stride, w=64, h=12, **S_of(base)), W],
                  params=p, init=[[base - 1600 + stride * y, vals[90 * y:90 * y + 90]] for y in range(32)])
        rect = bc_rect(0, base + 512, 513, 64, 12)
        g.add("V-OVL", "blit-unequal-strides-ood-ovl%d" % ovl, ["C-OVL-1", "C-GEN-2"],
              sticky(src_base=0, dst_base=0, src_stride=511, dst_stride=513) + [
                  P("BLIT", addr=base + 512, w=64, h=12, **S_of(base)), W], params=p,
              init=g.rect_region(base - 1600, 90, 32), free=rect if ovl else [], allowed=rect)
    g.add("V-OVL", "non-overlapping-unchanged", ["C-OVL-2"], sticky(src_base=0, dst_base=0) + [
        P("COPY", addr=512 * 300, w=64, h=12, **S_of(base)), P("BLIT", addr=512 * 320, w=64, h=12, **S_of(base)), W],
        params=dict(TAU, FEAT_OVERLAP=1), init=g.rect_region(base, 64, 12))


def v_rev(g):
    S0 = 512 * 600
    base = 512 * 100 + 60
    for op in ("BLIT", "COPY", "CBLIT"):
        for rev in (0, 1):
            g.add("V-REV", "%s-rows-rev%d" % (op.lower(), rev), ["C-REV-2"] if rev else ["C-REV-1"],
                  sticky(src_base=0, dst_base=0) + [P(op, addr=512 * 10, w=20, h=6, rev=rev, **S_of(S0)), W],
                  init=g.rect_region(S0, 20, 6), check_write_order=True)
        if op != "CBLIT":
            g.add("V-REV", "%s-down-overlap-snapshot" % op.lower(), ["C-REV-2"],
                  sticky(src_base=0, dst_base=0) + [P(op, addr=base + 512 * 3, w=64, h=12, rev=1, **S_of(base)), W],
                  init=g.rect_region(base - 1600, 90, 32))
    font = g.font_image()
    others = [P("RUN", addr=1, w=30, fg=1), P("RECT", addr=512 * 2, w=20, h=6, fg=2), P("CHAR", addr=512 * 10, glyph=0x41),
              P("BAR", addr=512 * 30, w=4, h=8, glyph=3, fg=3, bg=4), P("SBLIT", addr=512 * 40, w=6, h=6, sx=2, sy=2,
                                                                          **S_of(S0)),
              P("RRECT", addr=512 * 60, w=20, h=10, glyph=3, fg=5, bg=6), P("FENCE"), P(12)]
    for rev in (0, 1):
        acts = sticky(src_base=0, dst_base=0)
        for c in others:
            c2 = dict(c)
            c2["rev"] = rev
            acts.append(c2)
        acts.append(W)
        g.add("V-REV", "other-opcodes-ignore-rev%d" % rev, ["C-REV-1", "C-REV-2"], acts, font=font,
              init=g.rect_region(S0, 6, 6), check_write_order=True)
    for rev in (0, 1):
        acts = sticky(src_base=0, dst_base=0) + [P("DSBLIT", addr=512 * 10, w=20, h=20, rev=rev, **S_of(S0)),
                                                 P("CORNERS", addr=512 * 40, w=20, h=10, glyph=3, rev=rev), W]
        g.add("V-REV", "gallery-opcodes-ignore-rev%d" % rev, ["C-REV-2"], acts, params=GALLERY, decode_bits=10,
              init=g.rect_region(S0, 22, 22), check_write_order=True)


def v_v03(g):
    """Vectors added for contract v0.3 (kept last so the random stream of older vectors is unchanged)."""
    gp = GALLERY
    g.add("V-RST", "fill-pending-at-reset-served", ["C-RST-1", "C-FILL-3"],
          [{"a": "mem", "ready": 0}, {"a": "fill", "line": 7}, {"a": "reset"}, {"a": "mem", "ready": 1}, W,
           {"a": "expect", "status": {"fill_seen": 1, "fill_done_line": 7, "fill_done_count": 1}}],
          check_lb=True, note="v0.3 (F1): a fill pending at the engine reset is served once memory is available")
    for ovl in (0, 1):
        g.add("V-OVL", "blit-blend-dst-rows-overlap-ovl%d" % ovl, ["C-OVL-2"],
              sticky(src_base=512 * 512, dst_base=512 * 64, src_stride=512, dst_stride=16, key=0,
                     blend=blend_val(1, 0, 160)) + [P("BLIT", addr=0, w=32, h=4), W],
              params=dict(TAU, FEAT_OVERLAP=ovl), init=[[512 * 512 + 512 * y, dw(32, 3 + y)] for y in range(4)]
              + [[512 * 64, dw(80, 9)]],
              note="v0.3 (F4): source disjoint from destination, destination rows overlap: equals FEAT_OVERLAP=0")
    g.add("V-MEM", "row-crosses-2p19-frame-offset", ["C-MEM-1"],
          [P("RECT", addr=(1 << 19) - 5, w=12, h=2, fg=0xABCD), W], note="v0.3 (T3): split at 2^19, rest at 0")
    g.add("V-MEM", "row-crosses-2p25-blit-class", ["C-MEM-1"],
          sticky(src_base=(1 << 25) - 4, dst_base=1 << 20, src_stride=512, dst_stride=512, key=0, blend=0) + [
              P("BLIT", addr=0, w=10, h=2), W],
          init=[[(1 << 25) - 4, dw(4, 1)], [0, dw(6, 2)], [508, dw(4, 3)], [512, dw(6, 4)]],
          note="v0.3 (T3): source row split at 2^25; the BLIT row crossing 2^25 is legal")
    g.add("V-VIEW", "vid-mode-pending-until-vblank", ["C-VIEW-1"],
          [{"a": "mmio_w", "off": T.R_VID_MODE, "val": 1}, {"a": "mmio_r", "off": T.R_VID_MODE},
           {"a": "vblank"}, {"a": "mmio_r", "off": T.R_VID_MODE}], params=gp, decode_bits=10,
          note="v0.3 (F2): [1] reads 1 from the write until the vblank edge that latches it (0x6 then 0x10005)")


SETS = [v_cap, v_if, v_reg, v_stat, v_mem, v_rect, v_bar, v_char, v_copy, v_blit, v_sblit, v_cblit, v_rrect, v_corn,
        v_dsb, v_fence, v_esc, v_dbuf, v_fill, v_rst, v_view, v_wide, v_ovl, v_rev, v_v03]


def generate(seed=DEFAULT_SEED):
    g = Gen(seed)
    for f in SETS:
        f(g)
    return g.sets


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=DEFAULT_SEED)
    ap.add_argument("--out", default=os.path.join(os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..')), "work", "talos_v2_g1", "b", "vectors"))
    a = ap.parse_args()
    sets = generate(a.seed)
    os.makedirs(a.out, exist_ok=True)
    total = 0
    for name, vecs in sorted(sets.items()):
        with open(os.path.join(a.out, name + ".jsonl"), "w") as f:
            for v in vecs:
                f.write(json.dumps(v, separators=(",", ":")) + "\n")
        total += len(vecs)
        print("%-8s %4d vectors" % (name, len(vecs)))
    print("total %d vectors, generator %s version %s seed %d" % (total, GEN_NAME, GEN_VERSION, a.seed))


if __name__ == "__main__":
    main()
