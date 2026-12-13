#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Directed vector generator for the Talos v2 G1 model (plan section 2.1 format, one JSON-lines file per set). MIT.

Every expected value comes from model/talos_v2_model.py only. Each file starts with a header line
{"header": {generator, version, seed, model, set}} and every vector repeats {"generator": {name, version, seed}}.

Vector fields: id, set, rules, note, params (all build parameters), init {regions [[addr, b64 LE words]], clut [256],
font (b64 LE 32-bit words or null), font_rom, corners [16]}, actions [{kind: value}], observe {regions, lb, vlb:
[[addr, n]]}, expect {regions/lb/vlb (b64, null = FREE), crc32 (zlib CRC-32 of all 2^25 words, LE; null = FREE),
reads (null entries FREE), accepted, fills [[line, mode]] (null = FREE), status {...}, elaboration_error},
compare ("exact" | "safety": only the monitors, retirement and the non-null fields), requirement (bench-only notes).
Actions: mmio_w [off, val(, repeat)], mmio_r off, push {cmd_* fields(, repeat)}, mem_available 0/1, step n, dispatch,
wait_idle, fence, fill line, vblank, flip, reset, cpu_reset, sys_cycles n, late_lines n, text_light v, dbuf_cpu v.

Usage: python3 model/gen_vectors.py [--seed N] [--out model/vectors]
"""
import argparse
import json
import os
import random
import sys
import zlib

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import talos_v2_model as M                                                  # noqa: E402
from talos_v2_model import Params, R, BUF1, words_to_b64, words32_to_b64    # noqa: E402

GEN_VERSION = "g1-cold-gen 1.0"
DEFAULT_SEED = 0x7A105
STATUS_KEYS = ("gfx_idle", "gfx_fence", "gfx_free", "gfx_ovf", "cmd_full", "gfx_caps", "dbuf_disp_buf",
               "dbuf_flip_pending", "fill_done_line", "fill_done_inc", "fill_seen", "view_active")
SHIPPED_DARK = (0, 4, 6, 7, 8, 10, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16)
SHIPPED_LIGHT = (0, 1, 1, 2, 3, 3, 4, 5, 6, 7, 8, 9, 10, 12, 13, 16)
TAU = lambda **kw: Params.named("TAU", **kw)                               # noqa: E731
GAL = lambda **kw: Params.named("GALLERY", **kw)                           # noqa: E731


class VB:
    """Vector builder."""

    def __init__(self, gen, vid, rules, params=None, note="", compare="exact", clut=True):
        self.gen = gen
        p = params if params is not None else TAU()
        self.v = dict(id=vid, set=gen.cur_set, rules=list(rules), note=note, compare=compare,
                      params=p.as_dict() if isinstance(p, Params) else dict(p),
                      init=dict(regions=[], clut=[gen.rng.getrandbits(16) for _ in range(256)] if clut else None,
                                font=None, font_rom=None, corners=None),
                      actions=[], observe=dict(regions=[], lb=[], vlb=[]))
        self.free_crc = compare == "safety"
        self.free_regions = compare == "safety"
        self.free_reads = set()
        self.free_fills = False
        self.free_status = set()
        self.requirement = None

    # actions
    def a(self, k, v=1):
        self.v["actions"].append({k: v})
        return self

    def push(self, **f):
        return self.a("push", f)

    def w(self, off, val, rep=1):
        return self.a("mmio_w", [off, val] + ([rep] if rep != 1 else []))

    def r(self, off, free=False):
        if free:
            self.free_reads.add(sum(1 for x in self.v["actions"] if "mmio_r" in x))
        return self.a("mmio_r", off)

    def blt(self, src_base=None, src_stride=None, dst_base=None, dst_stride=None, key=None, blend=None, reindex=None):
        for sel, val in ((0, src_base), (1, src_stride), (2, dst_base), (3, dst_stride),
                         (4, None if key is None else (key[0] << 16 | key[1])),
                         (5, None if blend is None else (blend[0] | blend[1] << 1 | blend[2] << 8)), (6, reindex)):
            if val is not None:
                self.w(R["BLT_IDX"], sel).w(R["BLT_DATA"], val)
        return self

    # init and observation
    def region(self, addr, words):
        self.v["init"]["regions"].append([addr, words_to_b64(words)])
        return self

    def rand_region(self, addr, n):
        return self.region(addr, [self.gen.rng.getrandbits(16) for _ in range(n)])

    def font(self, words):
        self.v["init"]["font"] = words32_to_b64(words)
        return self

    def corners(self, t):
        self.v["init"]["corners"] = list(t)
        return self

    def obs(self, addr, n):
        self.v["observe"]["regions"].append([addr & M.MASK25, n])
        return self

    def obs_rect(self, phys, w, h, stride=512, margin=1, cap=24):
        rows = list(range(-margin, h + margin))
        if len(rows) > 2 * cap:
            rows = rows[:cap] + rows[-cap:]
        for y in rows:
            self.obs(phys + y * stride - margin, w + 2 * margin)
        return self

    def obs_lb(self, addr, n):
        self.v["observe"]["lb"].append([addr, n])
        return self

    def obs_vlb(self, addr, n):
        self.v["observe"]["vlb"].append([addr, n])
        return self

    def done(self):
        self.gen.finish(self)


class Gen:
    def __init__(self, seed):
        self.seed = seed
        self.sets = {}
        self.cur_set = None
        self.rng = random.Random(seed)

    def set(self, name):
        self.cur_set = name
        self.rng = random.Random(self.seed ^ zlib.crc32(name.encode()))
        self.sets.setdefault(name, [])

    def vb(self, *a, **k):
        return VB(self, *a, **k)

    def finish(self, b):
        v = b.v
        v["generator"] = dict(name="model/gen_vectors.py", version=GEN_VERSION, seed=self.seed)
        if b.requirement:
            v["requirement"] = b.requirement
        res = M.run_vector(v)
        if res["elaboration_error"]:
            v["expect"] = dict(elaboration_error=True)
        else:
            if res["violations"]:
                raise AssertionError("%s: model monitor violation %s" % (v["id"], res["violations"][:3]))
            ex = dict(elaboration_error=False, regions=res["regions"], lb=res["lb"], vlb=res["vlb"],
                      crc32=res["crc32"], reads=res["reads"], accepted=res["accepted"], fills=res["fills"],
                      status={k: res["status"][k] for k in STATUS_KEYS})
            if b.free_crc:
                ex["crc32"] = None
            if b.free_regions:
                ex["regions"] = [[a, None] for a, _ in ex["regions"]]
            for i in b.free_reads:
                ex["reads"][i] = None
            if b.free_fills:
                ex["fills"] = None
            for k in b.free_status:
                ex["status"][k] = None
            v["expect"] = ex
        self.sets[self.cur_set].append(v)

    def write(self, out):
        os.makedirs(out, exist_ok=True)
        for name, vecs in self.sets.items():
            with open(os.path.join(out, name + ".jsonl"), "w") as f:
                f.write(json.dumps({"header": dict(generator="model/gen_vectors.py", version=GEN_VERSION,
                                                   seed=self.seed, model=M.GEN_MODEL_VERSION, set=name,
                                                   format="conformance plan 2.1", vectors=len(vecs))}) + "\n")
                for v in vecs:
                    f.write(json.dumps(v, separators=(",", ":")) + "\n")


def rand_font(rng, n=M.FONT_RAM_WORDS):
    return [rng.getrandbits(32) for _ in range(n)]


def coverage_font(rng):
    """Random font, but glyph 33 ('A' at 0x41) row 0 holds coverages 0..15 left to right (pixels 0..15)."""
    f = rand_font(rng)
    g = 0x41 - 0x20
    f[32 * g] = sum(c << (4 * c) for c in range(8))
    f[32 * g + 1] = sum((c + 8) << (4 * c) for c in range(8))
    return f


def layout_font(rng):
    """C-FONT-1 layout: word 32g + 2r + h has nibble p = (g + r + h + p) & 15, so a wrong word or nibble shows."""
    return [sum(((g + r + h + p) & 15) << (4 * p) for p in range(8))
            for g in range(191) for r in range(16) for h in range(2)]


# =====================================================================================================================
def gen_rect(G):
    G.set("V-RECT")
    sizes = [(0, 5), (5, 0), (0, 0), (1, 1), (2, 2), (127, 16), (128, 2), (2, 359), (400, 360), (511, 1),
             (511, 511), (400, 359), (16, 511), (1, 360)]
    for w, h in sizes:
        for buf in (0, 1):
            A = 512 * 3 + 7 if h < 400 else 1000
            b = G.vb("rect_w%d_h%d_buf%d" % (w, h, buf),
                     ["C-RECT-1", "C-MAP-1", "C-REV-1", "C-MEM-1", "C-MEM-2", "C-MEM-3", "C-MEM-4", "C-MEM-5",
                      "C-MEM-7"] + (["C-GEN-1"] if w == 0 or h == 0 else []) + (["C-DBUF-1"] if buf else []))
            b.a("dbuf_cpu", buf).push(op=1, addr=A, w=w, h=h, fg=0xA55A).a("wait_idle")
            b.obs_rect(A + (BUF1 if buf else 0), max(w, 1), max(h, 1)).obs_rect(A, max(w, 1), 2)
            b.done()
    b = G.vb("run_h_ignored", ["C-RUN-1", "C-RECT-1"])
    b.push(op=0, addr=512 * 20 + 3, w=100, h=300, fg=0x1234).push(op=0, addr=512 * 22, w=0, h=5, fg=0x4321)
    b.a("wait_idle").obs_rect(512 * 20 + 3, 100, 3).done()
    b = G.vb("rect_row_end_512", ["C-RECT-1", "C-MAP-1"])
    b.push(op=1, addr=512 * 10 + 500, w=12, h=3, fg=0xBEEF).a("wait_idle").obs_rect(512 * 10 + 500, 12, 3).done()
    b = G.vb("rect_stash_rows_and_cols", ["C-MAP-1", "C-RECT-1"])
    b.push(op=1, addr=512 * 400, w=50, h=20, fg=0x0F0F).push(op=1, addr=512 * 5 + 400, w=112, h=4, fg=0xF0F0)
    b.push(op=1, addr=512 * 1023 + 100, w=10, h=1, fg=0x7777)
    b.a("wait_idle").obs_rect(512 * 400, 50, 20).obs_rect(512 * 5 + 400, 112, 4).obs_rect(512 * 1023 + 100, 10, 1)
    b.done()
    for buf in (0, 1):
        b = G.vb("rect_straddle_359_360_buf%d" % buf, ["C-DBUF-1", "C-RECT-1", "C-MAP-1"])
        b.a("dbuf_cpu", buf).push(op=1, addr=512 * 355 + 10, w=30, h=10, fg=0x5A5A).a("wait_idle")
        b.obs_rect(512 * 355 + 10, 30, 10).obs_rect(BUF1 + 512 * 355 + 10, 30, 10).done()
    A = (1 << 19) - 512 * 4 + 100
    b = G.vb("rect_last_legal_before_2p19", ["C-GEN-3", "C-RECT-1"])
    b.push(op=1, addr=A, w=412, h=4, fg=0x2222).a("wait_idle").obs_rect(A, 412, 4).obs(0, 4).done()
    b = G.vb("rect_one_past_2p19_ood", ["C-GEN-3", "C-GEN-2"], compare="safety")
    b.push(op=1, addr=A, w=413, h=4, fg=0x3333).push(op=1, addr=(1 << 19) - 10, w=50, h=3, fg=0x4444)
    b.a("wait_idle").obs_rect(A, 413, 4).done()
    b = G.vb("order_two_overlapping_rects", ["C-Q-1", "C-RECT-1"])
    b.push(op=1, addr=512 * 50 + 50, w=40, h=10, fg=0x1111).push(op=1, addr=512 * 55 + 60, w=40, h=10, fg=0x2222)
    b.a("wait_idle").obs_rect(512 * 50 + 50, 50, 15).done()
    b = G.vb("rect_page_crossing", ["C-MEM-6", "C-RECT-1"])
    b.push(op=1, addr=1024 * 7 + 1000, w=60, h=2, fg=0x6666).a("wait_idle").obs_rect(1024 * 7 + 1000, 60, 2).done()
    b = G.vb("rect_cpu_reads_after_fence", ["C-MEM-8", "C-FENCE-1"])
    b.push(op=1, addr=512 * 90, w=8, h=1, fg=0x9999).a("fence").r(R["GFX_FENCE"]).obs(512 * 90, 8).done()


def gen_bar(G):
    G.set("V-BAR")
    for h in (1, 10, 200, 511):
        b = G.vb("bar_h%d" % h, ["C-BAR-1", "C-RECT-1"])
        lits = [0, 1, max(0, h - 1), h, h + 1, 127, 128, 511]
        for k, lit in enumerate(lits):
            b.push(op=5, addr=12 * k + 1000 * (h != 511), w=3, h=h, fg=0xF800, bg=0x001F, glyph=lit & 127,
                   glyph_hi=lit >> 7)
        b.a("wait_idle")
        A0 = 1000 * (h != 511)
        rows = list(range(-1, h + 1)) if h <= 64 else list(range(-1, 20)) + list(range(h - 20, h + 1))
        for y in rows:
            b.obs(A0 + 512 * y - 1, 12 * len(lits) + 2)
        b.done()
    b = G.vb("bar_w0_and_w511", ["C-BAR-1", "C-GEN-1"])
    b.push(op=5, addr=512 * 30, w=0, h=10, fg=1, bg=2, glyph=5)
    b.push(op=5, addr=512 * 40, w=511, h=4, fg=0x07E0, bg=0xFFFF, glyph=2)
    b.push(op=5, addr=512 * 50, w=7, h=0, fg=1, bg=2, glyph=5).a("wait_idle")
    b.obs_rect(512 * 30, 1, 10).obs_rect(512 * 40, 511, 4).obs_rect(512 * 50, 7, 1).done()
    b = G.vb("bar_dbuf_buf1", ["C-BAR-1", "C-DBUF-1"])
    b.a("dbuf_cpu", 1).push(op=5, addr=512 * 350 + 5, w=4, h=20, fg=0x1234, bg=0x4321, glyph=7).a("wait_idle")
    b.obs_rect(BUF1 + 512 * 350 + 5, 4, 10).obs_rect(512 * 360 + 5, 4, 10).done()


def gen_char(G):
    G.set("V-CHAR")
    rng = G.rng
    font = rand_font(rng)
    for light in (0, 1):
        b = G.vb("char_all_codes_ram_light%d" % light, ["C-CHAR-1", "C-CHAR-2", "C-CHAR-3", "C-FONT-1",
                                                        "C-CHAR-4" if not light else "C-CHAR-7", "C-ORD-4"])
        b.font(font).a("text_light", light)
        fg, bg = (0xFFFF, 0x0000) if not light else (0x0000, 0xFFFF)
        for code in range(256):
            b.push(op=2, addr=512 * 16 * (code >> 4) + 16 * (code & 15), glyph=code & 127, glyph_hi=code >> 7,
                   fg=fg, bg=bg, w=rng.getrandbits(9), h=rng.getrandbits(9))
            if code == 127:
                b.a("wait_idle")
        b.a("wait_idle").obs_rect(0, 256, 256, margin=0, cap=1000).done()
    b = G.vb("char_font_layout", ["C-FONT-1", "C-CHAR-1"])
    b.font(layout_font(rng) + [0] * (M.FONT_RAM_WORDS - 191 * 32))
    for k, code in enumerate([0x20, 0x21, 0x41, 0x7E, 0xA0, 0xA1, 0xFF, 0x00, 0x1F, 0x7F, 0x80, 0x9F]):
        b.push(op=2, addr=16 * k, glyph=code & 127, glyph_hi=code >> 7, fg=0xFFFF, bg=0)
    b.a("wait_idle").obs_rect(0, 16 * 12, 16, margin=0).done()
    rom = [rng.getrandbits(32) for _ in range(M.FONT_ROM_WORDS)]
    for light in (0, 1):
        b = G.vb("char_rom_codes_0_127_light%d" % light, ["C-CHAR-1", "C-CHAR-2", "C-CHAR-3"],
                 params=Params(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=0))
        b.v["init"]["font_rom"] = words32_to_b64(rom)
        b.a("text_light", light)
        for code in range(128):
            b.push(op=2, addr=512 * 16 * (code >> 4) + 16 * (code & 15), glyph=code, glyph_hi=3, fg=0xC618,
                   bg=0x2104)
        b.a("wait_idle").obs_rect(0, 256, 128, margin=0, cap=1000).done()
    codes = [0x20, 0x41, 0x57, 0x67, 0x7E, 0xA0, 0xC4, 0xE9, 0xFF, 0x01]
    for code in codes:
        b = G.vb("char_scales_code_%02x" % code, ["C-CHAR-6", "C-CHAR-2", "C-CHAR-5"])
        b.font(font)
        for sx in range(4):
            for sy in range(4):
                b.push(op=2, addr=512 * 50 * sy + 50 * sx, glyph=code & 127, glyph_hi=code >> 7, sx=sx, sy=sy,
                       fg=0xFFE0, bg=0x0010)
        b.a("wait_idle").obs_rect(0, 200, 16, margin=0).done()
    cf = coverage_font(rng)
    pairs = [(0xFFFF, 0x0000), (0x0000, 0xFFFF), (0xF800, 0x07E0), (0x001F, 0xFFE0), (0x8410, 0x7BEF)]
    pairs += [(rng.getrandbits(16), rng.getrandbits(16)) for _ in range(5)]
    for light in (0, 1):
        for tables, tag in (((M.TEXT_W_DARK_V02, M.TEXT_W_LIGHT_V02), "v02"), ((SHIPPED_DARK, SHIPPED_LIGHT), "shipped")):
            p = TAU(TEXT_W_DARK=tables[0], TEXT_W_LIGHT=tables[1])
            b = G.vb("char_weights_%s_light%d" % (tag, light),
                     ["C-CHAR-3", "C-CHAR-4", "C-CHAR-7", "C-PAR-3"], params=p,
                     note="glyph 'A' row 0 holds coverage c at pixel c; channel extremes and theme-like pairs")
            b.font(cf).a("text_light", light)
            for k, (fg, bg) in enumerate(pairs):
                b.push(op=2, addr=512 * 20 * k, glyph=0x41, fg=fg, bg=bg)
            b.a("wait_idle")
            for k in range(len(pairs)):
                b.obs(512 * 20 * k, 16)
            b.done()
    b = G.vb("char_dbuf_straddle", ["C-CHAR-5", "C-DBUF-1"])
    b.font(font).a("dbuf_cpu", 1).push(op=2, addr=512 * 352 + 30, glyph=0x41, fg=0xFFFF, bg=0)
    b.push(op=2, addr=512 * 359 + 500, glyph=0x42, fg=0xFFFF, bg=0).a("wait_idle")
    b.obs_rect(512 * 352 + 30, 16, 16).obs_rect(BUF1 + 512 * 352 + 30, 16, 16).obs_rect(BUF1 + 512 * 359 + 500, 16, 1)
    b.done()
    b = G.vb("char_cell_crossing_2p19_ood", ["C-GEN-3", "C-GEN-2", "C-CHAR-2"], compare="safety")
    b.font(font).push(op=2, addr=(1 << 19) - 512 * 8 + 4, glyph=0x41, fg=0xFFFF, bg=0, sx=3, sy=3).a("wait_idle")
    b.done()
    b = G.vb("char_text_mode_after_fence", ["C-ORD-4", "C-CHAR-3"])
    b.font(cf).push(op=2, addr=0, glyph=0x41, fg=0xFFFF, bg=0).a("fence").a("text_light", 1)
    b.push(op=2, addr=512 * 20, glyph=0x41, fg=0xFFFF, bg=0).a("wait_idle").obs(0, 16).obs(512 * 20, 16).done()


def gen_copy(G):
    G.set("V-COPY")
    for w in (1, 2, 126, 127):
        for h in (1, 5, 20):
            for buf in (0, 1):
                S, A = 512 * 100 + 3, 512 * 200 + 40
                b = G.vb("copy_w%d_h%d_buf%d" % (w, h, buf), ["C-COPY-1", "C-ORD-1", "C-DBUF-1"])
                b.rand_region(S, 512 * h).rand_region(S + BUF1, 512 * h).a("dbuf_cpu", buf)
                b.push(op=3, addr=A, w=w, h=h, fg=(S >> 16) | 0xFFF8, bg=S & 0xFFFF).a("wait_idle")
                b.obs_rect(A + BUF1 * buf, w, h).done()
    for name, (dx, dy) in dict(left=(-3, 0), right=(3, 0), up=(0, -2), down=(0, 2)).items():
        S = 512 * 60 + 100
        A = S + dx + 512 * dy
        b = G.vb("copy_overlap_%s" % name, ["C-COPY-1", "C-ORD-1", "C-ORD-2"])
        b.rand_region(S - 2048, 512 * 20).push(op=3, addr=A, w=64, h=12, fg=S >> 16, bg=S & 0xFFFF)
        b.a("wait_idle").obs_rect(S - 512 * 3 - 4, 72, 18).done()


def gen_blit(G):
    G.set("V-BLIT")
    rng = G.rng
    cases = [(0, 512, 0x100000, 512), (1 << 24, 1, (1 << 24) + 70000, 511), ((1 << 25) - (1 << 16), 513, 300000, 513),
             (5000, 0, 900000, 1023), (2 ** 21, 1023, 2 ** 22, 0)]
    for k, (sb, ss, db, ds) in enumerate(cases):
        for w in (1, 2, 64, 126, 127):
            h = 6
            b = G.vb("blit_plain_case%d_w%d" % (k, w), ["C-BLIT-1", "C-ORD-1", "C-BLIT-6"])
            b.rand_region(sb, max(ss, w) * h + w).rand_region(db, max(ds, w) * h + w)
            b.blt(src_base=sb, src_stride=ss, dst_base=db, dst_stride=ds, key=(0, 0), blend=(0, 0, 0))
            b.a("dbuf_cpu", 1).push(op=4, addr=17, w=w, h=h, fg=0, bg=33).a("wait_idle")
            b.obs_rect(db + 17, w, h, stride=ds if ds else 1, margin=1).done()
    sb, db = 2 ** 21, 2 ** 22
    keyc = 0x07E0
    b = G.vb("blit_key_positions", ["C-BLIT-2", "C-BLIT-7", "C-BLIT-1"])
    src = [rng.getrandbits(16) for _ in range(512 * 4)]
    for y in range(4):
        src[512 * y] = keyc
        src[512 * y + 99] = keyc
    for x in range(100):
        src[512 * 3 + x] = keyc
    b.region(sb, src).rand_region(db, 512 * 4)
    b.blt(src_base=sb, src_stride=512, dst_base=db, dst_stride=512, key=(1, keyc), blend=(0, 0, 0))
    b.push(op=4, addr=0, w=100, h=4).a("wait_idle").obs_rect(db, 100, 4).done()
    extremes = [0x0000, 0xFFFF, 0xF800, 0x07E0, 0x001F, 0x8410, 0x7BEF]
    for mode in range(8):
        b = G.vb("blit_blend_mode%d" % mode, ["C-BLIT-3" if mode == 0 else "C-BLIT-4", "C-BLIT-1"])
        b.region(sb, [extremes[(i * 3) % 7] if i % 5 else rng.getrandbits(16) for i in range(512 * 6)])
        b.region(db, [extremes[(i * 2 + 1) % 7] if i % 4 else rng.getrandbits(16) for i in range(512 * 6)])
        for k, a in enumerate((0, 1, 127, 128, 254, 255)):
            b.blt(src_base=sb + 512 * k, src_stride=512, dst_base=db + 512 * k, dst_stride=512, key=(0, 0),
                  blend=(1, mode, a))
            b.push(op=4, addr=0, w=60, h=1).a("fence")
        b.obs_rect(db, 60, 6).done()
    b = G.vb("blit_blend_ignored_without_param", ["C-BLIT-1", "C-BLIT-3"],
             params=Params(DBUF_ENABLE=1, FONT_RAM_ENABLE=1, BLIT_BLEND_ENABLE=0))
    b.rand_region(sb, 512 * 3).rand_region(db, 512 * 3)
    b.blt(src_base=sb, dst_base=db, blend=(1, 0, 128)).push(op=4, addr=5, w=30, h=3).a("wait_idle")
    b.obs_rect(db + 5, 30, 3).done()
    b = G.vb("blit_key_and_blend", ["C-BLIT-5", "C-BLIT-2", "C-BLIT-3"])
    src = [keyc if i % 3 == 0 else rng.getrandbits(16) for i in range(512 * 3)]
    b.region(sb, src).rand_region(db, 512 * 3)
    b.blt(src_base=sb, dst_base=db, key=(1, keyc), blend=(1, 0, 100)).push(op=4, addr=0, w=90, h=3).a("wait_idle")
    b.obs_rect(db, 90, 3).done()
    # overlaps: A left (one command), B down (one command, MATCH), C down in chunks (several commands)
    base = 2 ** 23
    b = G.vb("blit_overlap_A_left", ["C-ORD-1", "C-BLIT-1"])
    b.rand_region(base, 512 * 12).blt(src_base=base + 1, dst_base=base, src_stride=512, dst_stride=512)
    b.push(op=4, addr=0, w=120, h=10).a("wait_idle").obs_rect(base, 122, 10).done()
    b = G.vb("blit_overlap_A_right", ["C-ORD-1", "C-BLIT-1"])
    b.rand_region(base, 512 * 12).blt(src_base=base, dst_base=base + 1, src_stride=512, dst_stride=512)
    b.push(op=4, addr=0, w=120, h=10).a("wait_idle").obs_rect(base, 122, 10).done()
    b = G.vb("blit_overlap_B_down_one_command", ["C-ORD-1", "C-ORD-2"])
    b.rand_region(base, 512 * 14).blt(src_base=base, dst_base=base + 512, src_stride=512, dst_stride=512)
    b.push(op=4, addr=0, w=50, h=10).a("wait_idle").obs_rect(base, 50, 12).done()
    b = G.vb("blit_overlap_C_down_in_chunks", ["C-ORD-1", "C-Q-1"])
    b.rand_region(base, 512 * 14).blt(src_base=base, dst_base=base, src_stride=512, dst_stride=512)
    for y in range(9, -1, -1):
        b.push(op=4, addr=512 * (y + 1), w=50, h=1, fg=(512 * y) >> 16, bg=(512 * y) & 0xFFFF)
    b.a("wait_idle").obs_rect(base, 50, 12).done()
    b = G.vb("blit_base_change_after_fence", ["C-ORD-4", "C-BLIT-1"])
    b.rand_region(sb, 512 * 2).rand_region(sb + 4096, 512 * 2).blt(src_base=sb, dst_base=db)
    b.push(op=4, addr=0, w=20, h=2).a("fence").blt(src_base=sb + 4096).push(op=4, addr=1024, w=20, h=2)
    b.a("wait_idle").obs_rect(db, 20, 4).done()
    b = G.vb("blit_base_change_racing_free", ["C-ORD-5"], compare="safety",
             note="sticky change while a BLIT is queued: result FREE; monitors only")
    b.rand_region(sb, 512 * 2).blt(src_base=sb, dst_base=db).push(op=4, addr=0, w=20, h=2)
    b.blt(src_base=sb + 4096, dst_base=db + 100).a("wait_idle").done()


def gen_sblit(G):
    G.set("V-SBLIT")
    sb = 2 ** 22
    sizes = [1, 2, 3, 42, 43, 63, 64, 127]
    for sx in range(4):
        for sy in range(4):
            b = G.vb("sblit_sx%d_sy%d" % (sx, sy), ["C-SBLIT-1", "C-SBLIT-2", "C-SBLIT-5"] +
                     (["C-SBLIT-3"] if 1 in (sx, sy) else []))
            b.rand_region(sb, 512 * 130).blt(src_base=sb, src_stride=512, dst_base=2 ** 23, dst_stride=512)
            for k, s in enumerate(sizes + [128, 200]):
                b.push(op=6, addr=65536 * (k % 8), w=s, h=min(s, 120), sx=sx, sy=sy, fg=0, bg=512 * k)
                if k % 8 == 7:
                    b.a("wait_idle")
            b.a("wait_idle")
            for k in range(3):
                b.obs_rect(2 ** 23 + 65536 * k, 12, 12)
            b.done()
    b = G.vb("sblit_both_clamps_60_at_3x", ["C-SBLIT-1", "C-SBLIT-2"])
    b.rand_region(sb, 512 * 60).blt(src_base=sb, dst_base=2 ** 23).push(op=6, addr=0, w=60, h=60, sx=3, sy=3)
    b.a("wait_idle").obs_rect(2 ** 23, 127, 127, cap=4).obs(2 ** 23 + 512 * 127, 130).done()
    b = G.vb("sblit_key_blend_no_effect", ["C-SBLIT-4"])
    src = [0x07E0 if i % 2 else 0x1234 for i in range(512 * 20)]
    b.region(sb, src).blt(src_base=sb, dst_base=2 ** 23, key=(1, 0x07E0), blend=(1, 1, 128))
    b.push(op=6, addr=0, w=20, h=20, sx=2, sy=2).a("wait_idle").obs_rect(2 ** 23, 40, 40, cap=6).done()
    b = G.vb("sblit_burst_page_cross", ["C-SBLIT-5", "C-MEM-6"])
    b.rand_region(sb + 1000, 512 * 5).blt(src_base=sb + 1000, dst_base=2 ** 23)
    b.push(op=6, addr=0, w=60, h=5, sx=2, sy=0).a("wait_idle").obs_rect(2 ** 23, 120, 5).done()
    b = G.vb("sblit_burst_top_of_2p25", ["C-SBLIT-5"])
    top = (1 << 25) - 512 * 4
    b.rand_region(top, 512 * 4).blt(src_base=top, dst_base=2 ** 23).push(op=6, addr=0, w=100, h=4, sx=0, sy=3)
    b.a("wait_idle").obs_rect(2 ** 23, 100, 12).done()
    b = G.vb("sblit_stride0", ["C-SBLIT-5", "C-SBLIT-1"])
    b.rand_region(sb, 64).blt(src_base=sb, src_stride=0, dst_base=2 ** 23).push(op=6, addr=0, w=30, h=10, sx=3, sy=2)
    b.a("wait_idle").obs_rect(2 ** 23, 90, 20, cap=5).done()
    b = G.vb("sblit_self_overlap_one_row_down", ["C-ORD-1", "C-SBLIT-1"])
    b.rand_region(sb, 512 * 30).blt(src_base=sb, src_stride=512, dst_base=sb + 512, dst_stride=512)
    b.push(op=6, addr=0, w=20, h=10, sx=2, sy=2).a("wait_idle").obs_rect(sb, 40, 21).done()


def gen_cblit(G):
    G.set("V-CBLIT")
    sb, db = 2 ** 22, 2 ** 23
    for ri in (0, 1, 200, 255):
        b = G.vb("cblit_reindex_%d" % ri, ["C-CBLIT-1" if ri == 0 else "C-CBLIT-2", "C-CBLIT-3", "C-BLIT-6"])
        b.rand_region(sb, 512 * 8).blt(src_base=sb, dst_base=db, reindex=ri, key=(1, 0x0012), blend=(1, 2, 77))
        b.push(op=7, addr=0, w=127, h=8).push(op=7, addr=512 * 10, w=1, h=1).a("wait_idle")
        b.obs_rect(db, 127, 8).obs(db + 512 * 10, 2).done()
    b = G.vb("cblit_no_clip_offscreen", ["C-CBLIT-3"])
    b.rand_region(sb, 512 * 3).blt(src_base=sb, dst_base=db).push(op=7, addr=512 * 2 + 380, w=60, h=3)
    b.a("wait_idle").obs_rect(db + 512 * 2 + 380, 60, 3).done()
    b = G.vb("cblit_uninitialised_clut_free", ["C-CBLIT-4"], compare="safety", clut=False,
             note="CLUT never written: the output is FREE; monitors only")
    b.rand_region(sb, 512).blt(src_base=sb, dst_base=db).push(op=7, addr=0, w=50, h=1).a("wait_idle").done()
    b = G.vb("cblit_clut_written_by_mmio", ["C-CBLIT-1", "C-ORD-4"], clut=False)
    b.w(R["CLUT_IDX"], 250)
    for i in range(256):
        b.w(R["CLUT_DATA"], (i * 0x0101 + 0x2468) & 0xFFFF)
    b.region(sb, list(range(256))).blt(src_base=sb, dst_base=db).push(op=7, addr=0, w=127, h=2)
    b.a("wait_idle").obs_rect(db, 127, 2).done()
    b = G.vb("cblit_burst_param_0", ["C-PAR-1", "C-CBLIT-1"], params=TAU(CBLIT_BURST=0))
    b.rand_region(sb, 512 * 4).blt(src_base=sb, dst_base=db).push(op=7, addr=0, w=100, h=4).a("wait_idle")
    b.obs_rect(db, 100, 4).done()


def gen_rrect(G):
    G.set("V-RRECT")
    tables = dict(zero=[0] * 16, monotone=list(range(16)), helios_like=[0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 6, 6, 7, 8, 9])
    for tn, t in tables.items():
        b = G.vb("rrect_sweep_%s" % tn, ["C-RRECT-1", "C-RRECT-2"], note="helios_like is a stand-in table (G8 data "
                                                                          "not in the clean room)")
        b.corners(t)
        for k, r in enumerate(list(range(16)) + [16, 64, 127]):
            A = 512 * (40 * (k // 8)) + 50 * (k % 8)
            b.push(op=8, addr=A, w=40, h=34, glyph=r, fg=0xFFFF, bg=0x0841)
        b.a("wait_idle").obs_rect(0, 400, 120, margin=0, cap=1000).done()
    b = G.vb("rrect_domain_edges", ["C-RRECT-1", "C-GEN-1"])
    b.corners(list(range(16)))
    b.push(op=8, addr=512 * 10, w=15, h=15, glyph=15, fg=1, bg=2)     # r = h, cuts <= w
    b.push(op=8, addr=512 * 10 + 30, w=1, h=1, glyph=1, fg=3, bg=4)
    b.push(op=8, addr=512 * 10 + 60, w=0, h=9, glyph=3, fg=5, bg=6)
    b.push(op=8, addr=512 * 30, w=511, h=2, glyph=0, fg=7, bg=8)
    b.a("wait_idle").obs_rect(512 * 10, 80, 16).obs_rect(512 * 30, 511, 2).done()
    b = G.vb("rrect_ood_r_gt_h_free", ["C-RRECT-1", "C-GEN-2"], compare="safety")
    b.corners([31] * 16).push(op=8, addr=512 * 50, w=6, h=3, glyph=12, fg=1, bg=2).a("wait_idle").done()
    b = G.vb("rrect_dbuf_buf1", ["C-RRECT-1", "C-DBUF-1"])
    b.corners(list(range(16))).a("dbuf_cpu", 1).push(op=8, addr=512 * 350 + 2, w=30, h=20, glyph=6, fg=9, bg=10)
    b.a("wait_idle").obs_rect(BUF1 + 512 * 350 + 2, 30, 10).obs_rect(512 * 360 + 2, 30, 10).done()


def gen_corners(G):
    G.set("V-CORN")
    P = TAU(FEAT_CORNERS=1)
    b = G.vb("corn_gallery_case_r2_10x6", ["C-CORN-1"], params=P)
    t = [0] * 16
    t[1], t[2] = 0, 1
    b.corners(t).rand_region(0, 512 * 8).push(op=10, addr=0, w=10, h=6, glyph=2, fg=0xFFFF, bg=0x0000)
    b.push(op=1, addr=512 * 7, w=5, h=1, fg=0x1111).a("wait_idle").obs_rect(0, 10, 6, margin=1).done()
    b = G.vb("corn_gallery_case_r3_20x9", ["C-CORN-1"], params=P)
    t = [0] * 16
    t[1], t[2], t[3] = 0, 1, 3
    b.corners(t).rand_region(0, 512 * 10).push(op=10, addr=0, w=20, h=9, glyph=3, fg=0xFFFF, bg=0x0000)
    b.a("wait_idle").obs_rect(0, 20, 9).done()
    b = G.vb("corn_gallery_r2_r3_combined", ["C-CORN-1"], params=P, note="Gallery's four cases are not in the clean "
                                                                        "room; the two quoted cases plus 2 stand-ins")
    t = [0, 0, 1, 3, 4, 5, 5, 6, 6, 7, 7, 8, 8, 9, 9, 10]
    b.corners(t).rand_region(0, 512 * 60)
    for k, (w, h, r) in enumerate([(10, 6, 2), (20, 9, 3), (40, 30, 8), (64, 40, 15)]):
        b.push(op=10, addr=70 * k, w=w, h=h, glyph=r, bg=0)
    b.push(op=10, addr=512 * 45, w=30, h=10, glyph=127, bg=0).push(op=10, addr=512 * 45 + 40, w=0, h=10, glyph=3)
    b.push(op=10, addr=512 * 45 + 80, w=10, h=10, glyph=0, bg=0)
    b.a("wait_idle").obs_rect(0, 300, 56, margin=0, cap=1000).done()
    b = G.vb("corn_feature_off_noop", ["C-CORN-1", "C-OP-1"])
    b.corners(t).push(op=10, addr=0, w=40, h=30, glyph=8, bg=0).a("wait_idle").obs_rect(0, 40, 30, cap=3).done()


def gen_dsb(G):
    G.set("V-DSB")
    P = TAU(FEAT_DSBLIT=1)
    sb, db = 2 ** 22, 2 ** 23
    cases = [(96, 12, 1, 0), (120, 120, 2, 2), (160, 120, 0, 0), (100, 75, 3, 3), (64, 64, 1, 1), (200, 150, 2, 1),
             (48, 36, 0, 3)]
    for ss in (512, 1023):
        b = G.vb("dsb_seven_cases_stride%d" % ss, ["C-DSB-1", "C-DSB-3"], params=P,
                 note="Gallery's seven parameter sets are not in the clean room; stand-ins of the same shape")
        b.rand_region(sb, ss * 202).blt(src_base=sb, src_stride=ss, dst_base=db, dst_stride=512)
        for k, (w, h, sx, sy) in enumerate(cases):
            b.push(op=11, addr=65536 * k, w=w, h=h, sx=sx, sy=sy)
        b.a("wait_idle")
        for k in range(7):
            b.obs_rect(db + 65536 * k, 10, 8)
        b.done()
    b = G.vb("dsb_extents_edges", ["C-DSB-1", "C-GEN-1"], params=P)
    b.rand_region(sb, 512 * 300).blt(src_base=sb, dst_base=db)
    for k, (w, h) in enumerate([(1, 1), (2, 2), (4, 4), (168, 168), (170, 3), (400, 300), (0, 5)]):
        b.push(op=11, addr=65536 * k, w=w, h=h, sx=0, sy=0)
    b.a("wait_idle").obs_rect(db + 65536 * 3, 127, 4).obs_rect(db + 65536 * 5, 127, 127, cap=3).done()
    b = G.vb("dsb_key_blend_ignored", ["C-DSB-2"], params=P)
    b.region(sb, [0x07E0 if i % 3 else 0xFFFF for i in range(512 * 40)])
    b.blt(src_base=sb, dst_base=db, key=(1, 0x07E0), blend=(1, 0, 10)).push(op=11, addr=0, w=40, h=40, sx=2, sy=2)
    b.a("wait_idle").obs_rect(db, 20, 20).done()
    b = G.vb("dsb_self_overlap", ["C-DSB-1", "C-ORD-1"], params=P)
    b.rand_region(sb, 512 * 40).blt(src_base=sb, dst_base=sb + 512).push(op=11, addr=0, w=30, h=30, sx=1, sy=1)
    b.a("wait_idle").obs_rect(sb, 30, 31).done()
    b = G.vb("dsb_feature_off_noop", ["C-OP-1"])
    b.rand_region(sb, 512 * 4).blt(src_base=sb, dst_base=db).push(op=11, addr=0, w=40, h=4, sx=2, sy=2)
    b.a("wait_idle").obs_rect(db, 20, 2).done()


def gen_fence(G):
    G.set("V-FENCE")
    b = G.vb("fence_alone", ["C-FENCE-1", "C-RET-1", "C-IDLE-1", "C-IDLE-2"])
    b.requirement = "C-IDLE-2: on the functional stub the fence shows within 12 clk_sys and idle after a 1x1 RECT within 20"
    b.r(R["GFX_STATUS"]).push(op=9).r(R["GFX_STATUS"]).r(R["FB_GO"]).a("wait_idle").r(R["GFX_FENCE"])
    b.r(R["GFX_STATUS"]).push(op=1, addr=0, w=1, h=1, fg=5).r(R["FB_GO"]).a("wait_idle").r(R["FB_GO"]).obs(0, 2).done()
    b = G.vb("fence_after_each_class", ["C-FENCE-1", "C-RET-1", "C-Q-1"], params=TAU(FEAT_CORNERS=1, FEAT_DSBLIT=1))
    b.font(rand_font(G.rng)).corners(list(range(16))).rand_region(2 ** 22, 512 * 20)
    b.blt(src_base=2 ** 22, dst_base=2 ** 23)
    for op in range(16):
        b.push(op=op, addr=512 * 10 * op, w=20, h=5, fg=op * 0x1111, bg=3, glyph=0x41).push(op=9)
        b.r(R["GFX_FENCE"]).a("step", 1000).r(R["GFX_FENCE"])
    b.a("wait_idle").r(R["GFX_FENCE"]).done()
    b = G.vb("fence_50_in_a_row", ["C-FENCE-1"])
    b.push(op=9, repeat=50).r(R["GFX_FENCE"]).a("wait_idle").r(R["GFX_FENCE"]).r(R["GFX_STATUS"]).done()
    b = G.vb("fence_among_300_unavailable", ["C-FENCE-1", "C-Q-3", "C-RET-1"])
    b.a("mem_available", 0)
    for i in range(300):
        b.push(op=9 if i % 3 == 0 else 1, addr=i, w=1, h=1, fg=i)
    b.r(R["GFX_FENCE"]).r(R["GFX_COUNTS"]).a("mem_available", 1).a("wait_idle").r(R["GFX_FENCE"]).obs(0, 300).done()
    b = G.vb("fence_count_wraps_32", ["C-FENCE-1"], note="wrap not reachable in a vector; count of 1,000 checked")
    b.push(op=9, repeat=255).a("wait_idle").push(op=9, repeat=255).a("wait_idle").push(op=9, repeat=255)
    b.a("wait_idle").push(op=9, repeat=235).a("wait_idle").r(R["GFX_FENCE"]).done()


def gen_esc(G):
    G.set("V-ESC")
    for cfg, p in (("off", TAU()), ("on", TAU(FEAT_CORNERS=1, FEAT_DSBLIT=1, FEAT_ESC=1))):
        b = G.vb("esc_ops_10_15_%s" % cfg, ["C-ESC-1", "C-OP-1"], params=p)
        b.rand_region(0, 512 * 4).corners([0] + [1] * 15).blt(src_base=0, dst_base=512 * 64)
        for op in (12, 13, 14, 15):
            for sub in (0, 1, 63):
                b.push(op=op, addr=1, w=5, h=2, fg=0x1234, bg=0, glyph=2, subop=sub)
        if cfg == "off":
            b.push(op=10, addr=1, w=5, h=2, glyph=2).push(op=11, addr=1, w=8, h=8, sx=2, sy=2)
        b.r(R["GFX_STATUS"]).a("wait_idle").r(R["GFX_STATUS"]).obs_rect(0, 10, 4).done()
    b = G.vb("esc_via_fb_go_0x4007", ["C-ESC-1", "C-IF-1"], params=TAU(FEAT_ESC=1))
    b.w(R["FB_ADDR"], 0).w(R["FB_SIZE"], 5 | 2 << 9).w(R["FB_COLOR"], 0xFFFF)
    for sub in (0, 1, 63):
        b.w(R["FB_GO"], 0x4007 | sub << 17)
    b.a("wait_idle").r(R["GFX_STATUS"]).obs_rect(0, 5, 2).done()


def gen_dbuf(G):
    G.set("V-DBUF")
    rng = G.rng
    b = G.vb("dbuf_every_frame_cmd_buf1_straddle", ["C-DBUF-1", "C-DBUF-4"], params=TAU(FEAT_CORNERS=1))
    b.rand_region(512 * 340, 512 * 40).rand_region(BUF1 + 512 * 340, 512 * 40).font(rand_font(rng))
    b.corners(list(range(16))).a("dbuf_cpu", 1)
    b.push(op=0, addr=512 * 359 + 5, w=20, fg=1)
    b.push(op=1, addr=512 * 355 + 30, w=10, h=10, fg=2)
    b.push(op=5, addr=512 * 355 + 50, w=4, h=10, fg=3, bg=4, glyph=3)
    b.push(op=2, addr=512 * 352 + 70, glyph=0x41, fg=0xFFFF, bg=0)
    b.push(op=3, addr=512 * 355 + 100, w=10, h=10, fg=0, bg=512 * 352 + 200)
    b.push(op=8, addr=512 * 355 + 130, w=12, h=10, glyph=3, fg=5, bg=6)
    b.push(op=10, addr=512 * 355 + 150, w=12, h=10, glyph=3, bg=7)
    b.a("wait_idle")
    for base in (512 * 350, BUF1 + 512 * 350):
        b.obs(base, 512 * 22)
    b.done()
    b = G.vb("dbuf_row_at_359x512_plus_500_moves_whole", ["C-DBUF-1", "C-DBUF-4"])
    b.a("dbuf_cpu", 1).push(op=1, addr=512 * 359 + 500, w=40, h=2, fg=0xABCD).a("wait_idle")
    b.obs(512 * 359 + 490, 600).obs(BUF1 + 512 * 359 + 490, 600).done()
    b = G.vb("dbuf_blit_class_never_offset", ["C-DBUF-1"])
    b.rand_region(2 ** 22, 512 * 4).blt(src_base=2 ** 22, dst_base=0).a("dbuf_cpu", 1)
    b.push(op=4, addr=512 * 10, w=30, h=4).push(op=7, addr=512 * 20, w=30, h=2).push(op=6, addr=512 * 30, w=10, h=2)
    b.a("wait_idle").obs_rect(512 * 10, 30, 30).obs_rect(BUF1 + 512 * 10, 30, 30).done()
    for n in (0, 1, 2):
        b = G.vb("dbuf_flips_%d_before_edge" % n, ["C-DBUF-2", "C-FILL-5", "C-FILL-1"])
        b.region(512 * 5, [0x1111] * 400).region(BUF1 + 512 * 5, [0x2222] * 400)
        for _ in range(n):
            b.w(R["DBUF_DISP"], 1)
        b.r(R["DBUF_DISP"]).a("fill", 5).a("vblank").r(R["DBUF_DISP"]).a("fill", 5).a("vblank").r(R["DBUF_DISP"])
        b.a("fill", 5).obs_lb(512, 400).done()
    b = G.vb("dbuf_change_while_tall_rect_queued", ["C-DBUF-4", "C-ORD-5"],
             note="which rows the racing change catches is timing (FREE); every row is whole in one buffer")
    b.push(op=1, addr=512 * 10 + 100, w=50, h=200, fg=0x7E7E).a("step", 37).a("dbuf_cpu", 1).a("wait_idle")
    b.v["row_whole"] = [512 * 10 + 100, 50, 200, 0x7E7E]
    b.free_crc = True
    b.done()
    b = G.vb("dbuf_cpu_after_fence", ["C-ORD-4", "C-DBUF-1"])
    b.push(op=1, addr=512 * 10, w=10, h=3, fg=1).a("fence").a("dbuf_cpu", 1).push(op=1, addr=512 * 20, w=10, h=3, fg=2)
    b.a("wait_idle").obs_rect(512 * 10, 10, 13).obs_rect(BUF1 + 512 * 10, 10, 13).done()
    b = G.vb("dbuf_reset_with_displayed_1_free", ["C-DBUF-3", "C-RST-1"])
    b.w(R["DBUF_DISP"], 1).a("vblank").r(R["DBUF_DISP"]).a("reset").r(R["DBUF_DISP"], free=True)
    b.free_status |= {"dbuf_disp_buf", "dbuf_flip_pending"}
    b.done()
    b = G.vb("dbuf_disabled_inputs_ignored", ["C-REG-3", "C-DBUF-1"], params=Params(BLIT_BLEND_ENABLE=1))
    b.a("dbuf_cpu", 1).w(R["DBUF_DISP"], 1).a("vblank").r(R["DBUF_CPU"]).r(R["DBUF_DISP"])
    b.push(op=1, addr=512 * 10, w=10, h=2, fg=3).a("wait_idle").obs_rect(512 * 10, 10, 2).obs(BUF1 + 512 * 10, 10)
    b.done()


def gen_fill(G):
    G.set("V-FILL")
    rng = G.rng

    def marks(b, lines):
        for n in lines:
            b.rand_region(512 * n, 512).rand_region(BUF1 + 512 * n, 512)
    for disp in (0, 1):
        for n in (0, 1, 358, 359, 360, 600, 1023):
            b = G.vb("fill_line%d_disp%d" % (n, disp), ["C-FILL-1", "C-FILL-4", "C-FILL-5", "C-MEM-7"])
            marks(b, [n])
            if disp:
                b.w(R["DBUF_DISP"], 1).a("vblank")
            b.a("fill", n).obs_lb((n & 1) << 9, 400).obs_lb(((n & 1) ^ 1) << 9, 400).r(R["GFX_STATUS"])
            b.done()
    b = G.vb("fill_512_words_ab_build", ["C-FILL-1", "C-PAR-2"], params=TAU(FILL_WORDS=512))
    marks(b, [7])
    b.a("fill", 7).obs_lb(512, 512).done()
    for cls, push in (("rect", dict(op=1, addr=512 * 50, w=511, h=300, fg=0x1111)),
                      ("char", dict(op=2, addr=512 * 20, glyph=0x41, sx=3, sy=3, fg=0xFFFF, bg=0)),
                      ("blit", dict(op=4, addr=0, w=127, h=100)),
                      ("sblit", dict(op=6, addr=0, w=40, h=40, sx=3, sy=3)),
                      ("cblit", dict(op=7, addr=0, w=127, h=100)),
                      ("copy", dict(op=3, addr=512 * 200, w=127, h=100, bg=512 * 30)),
                      ("rrect", dict(op=8, addr=512 * 50, w=300, h=100, glyph=8, fg=1, bg=2))):
        b = G.vb("fill_during_long_%s" % cls, ["C-FILL-2", "C-FILL-3", "C-FILL-6", "C-VIEW-3"])
        b.requirement = "C-FILL-2: fill read request within one engine request + 256 cycles; <= 600 cycles on the stub"
        b.font(rand_font(rng)).corners(list(range(16))).rand_region(2 ** 22, 512 * 100)
        b.blt(src_base=2 ** 22, dst_base=2 ** 23)
        b.push(**push).a("step", 23).a("fill", 10).a("step", 3).a("fill", 11).a("step", 50).a("fill", 12)
        b.a("wait_idle").a("fill", 13).obs_lb(512, 400)
        b.free_regions = False
        b.done()
    b = G.vb("fill_two_close_requests", ["C-FILL-3", "C-FILL-1"])
    marks(b, [20, 21, 30])
    b.push(op=1, addr=512 * 400, w=511, h=300, fg=0x2222).a("mem_available", 0).a("fill", 20).a("fill", 21)
    b.a("fill", 30).a("fill", 30).a("mem_available", 1).a("wait_idle").obs_lb(0, 400).obs_lb(512, 400)
    b.v["note"] = "n, n+1 then n, n: all served in order (the model serves duplicate lines twice; merging allowed)"
    b.v["fills_merge_ok"] = True
    b.free_status |= {"fill_done_inc"}
    b.done()
    b = G.vb("fill_three_back_to_back", ["C-FILL-3"])
    marks(b, [100, 101, 102])
    b.a("mem_available", 0).a("fill", 100).a("fill", 101).a("fill", 102).a("mem_available", 1)
    b.obs_lb(0, 400).obs_lb(512, 400).done()
    b = G.vb("fill_two_during_511x300_rect", ["C-FILL-3", "C-FILL-6"])
    b.push(op=1, addr=512 * 360, w=511, h=300, fg=0x3333).a("step", 10).a("fill", 40).a("fill", 41).a("step", 10)
    b.a("fill", 42).a("wait_idle").a("fill", 43).obs_lb(512, 400).done()
    b = G.vb("fill_seen_and_done", ["C-FILL-1", "C-FILL-4"])
    b.r(R["GFX_STATUS"]).a("fill", 77).a("fill", 78).done()


def gen_stat(G):
    G.set("V-STAT")
    b = G.vb("stat_300_unavailable_before_first_push", ["C-Q-2", "C-Q-3", "C-Q-4", "C-IDLE-1"])
    b.a("mem_available", 0)
    for k in range(300):
        b.push(op=1, addr=k, w=1, h=1, fg=k)
        if k in (0, 100, 253, 254, 255, 299):
            b.r(R["GFX_STATUS"]).r(R["FB_GO"])
    b.r(R["GFX_COUNTS"]).a("mem_available", 1).a("wait_idle").r(R["GFX_STATUS"]).r(R["GFX_COUNTS"]).obs(0, 300).done()
    b = G.vb("stat_one_dispatched_256_in_engine", ["C-Q-2", "C-Q-3"])
    b.push(op=1, addr=0, w=1, h=1, fg=0xAAAA).a("dispatch").a("mem_available", 0)
    for k in range(1, 300):
        b.push(op=1, addr=k, w=1, h=1, fg=k)
    b.r(R["GFX_STATUS"]).r(R["GFX_COUNTS"]).r(R["FB_GO"]).a("mem_available", 1).a("wait_idle").obs(0, 300).done()
    b = G.vb("stat_free_counting", ["C-Q-4", "C-Q-2"])
    b.a("mem_available", 0)
    for k in (1, 2, 5, 50):
        b.push(op=9, repeat=k).r(R["GFX_STATUS"])
    b.a("mem_available", 1).a("step", 1).r(R["GFX_STATUS"]).a("wait_idle").r(R["GFX_STATUS"]).done()
    b = G.vb("stat_overflow_saturates", ["C-Q-3"])
    b.a("mem_available", 0).push(op=9, repeat=255 + 65535 + 300).r(R["GFX_COUNTS"]).a("mem_available", 1)
    b.a("wait_idle").r(R["GFX_COUNTS"]).r(R["GFX_FENCE"]).done()
    b = G.vb("stat_fb_stall_counter", ["C-Q-2"], note="FB_STALL is a SoC counter of clk_sys cycles while full")
    b.a("mem_available", 0).push(op=9, repeat=255).a("sys_cycles", 1000).r(R["FB_STALL"]).a("mem_available", 1)
    b.a("wait_idle").a("sys_cycles", 50).r(R["FB_STALL"]).a("cpu_reset").r(R["FB_STALL"]).done()
    b = G.vb("stat_idle_with_inflight", ["C-IDLE-1", "C-RET-1"])
    b.push(op=1, addr=0, w=100, h=100, fg=1).a("dispatch").r(R["GFX_STATUS"]).a("step", 5).r(R["FB_GO"])
    b.a("wait_idle").r(R["FB_GO"]).done()
    b = G.vb("stat_queue_entry_fields_extremes", ["C-Q-5", "C-Q-1"], params=TAU(FEAT_ESC=1))
    b.a("mem_available", 0).font(rand_font(G.rng))
    for k in range(255):
        b.push(op=[1, 5, 2, 0][k % 4], addr=(k * 2053 + 0x40000) & 0x7FFFF, w=511 if k % 2 else 1,
               h=(k % 5) + 1, fg=0xFFFF - k, bg=k * 257, glyph=127 - (k % 128), glyph_hi=3, sx=0, sy=0,
               subop=63, rev=1)
    b.a("mem_available", 1).a("wait_idle").free_crc = False
    b.obs(0x40000, 512 * 8).done()
    b = G.vb("stat_late_lines_passthrough", ["C-Q-3"], note="GFX_COUNTS[31:16] comes from the scan-out")
    b.a("late_lines", 3).r(R["GFX_COUNTS"]).done()


def gen_rst(G):
    G.set("V-RST")
    b = G.vb("rst_full_queue", ["C-RST-1", "C-RST-5", "C-RET-1"])
    b.a("mem_available", 0).push(op=1, addr=0, w=5, h=5, fg=1, repeat=300).r(R["GFX_STATUS"]).r(R["GFX_COUNTS"])
    b.a("reset").r(R["GFX_STATUS"]).r(R["GFX_COUNTS"]).r(R["GFX_FENCE"]).a("mem_available", 1).a("wait_idle")
    b.push(op=9).a("wait_idle").r(R["GFX_FENCE"]).obs_rect(0, 5, 5).done()
    b = G.vb("rst_fill_state_kept", ["C-RST-4", "C-RST-1"])
    b.rand_region(512 * 9, 512).a("fill", 9).a("reset").obs_lb(512, 400)
    b.done()
    for cls, push in (("rect", dict(op=1, addr=512 * 20, w=200, h=100, fg=0x1)),
                      ("blit", dict(op=4, addr=0, w=100, h=50)), ("char", dict(op=2, addr=0, glyph=0x41)),
                      ("sblit", dict(op=6, addr=0, w=40, h=40, sx=2, sy=2))):
        b = G.vb("rst_during_%s" % cls, ["C-RST-2", "C-RST-1", "C-RST-3"],
                 note="the abandoned command's partial writes are FREE; the next command is exact")
        b.rand_region(2 ** 22, 512 * 50).blt(src_base=2 ** 22, dst_base=2 ** 23, key=(1, 5))
        b.push(**push).push(op=9).a("step", 7).a("reset").r(R["GFX_STATUS"]).r(R["GFX_FENCE"])
        b.push(op=4, addr=512 * 300, w=10, h=2).a("wait_idle").obs_rect(2 ** 23 + 512 * 300, 10, 2)
        b.free_crc = True
        b.done()
    b = G.vb("rst_sticky_and_memories_kept", ["C-RST-3", "C-RST-5"])
    b.rand_region(2 ** 22, 512 * 4).blt(src_base=2 ** 22, dst_base=2 ** 23, reindex=9).corners([0] + [2] * 15)
    b.a("reset").a("cpu_reset").push(op=7, addr=0, w=20, h=2).push(op=8, addr=512 * 100, w=10, h=10, glyph=1, fg=1)
    b.a("wait_idle").obs_rect(2 ** 23, 20, 2).obs_rect(512 * 100, 10, 10).done()
    b = G.vb("rst_cpu_reset_clears_fb_registers", ["C-RST-5", "C-IF-1"])
    b.w(R["FB_ADDR"], 512 * 10).w(R["FB_SIZE"], 10 | 3 << 9).w(R["FB_COLOR"], 0x5555).w(R["FB_GO"], 1)
    b.a("cpu_reset").w(R["FB_GO"], 1).a("wait_idle").r(R["GFX_STATUS"]).obs_rect(512 * 10, 10, 3).obs(0, 4).done()
    b = G.vb("reg_selector_7_and_wrap", ["C-REG-1"])
    b.rand_region(2 ** 22, 512).w(R["BLT_IDX"], 7).w(R["BLT_DATA"], 3)    # selector 7: REINDEX = 3, then 0
    b.w(R["BLT_DATA"], 2 ** 22).w(R["BLT_DATA"], 512).w(R["BLT_DATA"], 2 ** 23).w(R["BLT_DATA"], 512)
    b.push(op=7, addr=0, w=40, h=1).a("wait_idle").obs(2 ** 23, 40).done()
    b = G.vb("reg_font_loads_4097", ["C-REG-2"])
    b.w(R["FONT_CTRL"], 1).r(R["FONT_CTRL"]).w(R["FONT_DATA"], 0x12345678, 4097 * M.FONT_RAM_WORDS)
    b.r(R["FONT_CTRL"]).w(R["FONT_DATA"], 1, 10).r(R["FONT_IDX"]).w(R["FONT_IDX"], 7000).r(R["FONT_IDX"])
    b.w(R["FONT_IDX"], 6111).r(R["FONT_IDX"]).w(R["FONT_CTRL"], 1).r(R["FONT_IDX"]).done()
    b = G.vb("reg_clut_and_corner_index_wrap", ["C-REG-1", "C-RST-3"], params=TAU(FEAT_CORNERS=1), clut=False)
    b.w(R["CLUT_IDX"], 255).w(R["CLUT_DATA"], 0xAAAA).w(R["CLUT_DATA"], 0xBBBB)
    b.w(R["RC_IDX"], 15).w(R["RC_DATA"], 7).w(R["RC_DATA"], 0).w(R["RC_DATA"], 3).w(R["RC_DATA"], 0x3F)
    b.region(2 ** 22, [255, 0]).blt(src_base=2 ** 22, dst_base=2 ** 23).push(op=7, addr=0, w=2, h=1)
    b.push(op=10, addr=512 * 50, w=20, h=6, glyph=2, bg=0x1234).a("wait_idle").obs(2 ** 23, 2).obs_rect(512 * 50, 20, 6)
    b.done()
    b = G.vb("reg_text_mode_reads", ["C-REG-3", "C-ORD-4"], params=Params())
    b.w(R["TEXT_MODE"], 1).r(R["TEXT_MODE"]).r(R["DBUF_CPU"]).r(R["FONT_CTRL"]).r(R["DBUF_DISP"])
    b.r(R["BLT_DATA"]).r(R["FB_ADDR"]).done()


def gen_view(G):
    G.set("V-VIEW")
    for dbl in (0, 1):
        b = G.vb("view_frame_dbl%d" % dbl, ["C-VIEW-1", "C-VIEW-2", "C-DBL-1", "C-VIEW-3", "C-IF-5", "C-SOC-1"],
                 params=GAL())
        base = 3 * 2 ** 20 + 77
        b.rand_region(base, 1200 * 12).rand_region(512 * 4, 512 * 2)
        b.a("fill", 4).w(R["VIEW_BASE"], base).w(R["VIEW_STRIDE"], 1200).w(R["VIEW_CTRL"], dbl).w(R["VID_MODE"], 1)
        b.r(R["VID_MODE"]).a("fill", 5).a("vblank").r(R["VID_MODE"]).r(R["VIEW_CAPS"])
        for n in (0, 1, 2, 3, 7, 719):
            b.a("fill", n)
        b.obs_vlb(0, 1200).obs_vlb(2048, 1200).obs_lb(0, 400).obs_lb(512, 400).done()
    b = G.vb("view_base_stride_change_mid_frame", ["C-VIEW-1", "C-VIEW-2"], params=GAL())
    b.rand_region(2 ** 21, 2000 * 6).w(R["VIEW_BASE"], 2 ** 21).w(R["VIEW_STRIDE"], 2000).w(R["VID_MODE"], 1)
    b.a("vblank").a("fill", 2).w(R["VIEW_BASE"], 2 ** 21 + 5).w(R["VIEW_STRIDE"], 1999).a("fill", 3)
    b.obs_vlb(0, 1200).obs_vlb(2048, 1200).a("vblank").a("fill", 4).obs_vlb(0, 1200).done()
    b = G.vb("view_base_near_2p25", ["C-VIEW-6", "C-VIEW-2"], params=GAL())
    b.rand_region((1 << 25) - 600, 600).rand_region(0, 1200)
    b.w(R["VIEW_BASE"], (1 << 25) - 600).w(R["VID_MODE"], 1).a("vblank").a("fill", 0).obs_vlb(0, 1200).done()
    b = G.vb("view_line_words_2000_build", ["C-VIEW-6", "C-PAR-2"], params=GAL(VIEW_LINE_WORDS=2000))
    b.rand_region(4096, 2000 * 2).w(R["VIEW_BASE"], 4096).w(R["VIEW_STRIDE"], 2000).w(R["VID_MODE"], 1)
    b.a("vblank").a("fill", 1).obs_vlb(2048, 2000).done()
    b = G.vb("view_fill_during_command", ["C-VIEW-3", "C-VIEW-4"], params=GAL())
    b.requirement = "C-VIEW-4: line deadline 2,250 clk_sdram cycles; latency itself FREE"
    b.rand_region(2 ** 22, 1200 * 4).w(R["VIEW_BASE"], 2 ** 22).w(R["VID_MODE"], 1).a("vblank")
    b.push(op=1, addr=512 * 400, w=511, h=100, fg=1).a("step", 10).a("fill", 1).a("step", 10).a("fill", 2)
    b.a("wait_idle").obs_vlb(0, 1200).obs_vlb(2048, 1200).done()
    b = G.vb("view_mode_change_during_fill_free", ["C-VIEW-5"], params=GAL(), compare="safety")
    b.a("mem_available", 0).a("fill", 3).w(R["VID_MODE"], 1).a("vblank").a("mem_available", 1)
    b.free_fills = True
    b.free_status |= {"fill_done_line", "fill_done_inc"}
    b.done()
    b = G.vb("view_reset_clears_mode", ["C-VIEW-1", "C-RST-1"], params=GAL())
    b.w(R["VID_MODE"], 1).a("vblank").r(R["VID_MODE"]).a("reset").r(R["VID_MODE"]).rand_region(512 * 6, 400)
    b.a("fill", 6).obs_lb(0, 400).done()
    b = G.vb("view_disabled_block_reads_zero", ["C-IF-5"], params=TAU(SOC_DECODE_BITS=10))
    for off in ("VID_MODE", "VIEW_BASE", "VIEW_STRIDE", "VIEW_CAPS", "VIEW_CTRL"):
        b.w(R[off], 0xFFFFFFFF).r(R[off])
    b.done()


def gen_wide(G):
    G.set("V-WIDE")
    sb, db = 2 ** 22, 2 ** 23
    for wide in (1, 0):
        for op in (4, 3, 7):
            b = G.vb("wide%d_op%d" % (wide, op), ["C-WIDE-1" if wide else "C-BLIT-6", "C-WIDE-2", "C-GEN-2"],
                     params=TAU(FEAT_WIDE=wide), compare="exact" if wide else "safety")
            b.rand_region(sb, 512 * 16).rand_region(db, 512 * 16).rand_region(512 * 100, 512 * 16)
            b.blt(src_base=sb, dst_base=db)
            for k, w in enumerate((127, 128, 129, 255, 256, 400, 511)):
                if op == 3:
                    b.push(op=3, addr=512 * (300 + 2 * k), w=w, h=2, bg=512 * (100 + 2 * k))
                else:
                    b.push(op=op, addr=512 * 2 * k, w=w, h=2, bg=512 * 2 * k)
            b.a("wait_idle")
            b.obs(db, 512 * 14) if op != 3 else b.obs(512 * 300, 512 * 14)
            b.done()
    b = G.vb("wide_width_sweep_no_bad_request", ["C-WIDE-2"], params=TAU(), compare="safety")
    b.blt(src_base=sb, dst_base=db)
    for w in range(0, 512, 1):
        b.push(op=4, addr=0, w=w, h=1)
        if w % 200 == 199:
            b.a("wait_idle")
    b.a("wait_idle").done()
    for name, (dx, ss) in dict(key_blend_left=(-3, 512), right_inside_row=(5, 512), stride0=(0, 0)).items():
        b = G.vb("wide_%s" % name, ["C-WIDE-1", "C-ORD-1"], params=TAU(FEAT_WIDE=1))
        b.rand_region(sb - 64, 512 * 6).blt(src_base=sb, src_stride=ss, dst_base=sb + dx, dst_stride=512,
                                            key=(1, 0x1234) if "key" in name else (0, 0),
                                            blend=(1, 1, 0) if "key" in name else (0, 0, 0))
        b.push(op=4, addr=0, w=300, h=4).a("wait_idle").obs_rect(sb - 8, 316, 4).done()
    top = (1 << 25) - 512 * 3
    b = G.vb("wide_base_near_2p25", ["C-WIDE-1"], params=TAU(FEAT_WIDE=1))
    b.rand_region(top, 512 * 3).blt(src_base=top, dst_base=2 ** 23).push(op=7, addr=0, w=500, h=3).a("wait_idle")
    b.obs_rect(2 ** 23, 500, 3).done()


def gen_ovl(G):
    G.set("V-OVL")
    base = 2 ** 23 + 512 * 8
    moves = dict(left1=(-1, 0), right1=(1, 0), right5=(5, 0), up1=(0, -1), down1=(0, 1), down3=(0, 3))
    for ovl in (0, 1):
        for wide in (0, 1):
            for name, (dx, dy) in moves.items():
                for op in (3, 4):
                    rules = ["C-OVL-1", "C-OVL-2"] if ovl else ["C-ORD-1", "C-ORD-2", "C-OVL-2"]
                    b = G.vb("ovl%d_wide%d_%s_op%d" % (ovl, wide, name, op), rules,
                             params=TAU(FEAT_OVERLAP=ovl, FEAT_WIDE=wide))
                    if op == 3:
                        S = 512 * 100 + 50
                        A = S + dx + 512 * dy
                        b.rand_region(S - 512 * 4, 512 * 20).push(op=3, addr=A, w=64, h=12, fg=S >> 16, bg=S & 0xFFFF)
                        b.a("wait_idle").obs_rect(S - 512 * 4 - 8, 80, 20)
                    else:
                        b.rand_region(base - 512 * 4, 512 * 20)
                        b.blt(src_base=base, src_stride=512, dst_base=base + dx + 512 * dy, dst_stride=512,
                              key=(1, 0x0001) if name == "down3" else (0, 0),
                              blend=(1, 0, 200) if name == "down1" else (0, 0, 0))
                        b.push(op=4, addr=0, w=64, h=12).a("wait_idle").obs_rect(base - 512 * 4 - 8, 80, 20)
                    b.done()
    for ss, ds in ((511, 511), (513, 513), (512, 511)):
        b = G.vb("ovl1_blit_strides_%d_%d" % (ss, ds), ["C-OVL-1"], params=TAU(FEAT_OVERLAP=1),
                 compare="exact" if ss == ds else "safety")
        b.rand_region(base - 512 * 4, 512 * 20).blt(src_base=base, src_stride=ss, dst_base=base + ds * 2, dst_stride=ds)
        b.push(op=4, addr=0, w=64, h=12).a("wait_idle").obs_rect(base - 512 * 4, 80, 20).done()


def gen_rev(G):
    G.set("V-REV")
    base = 2 ** 23 + 512 * 8
    for op in (3, 4, 7):
        b = G.vb("rev_down_overlap_op%d" % op, ["C-REV-2", "C-IF-6"])
        b.rand_region(base - 512 * 4, 512 * 20).rand_region(512 * 96, 512 * 20)
        if op == 3:
            S = 512 * 100 + 50
            b.w(R["FB_ADDR"], S + 512 * 2).w(R["FB_SIZE"], 64 | 12 << 9).w(R["FB_COLOR"], (S & 0xFFFF) << 16 | S >> 16)
            b.w(R["FB_GO"], 3 | 1 << 23).a("wait_idle").obs_rect(S - 8, 80, 16)
        else:
            b.blt(src_base=base, dst_base=base + 512 * 2).push(op=op, addr=0, w=64, h=12, rev=1).a("wait_idle")
            b.obs_rect(base - 8, 80, 16)
        b.done()
    b = G.vb("rev_ignored_by_other_opcodes", ["C-REV-2", "C-REV-1"], params=TAU(FEAT_CORNERS=1, FEAT_DSBLIT=1))
    b.font(rand_font(G.rng)).corners(list(range(16))).rand_region(2 ** 22, 512 * 60)
    b.blt(src_base=2 ** 22, src_stride=512, dst_base=2 ** 22 + 512, dst_stride=512)
    for op, extra in ((0, {}), (1, {}), (2, dict(glyph=0x41)), (5, dict(glyph=3)), (8, dict(glyph=4)),
                      (10, dict(glyph=4)), (6, dict(sx=2, sy=2)), (11, dict(sx=2, sy=2)), (9, {})):
        b.push(op=op, addr=512 * 20 * (op + 1), w=20, h=10, fg=0xF0F0, bg=0x0F0F, rev=1, **extra)
    b.a("wait_idle")
    for op in (0, 1, 2, 5, 8, 10):
        b.obs_rect(512 * 20 * (op + 1), 20, 10)
    b.obs_rect(2 ** 22 + 512 * 20 * 7, 40, 22).obs_rect(2 ** 22 + 512 * 20 * 12, 20, 6).done()
    b = G.vb("rev_with_overlap_param", ["C-REV-2", "C-OVL-1"], params=TAU(FEAT_OVERLAP=1))
    b.rand_region(base, 512 * 20).blt(src_base=base + 512, dst_base=base).push(op=4, addr=0, w=64, h=12, rev=1)
    b.a("wait_idle").obs_rect(base, 64, 14).done()


def gen_cap(G):
    G.set("V-CAP")
    cfgs = dict(all_off=Params(), base=TAU(), corners=TAU(FEAT_CORNERS=1), dsblit=TAU(FEAT_DSBLIT=1),
                esc=TAU(FEAT_ESC=1), view=TAU(VIEW_ENABLE=1), view_dbl=TAU(VIEW_ENABLE=1, VIEW_DBL_EN=1), gallery=GAL(),
                corners_dsblit=TAU(FEAT_CORNERS=1, FEAT_DSBLIT=1), wide=TAU(FEAT_WIDE=1), overlap=TAU(FEAT_OVERLAP=1),
                wide_overlap=TAU(FEAT_WIDE=1, FEAT_OVERLAP=1), v_set=Params.named("V"))
    for name, p in cfgs.items():
        b = G.vb("cap_%s" % name, ["C-CAP-1"], params=p)
        b.r(R["GFX_STATUS"]).done()
    bad = dict(view_fill512=dict(VIEW_ENABLE=1, FILL_WORDS=512), view_lw_not_multiple=dict(VIEW_ENABLE=1, VIEW_LINE_WORDS=1000),
               view_lw_2400=dict(VIEW_ENABLE=1, VIEW_LINE_WORDS=2400), dbl_without_view=dict(VIEW_DBL_EN=1),
               fill_300=dict(FILL_WORDS=300), dark_17=dict(TEXT_W_DARK=[0] * 15 + [17]),
               light_17=dict(TEXT_W_LIGHT=[17] + [0] * 15))
    for name, kw in bad.items():
        rule = "C-PAR-3" if "17" in name else "C-PAR-2"
        b = G.vb("cap_illegal_%s" % name, [rule], params=dict(Params.DEFAULTS, **kw))
        b.v["params"]["TEXT_W_DARK"] = list(b.v["params"]["TEXT_W_DARK"])
        b.v["params"]["TEXT_W_LIGHT"] = list(b.v["params"]["TEXT_W_LIGHT"])
        b.done()
    b = G.vb("cap_fill512_without_view_elaborates", ["C-PAR-2"], params=TAU(FILL_WORDS=512, VIEW_LINE_WORDS=777))
    b.r(R["GFX_STATUS"]).done()
    b = G.vb("cap_view_without_40mhz_engine_elaborates", ["C-SOC-1"], params=TAU(VIEW_ENABLE=1))
    b.r(R["GFX_STATUS"]).done()
    b = G.vb("cap_cblit_burst_ignored", ["C-PAR-1"], params=TAU(CBLIT_BURST=7))
    b.rand_region(2 ** 22, 512 * 4).blt(src_base=2 ** 22, dst_base=2 ** 23).push(op=7, addr=0, w=100, h=4)
    b.a("wait_idle").obs_rect(2 ** 23, 100, 4).done()


def gen_if(G):
    G.set("V-IF")
    b = G.vb("if_fb_go_packing_all_ops", ["C-IF-1", "C-IF-6", "C-MAP-1"], params=TAU(FEAT_CORNERS=1, FEAT_DSBLIT=1))
    b.font(rand_font(G.rng)).corners(list(range(16))).rand_region(2 ** 22, 512 * 40).blt(src_base=2 ** 22,
                                                                                          dst_base=2 ** 23)
    for k, go in enumerate([0x0001, 0x0000, 0x0002 | 0x41 << 3, 0x0002 | 0x61 << 3 | 1 << 15 | 1 << 10 | 2 << 12,
                            0x0005 | 9 << 3 | 1 << 15, 0x0004, 0x0006 | 2 << 10 | 3 << 12, 0x0007, 0x4000 | 5 << 3,
                            0x4001, 0x4002 | 3 << 3, 0x4003 | 1 << 10 | 2 << 12, 0x4004, 0x4007, 0xFF000001]):
        b.w(R["FB_ADDR"], 0xFFF80000 | 512 * 30 * (k % 12) + 10).w(R["FB_SIZE"], 0xFFFC0000 | 20 | 10 << 9)
        b.w(R["FB_COLOR"], 0xABCD1234).w(R["FB_GO"], go).r(R["FB_GO"])
    b.a("wait_idle").r(R["GFX_FENCE"])
    for k in range(12):
        b.obs_rect(512 * 30 * k + 10, 24, 4, margin=0)
    b.done()
    b = G.vb("if_9bit_alias", ["C-IF-5", "C-IF-1"], note="9-bit decode: 0x200 + offset aliases onto offset")
    b.w(0x200 + R["FB_ADDR"], 512 * 3).w(0x200 + R["FB_SIZE"], 4 | 1 << 9).w(0x200 + R["FB_COLOR"], 0x7777)
    b.w(0x200 + R["FB_GO"], 1).a("wait_idle").r(0x200 + R["GFX_STATUS"]).r(R["VID_MODE"]).obs(512 * 3, 6).done()


def gen_mem(G):
    G.set("V-MEM")
    b = G.vb("mem_unavailable_then_available", ["C-MEM-2", "C-Q-2"],
             note="nothing dispatched while p0_available or sdram_init_complete is 0")
    b.a("mem_available", 0).push(op=1, addr=0, w=4, h=1, fg=9).a("step", 10).r(R["GFX_STATUS"]).obs(0, 4)
    b.a("mem_available", 1).a("wait_idle").r(R["GFX_STATUS"]).done()
    b = G.vb("mem_protocol_mixed_stream", ["C-MEM-1", "C-MEM-2", "C-MEM-3", "C-MEM-4", "C-MEM-5", "C-MEM-7",
                                           "C-MEM-8", "C-WIDE-2"],
             note="protocol-level properties (one at a time, exact lengths, wsrc one-cycle latency, end_burst) are "
                  "the bench monitor's; the model checks lengths 1..512, fill marking and word ceilings")
    b.requirement = "protocol monitor armed (plan 2.4); bad_req 0"
    rng = G.rng
    b.font(rand_font(rng)).rand_region(2 ** 22, 512 * 64).blt(src_base=2 ** 22, dst_base=2 ** 23, key=(1, 3))
    for k in range(60):
        op = rng.choice([0, 1, 2, 3, 4, 5, 6, 7, 8, 9])
        b.push(op=op, addr=rng.randrange(0, 512 * 300), w=rng.randrange(0, 128), h=rng.randrange(0, 40),
               fg=rng.getrandbits(16), bg=rng.randrange(0, 512 * 50), glyph=rng.getrandbits(7), sx=rng.getrandbits(2),
               sy=rng.getrandbits(2))
        if k % 10 == 0:
            b.a("fill", k)
    b.a("wait_idle").a("fill", 1).obs_lb(512, 400).done()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=lambda s: int(s, 0), default=DEFAULT_SEED)
    ap.add_argument("--out", default=os.path.join(os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..', '..', '..')), "work", "talos_v2_g1", "a", "vectors"))
    a = ap.parse_args()
    print("gen_vectors %s seed 0x%x" % (GEN_VERSION, a.seed))
    G = Gen(a.seed)
    for f in (gen_rect, gen_bar, gen_char, gen_copy, gen_blit, gen_sblit, gen_cblit, gen_rrect, gen_corners, gen_dsb,
              gen_fence, gen_esc, gen_dbuf, gen_fill, gen_stat, gen_rst, gen_view, gen_wide, gen_ovl, gen_rev, gen_cap,
              gen_if, gen_mem):
        f(G)
    G.write(a.out)
    n = sum(len(v) for v in G.sets.values())
    print("wrote %d vectors in %d files to %s" % (n, len(G.sets), a.out))


if __name__ == "__main__":
    main()
