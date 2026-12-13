#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Own directed and seeded-random stimulus for the A/B differential (neutral format of adapters.py).

  python3 gen_stimulus.py [--seed N] [--n N]    -> stimulus/own_*.jsonl
Default master seed 0x7A1C0 (500160); every stream records its own derived seed in its id. Commands are pushed
either on the cmd_* port or through FB_ADDR/FB_SIZE/FB_COLOR/FB_GO (both models decode FB_GO themselves).
"legal" streams stay inside every command's legal domain and fence before every sticky / TEXT_MODE / DBUF_CPU change
(C-ORD-4); streams tagged "ood" leave the legal domain on purpose (results FREE under C-GEN-2, compared anyway).
"""
import argparse
import json
import os
import random

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.abspath(os.path.join(HERE, "..", "..", "..")), "work", "talos_v2_g1", "compare")
MASTER_SEED = 0x7A1C0

TEXT_DARK = [0, 4, 6, 7, 8, 9, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16]
TEXT_LIGHT = [0, 0, 1, 2, 2, 3, 4, 4, 5, 6, 7, 8, 9, 11, 13, 16]
SETS = {
    "ALL_OFF": {},
    "TAU": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1),
    "V": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1),
    "GALLERY": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1, FEAT_CORNERS=1, FEAT_DSBLIT=1,
                    VIEW_ENABLE=1, VIEW_DBL_EN=1),
    "TAU+WIDE": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1, FEAT_WIDE=1),
    "TAU+OVL": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1, FEAT_OVERLAP=1),
    "ALL_ON": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1, FEAT_CORNERS=1, FEAT_DSBLIT=1, FEAT_ESC=1,
                   FEAT_WIDE=1, FEAT_OVERLAP=1, VIEW_ENABLE=1, VIEW_DBL_EN=1),
}
REG = dict(FB_ADDR=0x048, FB_SIZE=0x04C, FB_COLOR=0x050, FB_GO=0x054, FB_STALL=0x058, BLT_IDX=0x0C0, BLT_DATA=0x0C4,
           CLUT_IDX=0x0C8, CLUT_DATA=0x0CC, RC_IDX=0x0D4, RC_DATA=0x0D8, TEXT_MODE=0x114, DBUF_CPU=0x118,
           DBUF_DISP=0x11C, FONT_CTRL=0x1A0, FONT_IDX=0x1A4, FONT_DATA=0x1A8, GFX_FENCE=0x1B8, GFX_STATUS=0x1BC,
           GFX_COUNTS=0x1C0, VID_MODE=0x280, VIEW_BASE=0x284, VIEW_STRIDE=0x288, VIEW_CAPS=0x28C, VIEW_CTRL=0x290)
READABLE = ("FB_GO", "FB_STALL", "TEXT_MODE", "DBUF_CPU", "DBUF_DISP", "FONT_CTRL", "FONT_IDX", "GFX_FENCE",
            "GFX_STATUS", "GFX_COUNTS", "VIEW_BASE", "VIEW_STRIDE", "VIEW_CAPS", "VIEW_CTRL")
SC = {0: (1, 1), 1: (2, 3), 2: (1, 2), 3: (1, 3)}
DSR = {0: (3, 4), 1: (2, 3), 2: (1, 2), 3: (1, 3)}


class S:
    """One stimulus under construction."""

    def __init__(self, sid, setname, rng, tags=(), free=False, params=None):
        self.rng = rng
        self.d = dict(id=sid, origin="own", set=setname, tags=sorted(set(tags)), free=free,
                      params=dict(params if params is not None else SETS[setname]), decode_bits=None,
                      init=dict(regions=[], clut_seed=rng.getrandbits(30), font_seed=rng.getrandbits(30),
                                font_rom_seed=rng.getrandbits(30),
                                corners=[0] + sorted((rng.randrange(0, 16) for _ in range(15)), reverse=False)),
                      actions=[])
        self.via_mmio = rng.random() < 0.4

    def a(self, *x):
        self.d["actions"].append(list(x))

    def region(self, addr, n):
        self.d["init"]["regions"].append([addr, {"seed": self.rng.getrandbits(30), "n": n}])

    def sticky(self, src_base=0, src_stride=512, dst_base=0, dst_stride=512, key_en=0, key=0, blend_en=0, mode=0,
               alpha=0, reindex=0):
        self.a("mmio_w", REG["BLT_IDX"], 0)
        for v in (src_base, src_stride, dst_base, dst_stride, key_en << 16 | key, alpha << 8 | mode << 1 | blend_en,
                  reindex):
            self.a("mmio_w", REG["BLT_DATA"], v)

    def push(self, **f):
        if self.via_mmio:
            self.a("mmio_w", REG["FB_ADDR"], f.get("addr", 0))
            self.a("mmio_w", REG["FB_SIZE"], f.get("w", 0) | f.get("h", 0) << 9)
            self.a("mmio_w", REG["FB_COLOR"], f.get("fg", 0) | f.get("bg", 0) << 16)
            op = f.get("op", 0)
            go = ((op & 7) | (op >> 3) << 14 | f.get("glyph", 0) << 3 | f.get("sx", 0) << 10 | f.get("sy", 0) << 12
                  | f.get("glyph_hi", 0) << 15 | f.get("subop", 0) << 17 | f.get("rev", 0) << 23)
            self.a("mmio_w", REG["FB_GO"], go)
        else:
            self.a("push", f)

    def out(self):
        return self.d


# ------------------------------------------------------------------------------------------------ legal commands
def S_split(S):
    return S >> 16 & 7, S & 0xFFFF


def fo_addr(rng, w, h):
    """A frame offset whose rows stay below 2^19 (C-GEN-3); biased to the visible frame and the 184,320 edge."""
    k = rng.random()
    if k < 0.5:
        y, x = rng.randrange(0, 360), rng.randrange(0, 512 - w + 1) if w <= 512 else 0
    elif k < 0.7:
        y, x = rng.randrange(350, 370), rng.randrange(0, 512)
    else:
        y, x = rng.randrange(0, 1024), rng.randrange(0, 512)
    a = y * 512 + x
    lim = (1 << 19) - 512 * (h - 1) - w
    return min(a, lim)


def legal_cmd(s, op, p, wide=False):
    r = s.rng
    wmax = 511 if (wide and op in (3, 4, 7)) else 127
    if op in (0, 1, 5):
        w, h = r.randint(1, 511 if r.random() < 0.2 else 64), r.randint(1, 40)
        f = dict(op=op, addr=fo_addr(r, w, h), w=w, h=h, fg=r.getrandbits(16), bg=r.getrandbits(16))
        if op == 5:
            L = r.choice([0, 1, h - 1, h, h + 1, 127, 128, 511, r.randrange(512)])
            f.update(glyph=L & 127, glyph_hi=L >> 7)
        s.push(**f)
    elif op == 2:
        sx, sy = r.randrange(4), r.randrange(4)
        ex, ey = (16, 24, 32, 48)[sx], (16, 24, 32, 48)[sy]
        s.push(op=2, addr=fo_addr(r, ex, ey), fg=r.getrandbits(16), bg=r.getrandbits(16), glyph=r.getrandbits(7),
               glyph_hi=r.randrange(4), sx=sx, sy=sy, w=r.randrange(512), h=r.randrange(512))
    elif op == 3:
        w, h = r.randint(1, wmax), r.randint(1, 24)
        S = fo_addr(r, w, h)
        A = fo_addr(r, w, h) if r.random() < 0.6 else max(0, min(S + r.randint(-3, 3) * 512 + r.randint(-4, 4),
                                                                     (1 << 19) - 512 * (h - 1) - w))
        fh, bg = S_split(S)
        s.push(op=3, addr=A, w=w, h=h, fg=r.getrandbits(13) << 3 | fh, bg=bg, rev=int(r.random() < 0.3))
    elif op in (4, 7):
        w, h = r.randint(1, wmax), r.randint(1, 24)
        s.push(op=op, addr=r.randrange(0, 1 << 16), w=w, h=h, fg=r.getrandbits(13) << 3 | r.randrange(8),
               bg=r.getrandbits(16), rev=int(r.random() < 0.3))
    elif op == 6:
        sx, sy = r.randrange(4), r.randrange(4)
        s.push(op=6, addr=r.randrange(0, 1 << 16), w=r.randint(1, 80), h=r.randint(1, 60), sx=sx, sy=sy,
               fg=r.randrange(8), bg=r.getrandbits(16))
    elif op == 11:
        sx, sy = r.randrange(4), r.randrange(4)
        s.push(op=11, addr=r.randrange(0, 1 << 16), w=r.randint(1, 200), h=r.randint(1, 60), sx=sx, sy=sy,
               fg=r.randrange(8), bg=r.getrandbits(16))
    elif op in (8, 10):
        rad = r.choice([0, 1, 2, 3, 8, 15, r.randrange(128)])
        rr = min(rad, 15)
        h = r.randint(max(1, rr), 60)
        w = r.randint(max(1, 2 * 16), 200) if r.random() < 0.8 else r.randint(1, 40)
        s.push(op=op, addr=fo_addr(r, w, h), w=w, h=h, fg=r.getrandbits(16), bg=r.getrandbits(16), glyph=rad)
    else:                                                      # FENCE, reserved, ESC
        s.push(op=op, addr=r.randrange(1 << 19), w=r.randrange(512), h=r.randrange(512), fg=r.getrandbits(16),
               bg=r.getrandbits(16), glyph=r.getrandbits(7), subop=r.getrandbits(6), rev=r.randrange(2))


def legal_domain_ok(s, op):
    """RRECT/CORNERS legal domain: every used cut <= w and r <= h; otherwise the stream is tagged ood."""
    return True


def random_sticky(s, p):
    r = s.rng
    st = dict(src_base=r.choice([0, r.randrange(1 << 25), r.randrange(1 << 21)]),
              src_stride=r.choice([512, 0, r.randrange(1024)]),
              dst_base=r.choice([0, 1 << 20, r.randrange(1 << 25)]),
              dst_stride=r.choice([512, r.randrange(1024)]),
              key_en=int(r.random() < 0.3), key=r.getrandbits(16),
              blend_en=int(r.random() < 0.4), mode=r.randrange(8), alpha=r.choice([0, 1, 127, 128, 255,
                                                                                   r.randrange(256)]),
              reindex=r.randrange(256))
    s.sticky(**st)
    return st


def seed_sources(s, st):
    r = s.rng
    # source/destination neighbourhoods get random words so keys and blends see real data
    for base in (st["src_base"], st["dst_base"]):
        s.region(base, 16 * 1024)
    if st["key_en"]:
        # plant the key colour in the source
        s.d["init"]["regions"].append([st["src_base"] + r.randrange(2048), [st["key"]] * r.randint(1, 40)])


# ------------------------------------------------------------------------------------------------ stream builders
def stream_opcode(sid, setname, op, rng, ncmd):
    p = SETS[setname]
    wide = bool(p.get("FEAT_WIDE"))
    s = S(sid, setname, rng, tags=["op%d" % op, "random"])
    s.region(0, 1 << 16)
    s.region(184320 - 8192, 16384)
    for _ in range(ncmd):
        if op in (3, 4, 6, 7, 11) or rng.random() < 0.3:
            s.a("fence")
            st = random_sticky(s, p)
            seed_sources(s, st)
            if rng.random() < 0.3:
                s.a("text_light", rng.randrange(2))
            if rng.random() < 0.5:
                s.a("dbuf_cpu", rng.randrange(2))
        legal_cmd(s, op, p, wide)
        if op in (8, 10):
            # tag the stream ood when a used cut exceeds w or r > h (C-RRECT-1 legal domain)
            last = s.d["actions"][-1]
            f = last[1] if last[0] == "push" else None
            if f is not None:
                rr = min(f["glyph"], 15)
                cuts = [s.d["init"]["corners"][rr - k] for k in range(rr)]
                if rr > f["h"] or any(c > f["w"] for c in cuts):
                    s.d["tags"] = sorted(set(s.d["tags"]) | {"ood"})
                    s.d["free"] = True
    return s.out()


def stream_mixed(sid, setname, rng, ncmd):
    p = SETS[setname]
    ops = [0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 12, 13, 14, 15]
    if p.get("FEAT_CORNERS"):
        ops.append(10)
    if p.get("FEAT_DSBLIT"):
        ops.append(11)
    ops += [10, 11]                                             # also when off: must be no-ops
    s = S(sid, setname, rng, tags=["mixed", "random"])
    s.region(0, 1 << 16)
    st = random_sticky(s, p)
    seed_sources(s, st)
    for _ in range(ncmd):
        op = rng.choice(ops)
        if rng.random() < 0.15:
            s.a("fence")
            st = random_sticky(s, p)
            seed_sources(s, st)
        if op in (8, 10):
            # keep RRECT / CORNERS legal: r <= h and every used cut <= w
            rad = rng.randrange(16)
            cuts = [s.d["init"]["corners"][rad - k] for k in range(rad)]
            w = max([1] + cuts) + rng.randrange(60)
            h = max(rad, 1) + rng.randrange(40)
            s.push(op=op, addr=fo_addr(rng, w, h), w=w, h=h, fg=rng.getrandbits(16), bg=rng.getrandbits(16),
                   glyph=rad)
        else:
            legal_cmd(s, op, p, bool(p.get("FEAT_WIDE")))
        if rng.random() < 0.1:
            s.a("mmio_r", REG["GFX_STATUS"])
            s.a("mmio_r", REG["GFX_FENCE"])
    s.a("wait_idle")
    s.a("status")
    return s.out()


def stream_ood(sid, setname, rng, ncmd):
    """Raw random fields (C-GEN-2 safety domain): compared anyway, result FREE."""
    p = SETS[setname]
    s = S(sid, setname, rng, tags=["ood", "random"], free=True)
    s.region(0, 1 << 16)
    s.region((1 << 19) - 4096, 8192)
    for _ in range(ncmd):
        if rng.random() < 0.3:
            s.a("fence")
            st = random_sticky(s, p)
            seed_sources(s, st)
        op = rng.randrange(16)
        big = rng.random() < 0.1
        w = rng.randrange(512) if big else rng.randrange(200)
        h = rng.randrange(512) if big and op not in (3, 4, 7, 6, 11) else rng.randrange(40)
        addr = rng.choice([rng.randrange(1 << 19), (1 << 19) - rng.randrange(1, 2048), 184320 - rng.randrange(600)])
        s.push(op=op, addr=addr, w=w, h=h, fg=rng.getrandbits(16), bg=rng.getrandbits(16), glyph=rng.getrandbits(7),
               sx=rng.randrange(4), sy=rng.randrange(4), glyph_hi=rng.randrange(4), subop=rng.getrandbits(6),
               rev=rng.randrange(2))
    return s.out()


def stream_overlap(sid, setname, rng):
    """Overlapping COPY / BLIT / CBLIT / SBLIT / DSBLIT in one command (C-ORD-1/-2, C-OVL-1/-2, C-REV-2)."""
    p = SETS[setname]
    s = S(sid, setname, rng, tags=["overlap"])
    op = rng.choice([3, 4, 4, 7, 6, 11]) if p.get("FEAT_DSBLIT") else rng.choice([3, 4, 4, 7, 6])
    wmax = 511 if (p.get("FEAT_WIDE") and op in (3, 4, 7)) else 127
    w, h = rng.randint(1, min(wmax, 200)), rng.randint(1, 24)
    dx, dy = rng.randint(-6, 6), rng.randint(-4, 4)
    rev = int(rng.random() < 0.4)
    if op == 3:
        S0 = 100 * 512 + 150
        s.region(S0 - 8 * 512, 24 * 1024)
        A = S0 + dy * 512 + dx
        fh, bg = S_split(S0)
        if rng.random() < 0.3:
            s.a("dbuf_cpu", 1)
        s.push(op=3, addr=A, w=w, h=h, fg=fh, bg=bg, rev=rev)
    else:
        stride = rng.choice([512, 512, 400, w, w + 1, max(0, w - 1), 0, 1023])
        dstride = stride if rng.random() < 0.7 else rng.choice([512, stride + 1, max(0, stride - 1)])
        key_en = int(rng.random() < 0.3)
        blend = int(rng.random() < 0.4)
        base = 0x20000
        s.region(base - 0x4000, 0x10000)
        st = dict(src_base=base, src_stride=stride, dst_base=base, dst_stride=dstride, key_en=key_en,
                  key=rng.getrandbits(16), blend_en=blend, mode=rng.randrange(8), alpha=rng.randrange(256),
                  reindex=rng.randrange(256))
        s.sticky(**st)
        if key_en:
            s.d["init"]["regions"].append([base + rng.randrange(64), [st["key"]] * rng.randint(1, 30)])
        off = dy * max(dstride, 1) + dx
        S0 = 0x100
        A = S0 + off
        if A < 0:
            S0 -= A
            A = 0
        fh, bg = S_split(S0)
        s.push(op=op, addr=A, w=w if op not in (6, 11) else rng.randint(1, 60), h=h, fg=fh, bg=bg,
               sx=rng.randrange(4), sy=rng.randrange(4), rev=rev)
        inside = (op == 4 and stride == dstride and stride >= w)
        if p.get("FEAT_OVERLAP") and op == 4 and not inside:
            s.d["tags"] = sorted(set(s.d["tags"]) | {"ovl_ood"})
            s.d["free"] = True
    s.d["tags"] = sorted(set(s.d["tags"]) | {"op%d" % op})
    return s.out()


def stream_dbuf(sid, rng):
    """Rows around 184,320, CPU buffer 0/1, every frame-offset command (C-DBUF-1, -4); flips and fills (C-DBUF-2)."""
    s = S(sid, "TAU", rng, tags=["dbuf"])
    s.region(184320 - 40 * 512, 80 * 512)
    s.region((1 << 20) + 184320 - 40 * 512, 80 * 512)
    for _ in range(rng.randint(3, 10)):
        s.a("fence")
        s.a("dbuf_cpu", rng.randrange(2))
        op = rng.choice([0, 1, 2, 3, 5, 8])
        y = rng.randrange(340, 365)
        x = rng.randrange(0, 512)
        if op == 2:
            s.push(op=2, addr=y * 512 + x, fg=rng.getrandbits(16), bg=rng.getrandbits(16), glyph=rng.getrandbits(7),
                   sx=rng.randrange(4), sy=rng.randrange(4))
        elif op == 3:
            w, h = rng.randint(1, 127), rng.randint(1, 20)
            S0 = rng.randrange(340, 365) * 512 + rng.randrange(512)
            fh, bg = S_split(S0)
            s.push(op=3, addr=y * 512 + x, w=w, h=h, fg=fh, bg=bg)
        elif op == 8:
            rad = rng.randrange(16)
            cuts = [s.d["init"]["corners"][rad - k] for k in range(rad)]
            w = max([1] + cuts) + rng.randrange(300)
            s.push(op=8, addr=y * 512 + x, w=w, h=max(rad, 1) + rng.randrange(20), fg=rng.getrandbits(16),
                   bg=rng.getrandbits(16), glyph=rad)
        else:
            L = rng.randrange(512)
            s.push(op=op, addr=y * 512 + x, w=rng.randint(1, 511), h=rng.randint(1, 20), fg=rng.getrandbits(16),
                   bg=rng.getrandbits(16), glyph=L & 127, glyph_hi=L >> 7)
        if rng.random() < 0.5:
            s.a("wait_idle")
            for _ in range(rng.randint(0, 2)):
                s.a("mmio_w", REG["DBUF_DISP"], 1) if rng.random() < 0.5 else s.a("flip")
            if rng.random() < 0.7:
                s.a("vblank")
            s.a("mmio_r", REG["DBUF_DISP"])
            for _ in range(rng.randint(1, 4)):
                s.a("fill", rng.choice([rng.randrange(355, 365), rng.randrange(1024)]))
    s.a("wait_idle")
    s.a("status")
    return s.out()


def stream_fill(sid, rng):
    """Fills of every line 0..1023 against flips and commands; FILL_WORDS 400/512 (C-FILL-1, -3, C-DBUF-2)."""
    fw = rng.choice([400, 512])
    s = S(sid, "TAU", rng, tags=["fill"], params=dict(SETS["TAU"], FILL_WORDS=fw))
    s.region(0, 1 << 14)
    s.region(1 << 20, 1 << 14)
    for _ in range(rng.randint(5, 30)):
        k = rng.random()
        if k < 0.4:
            s.a("fill", rng.randrange(1024))
        elif k < 0.55:
            s.a("flip")
        elif k < 0.7:
            s.a("vblank")
        elif k < 0.85:
            s.a("mmio_r", REG["DBUF_DISP"])
        else:
            s.push(op=1, addr=fo_addr(rng, 50, 4), w=50, h=4, fg=rng.getrandbits(16))
            s.a("wait_idle")
    s.a("status")
    return s.out()


def stream_view(sid, rng):
    """Viewer fills (C-VIEW-1..6, C-DBL-1) in a GALLERY build with varied VIEW_LINE_WORDS."""
    lw = rng.choice([400, 800, 1200, 1600, 2000])
    s = S(sid, "GALLERY", rng, tags=["view"], params=dict(SETS["GALLERY"], VIEW_LINE_WORDS=lw))
    base = rng.randrange(1 << 25)
    s.region(base & ~0xFFFF, 1 << 17)
    s.region(0, 1 << 18)
    for _ in range(rng.randint(4, 20)):
        k = rng.random()
        if k < 0.15:
            s.a("mmio_w", REG["VIEW_BASE"], rng.choice([base, rng.randrange(1 << 25), (1 << 25) - rng.randrange(4000)]))
        elif k < 0.25:
            s.a("mmio_w", REG["VIEW_STRIDE"], rng.choice([1200, lw, rng.randrange(1 << 16), 0]))
        elif k < 0.33:
            s.a("mmio_w", REG["VIEW_CTRL"], rng.randrange(2))
        elif k < 0.43:
            s.a("view_en", rng.randrange(2))
        elif k < 0.55:
            s.a("vblank")
        elif k < 0.85:
            s.a("fill", rng.randrange(720))
        elif k < 0.9:
            s.push(op=1, addr=fo_addr(rng, 30, 3), w=30, h=3, fg=rng.getrandbits(16))
        else:
            for n in ("VIEW_BASE", "VIEW_STRIDE", "VIEW_CAPS", "VIEW_CTRL"):
                s.a("mmio_r", REG[n])
    s.a("wait_idle")
    s.a("status")
    return s.out()


def stream_queue(sid, setname, rng):
    """Queue pressure, overflow, free count, FB_STALL, resets (C-Q-2, -3, C-IDLE-1, C-RST-1, C-FENCE-1)."""
    s = S(sid, setname, rng, tags=["queue"])
    s.a("mem", 0)
    n = rng.choice([0, 1, 100, 254, 255, 256, 300, rng.randrange(600)])
    for _ in range(n):
        s.push(op=rng.choice([1, 9, 9, 12, 15]), addr=rng.randrange(1 << 18), w=rng.randint(1, 4), h=1,
               fg=rng.getrandbits(16))
    s.a("status")
    for o in ("FB_GO", "GFX_STATUS", "GFX_COUNTS", "GFX_FENCE", "FB_STALL"):
        s.a("mmio_r", REG[o])
    s.a("sys_cycles", rng.randrange(1000))
    s.a("mmio_r", REG["FB_STALL"])
    k = rng.random()
    if k < 0.3:
        s.a("reset")
        s.a("status")
    elif k < 0.4:
        s.a("cpu_reset")
        s.a("mmio_r", REG["FB_STALL"])
    s.a("mem", 1)
    s.a("wait_idle")
    s.a("status")
    for o in ("FB_GO", "GFX_STATUS", "GFX_COUNTS", "GFX_FENCE"):
        s.a("mmio_r", REG[o])
    return s.out()


def stream_regs(sid, setname, rng):
    """Random writes to every register (FB_GO excluded) incl. 9-bit aliases, then reads (C-REG-*, C-IF-5)."""
    s = S(sid, setname, rng, tags=["regs"])
    offs = [o for n, o in REG.items() if n != "FB_GO"]
    for _ in range(rng.randint(10, 60)):
        o = rng.choice(offs)
        if rng.random() < 0.15:
            o |= 0x200 if o < 0x200 else 0
        if rng.random() < 0.1:
            o = rng.randrange(0, 0x400, 4)
            if (o & 0x1FC) == 0x054:
                continue
        s.a("mmio_w", o, rng.getrandbits(32), rng.choice([1, 1, 1, 7, 300]) if o == REG["FONT_DATA"] else 1)
    for n in READABLE:
        s.a("mmio_r", REG[n])
    s.a("fence")
    s.push(op=2, addr=1000, glyph=rng.getrandbits(7), glyph_hi=rng.randrange(4), fg=rng.getrandbits(16),
           bg=rng.getrandbits(16), sx=rng.randrange(4), sy=rng.randrange(4))
    s.push(op=7, addr=2000, w=rng.randint(1, 127), h=rng.randint(1, 8), bg=rng.getrandbits(16))
    s.push(op=8, addr=40000, w=60, h=30, glyph=rng.randrange(16), fg=1, bg=2)
    for n in READABLE:
        s.a("mmio_r", REG[n])
    return s.out()


def elab_sweep(rng, n):
    out = []
    keys = ["BLIT_BLEND_ENABLE", "DBUF_ENABLE", "FONT_RAM_ENABLE", "FEAT_CORNERS", "FEAT_DSBLIT", "FEAT_ESC",
            "FEAT_WIDE", "FEAT_OVERLAP", "VIEW_ENABLE", "VIEW_DBL_EN"]
    for i in range(n):
        p = {k: rng.choice([0, 1, 1, 0, 2]) if rng.random() < 0.05 else rng.randrange(2) for k in keys}
        p["FILL_WORDS"] = rng.choice([400] * 8 + [512, 512, 300, 0])
        p["VIEW_LINE_WORDS"] = rng.choice([1200] * 6 + [400, 800, 2000, 2048, 2400, 1000, 0, -400])
        p["CBLIT_BURST"] = rng.choice([1] * 6 + [0, 4, 64, -1])
        if p["VIEW_DBL_EN"] and rng.random() < 0.7:
            p["VIEW_ENABLE"] = 1
        if rng.random() < 0.05:
            t = list(TEXT_DARK)
            t[rng.randrange(16)] = rng.choice([16, 17, -1])
            p["TEXT_W_DARK"] = t
        if rng.random() < 0.05:
            p["TEXT_W_LIGHT"] = TEXT_LIGHT[:15]
        db = rng.choice([None, None, 9, 10])
        out.append(dict(id="own:elab/%d" % i, origin="own", set="elab", tags=["elab"], free=False, params=p,
                        decode_bits=db, elab_only=True, init={}, actions=[]))
    return out


# ------------------------------------------------------------------------------------------------ directed cases
def directed(rng):
    out = []

    def mk(sid, setname, tags, fn, params=None, free=False):
        s = S("own:dir/" + sid, setname, random.Random(rng.getrandbits(30)), tags=tags, free=free, params=params)
        s.via_mmio = False
        fn(s)
        out.append(s.out())

    # fill pending at an engine reset while memory is unavailable (C-RST-1 / C-RST-4 silent)
    def f1(s):
        s.region(0, 1 << 16)
        s.a("mem", 0)
        s.a("fill", 7)
        s.a("reset")
        s.a("mem", 1)
        s.a("status")
    mk("fill_pending_at_reset", "TAU", ["fill", "reset"], f1)

    # VID_MODE read after a request, before the vblank (pending bit [1])
    def f2(s):
        s.a("mmio_w", REG["VID_MODE"], 1)
        s.a("mmio_r", REG["VID_MODE"])
        s.a("vblank")
        s.a("mmio_r", REG["VID_MODE"])
    mk("vid_mode_pending", "GALLERY", ["view", "vid_mode"], f2)

    # keyed BLIT traffic (C-BLIT-7)
    def f3(s):
        s.d["init"]["regions"] = [[0x8000, [0x1234, 5, 0x1234, 6] * 8]]
        s.sticky(src_base=0x8000, dst_base=0x9000, key_en=1, key=0x1234)
        s.push(op=4, w=32, h=1)
    mk("blit_key_traffic", "TAU", ["op4"], f3)

    # BLIT with FEAT_OVERLAP and unequal strides (outside the C-OVL-1 guarantee)
    def f4(s):
        s.region(0x20000, 0x4000)
        s.sticky(src_base=0x20000, src_stride=64, dst_base=0x20000, dst_stride=65)
        s.push(op=4, addr=65, w=40, h=10)
    mk("ovl_unequal_strides", "TAU+OVL", ["overlap", "ovl_ood", "op4"], f4, free=True)

    # BLIT with FEAT_OVERLAP and equal strides < w (outside the C-OVL-1 guarantee)
    def f4b(s):
        s.region(0x20000, 0x4000)
        s.sticky(src_base=0x20000, src_stride=30, dst_base=0x20000, dst_stride=30)
        s.push(op=4, addr=31, w=40, h=10)
    mk("ovl_stride_below_w", "TAU+OVL", ["overlap", "ovl_ood", "op4"], f4b, free=True)

    # CORNERS/RRECT whose cut equals w (both corner spans coincide)
    def f5(s):
        s.d["init"]["corners"] = [0, 3, 5, 7] + [9] * 12
        s.push(op=8, addr=5000, w=7, h=8, glyph=3, fg=1, bg=2)
        s.push(op=10, addr=9000, w=5, h=8, glyph=3, fg=1, bg=2)
    mk("rrect_cut_eq_w", "GALLERY", ["op8", "op10"], f5)

    # SBLIT/DSBLIT self-overlap (C-ORD-1 vs C-SBLIT-5 / C-DSB-3)
    def f6(s):
        s.region(0x30000, 0x8000)
        s.sticky(src_base=0x30000, dst_base=0x30000, src_stride=128, dst_stride=128)
        s.push(op=6, addr=128 + 1, w=40, h=30, sx=2, sy=2)
        s.a("fence")
        s.push(op=11, addr=128 * 2, w=100, h=60, sx=1, sy=1, bg=0x1000)
    mk("sblit_dsblit_self_overlap", "GALLERY", ["op6", "op11", "overlap"], f6)

    # engine reset with a fill pending and the viewer on
    def f7(s):
        s.region(0, 1 << 16)
        s.a("view_en", 1)
        s.a("vblank")
        s.a("mem", 0)
        s.a("fill", 3)
        s.a("reset")
        s.a("mem", 1)
        s.a("status")
    mk("view_fill_pending_at_reset", "GALLERY", ["view", "reset"], f7)

    # DBUF_CPU / TEXT_MODE changed without a fence while commands are queued (C-ORD-5 FREE, C-DBUF-4 whole rows)
    def f8(s):
        s.a("mem", 0)
        s.push(op=1, addr=300 * 512, w=100, h=100, fg=7)
        s.push(op=2, addr=10, glyph=0x41, fg=0xFFFF, bg=0)
        s.a("dbuf_cpu", 1)
        s.a("text_light", 1)
        s.a("mem", 1)
    mk("racing_dbuf_text_change_queued", "TAU", ["dbuf", "timing"], f8, free=True)

    # sticky change without a fence while a BLIT is queued (C-ORD-5 FREE)
    def f9(s):
        s.region(0, 1 << 16)
        s.a("mem", 0)
        s.push(op=4, addr=0x9000, w=20, h=4)
        s.sticky(src_base=0x100, key_en=1, key=0)
        s.a("mem", 1)
    mk("racing_sticky_change_queued", "TAU", ["timing", "op4"], f9, free=True)

    # sticky change without a fence in the middle of a running BLIT (A: sampled at dispatch; B: read per row)
    def f10(s):
        s.region(0, 1 << 16)
        s.push(op=4, addr=0x9000, w=20, h=10)
        s.a("step", 4)
        s.sticky(dst_base=0x4000)
        s.a("text_light", 1)
    mk("racing_sticky_change_mid_blit", "TAU", ["timing", "op4", "race"], f10, free=True)

    # TEXT_MODE change without a fence in the middle of a CHAR (A: at dispatch; B: per row)
    def f11(s):
        s.push(op=2, addr=0x400, glyph=0x41, fg=0xFFFF, bg=0x0000, sx=3, sy=3)
        s.a("step", 10)
        s.a("text_light", 1)
    mk("racing_text_light_mid_char", "TAU", ["timing", "op2", "race"], f11, free=True)

    # FEAT_OVERLAP, blend, source and destination disjoint, destination rows overlapping each other (stride < w)
    def f12(s):
        s.region(0x40000, 0x1000)
        s.region(0x8000, 0x1000)
        s.sticky(src_base=0x40000, src_stride=512, dst_base=0x8000, dst_stride=16, blend_en=1, mode=1)
        s.push(op=4, w=32, h=4)
    mk("ovl_dst_rows_overlap_blend", "TAU+OVL", ["overlap", "op4"], f12)

    # the same with FEAT_OVERLAP = 0 (reference for C-OVL-2)
    mk("ovl0_dst_rows_overlap_blend", "TAU", ["overlap", "op4"], f12)

    # a RECT row crossing word 2^19 (out of domain, C-GEN-3): request split
    def f13(s):
        s.push(op=1, addr=(1 << 19) - 5, w=10, h=1, fg=0xABCD)
    mk("rect_row_crosses_2p19", "TAU", ["ood", "op1"], f13, free=True)

    # a BLIT row crossing word 2^25
    def f14(s):
        s.sticky(src_base=0x1000, dst_base=(1 << 25) - 5)
        s.push(op=4, w=10, h=1)
    mk("blit_row_crosses_2p25", "TAU", ["op4"], f14)

    # DSBLIT at 1:3 by 1:3 (read pattern, C-DSB-3 and the 7.3 ceiling)
    def f15(s):
        s.region(0x50000, 0x4000)
        s.sticky(src_base=0x50000, src_stride=300, dst_base=0x60000, dst_stride=512)
        s.push(op=11, w=300, h=30, sx=3, sy=3)
    mk("dsblit_1to3_traffic", "GALLERY", ["op11"], f15)
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seed", type=int, default=MASTER_SEED)
    ap.add_argument("--n", type=int, default=12, help="random streams per (opcode, set)")
    a = ap.parse_args()
    master = random.Random(a.seed)
    files = {}

    def add(name, stim):
        files.setdefault(name, []).append(stim)

    for setname in SETS:
        for op in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15):
            for i in range(a.n if op not in (9, 12, 13, 14, 15) else 2):
                sd = master.getrandbits(32)
                add("own_opcode", stream_opcode("own:op%d/%s/%d/seed%d" % (op, setname, i, sd), setname, op,
                                                random.Random(sd), random.Random(sd).randint(1, 6)))
        for i in range(a.n):
            sd = master.getrandbits(32)
            add("own_mixed", stream_mixed("own:mixed/%s/%d/seed%d" % (setname, i, sd), setname, random.Random(sd), 25))
            sd = master.getrandbits(32)
            add("own_ood", stream_ood("own:ood/%s/%d/seed%d" % (setname, i, sd), setname, random.Random(sd), 8))
            sd = master.getrandbits(32)
            add("own_overlap", stream_overlap("own:ovl/%s/%d/seed%d" % (setname, i, sd), setname, random.Random(sd)))
            sd = master.getrandbits(32)
            add("own_queue", stream_queue("own:queue/%s/%d/seed%d" % (setname, i, sd), setname, random.Random(sd)))
            sd = master.getrandbits(32)
            add("own_regs", stream_regs("own:regs/%s/%d/seed%d" % (setname, i, sd), setname, random.Random(sd)))
    for i in range(4 * a.n):
        sd = master.getrandbits(32)
        add("own_overlap", stream_overlap("own:ovl/TAU+OVL/x%d/seed%d" % (i, sd), "TAU+OVL", random.Random(sd)))
        sd = master.getrandbits(32)
        add("own_dbuf", stream_dbuf("own:dbuf/%d/seed%d" % (i, sd), random.Random(sd)))
        sd = master.getrandbits(32)
        add("own_fill", stream_fill("own:fill/%d/seed%d" % (i, sd), random.Random(sd)))
        sd = master.getrandbits(32)
        add("own_view", stream_view("own:view/%d/seed%d" % (i, sd), random.Random(sd)))
    sd = master.getrandbits(32)
    for s in elab_sweep(random.Random(sd), 400):
        add("own_elab", s)
    for s in directed(random.Random(master.getrandbits(32))):
        add("own_directed", s)
    for name, lst in files.items():
        with open(os.path.join(OUT, "stimulus", name + ".jsonl"), "w") as fh:
            for s in lst:
                fh.write(json.dumps(s, separators=(",", ":")) + "\n")
        print("%-14s %5d stimuli" % (name, len(lst)))
    print("master seed %d" % a.seed)


if __name__ == "__main__":
    main()
