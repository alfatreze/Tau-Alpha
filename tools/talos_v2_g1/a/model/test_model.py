#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Tests for the Talos v2 G1 model: run with `python3 model/test_model.py` (exit 0 on pass). MIT.

1. Hand-computed directed checks of the rules (written from the contract text, not from the model's output).
2. Red-then-green: each MUTANT of the model fails at least one hand check or one vector (killed).
3. Vector files: header with version and seed, replay of every vector, regeneration is byte-identical.
4. Coverage: every rule identifier of contract section 8.1 has at least one vector.
5. Text weight tables: against the contract text, the weight tool, the C-CHAR-4 / C-CHAR-7 differences, C-CHAR-3.
"""
import glob
import io
import json
import os
import re
import sys
import unittest
import zlib

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))      # the repository root (imported from the cold G1 tree, 2026-12-11)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import talos_v2_model as M                                                  # noqa: E402
from talos_v2_model import TalosV2, Params, R, BUF1, ElaborationError       # noqa: E402
import gen_vectors as GV                                                    # noqa: E402

CONTRACT = os.path.join(ROOT, "docs", "specs", "features", "talos", "TALOS_ENGINE_V2_CONTRACT.md")
VEC_DIR = os.path.join(ROOT, "work", "talos_v2_g1", "a", "vectors")


def read_contract():
    with open(CONTRACT) as f:
        return f.read()


def load_vectors():
    out = []
    for f in sorted(glob.glob(os.path.join(VEC_DIR, "*.jsonl"))):
        with open(f) as fh:
            lines = [json.loads(x) for x in fh]
        out.append((f, lines[0]["header"], lines[1:]))
    return out


def contract_rule_ids():
    """The 100 identifiers of contract section 8.1, '-N' shorthand expanded."""
    text = read_contract()
    sec = text.split("### 8.1 Identifier list by tag")[1].split("* **New in v0.2")[0]
    ids = {}
    for line in sec.splitlines():
        m = re.match(r"\* \*\*([A-Z-]+) \((\d+)\):\*\* (.*)", line)
        if not m:
            continue
        tag, items = m.group(1), m.group(3).rstrip(".")
        prefix = None
        for tok in [t.strip() for t in items.split(",")]:
            if tok.startswith("C-"):
                prefix = tok.rsplit("-", 1)[0]
                ids[tok] = tag
            elif tok.startswith("-"):
                ids[prefix + tok] = tag
    return ids


def eng(params=None, **kw):
    return TalosV2(params or Params.named("TAU"), **kw)


# =====================================================================================================================
class HandChecks(unittest.TestCase):
    """Directed checks with values computed by hand from the contract text."""
    mutants = ()

    def E(self, params=None, **kw):
        return TalosV2(params or Params.named("TAU"), mutants=self.mutants, **kw)

    def test_rect_run_map(self):                                           # C-RECT-1, C-RUN-1, C-MAP-1
        e = self.E()
        e.push(op=1, addr=512 * 3 + 5, w=4, h=2, fg=0xAAAA)
        e.push(op=0, addr=512 * 10, w=3, h=50, fg=0xBBBB)
        e.wait_idle()
        self.assertEqual(e.mem.read(512 * 3 + 4, 6), [M.pattern(512 * 3 + 4)] + [0xAAAA] * 4 + [M.pattern(512 * 3 + 9)])
        self.assertEqual(e.mem.read(512 * 4 + 5, 4), [0xAAAA] * 4)
        self.assertEqual(e.mem.get(512 * 5 + 5), M.pattern(512 * 5 + 5))
        self.assertEqual(e.mem.read(512 * 10, 3), [0xBBBB] * 3)
        self.assertEqual(e.mem.get(512 * 11), M.pattern(512 * 11))       # RUN: h ignored

    def test_zero_size_and_noops_no_access(self):                          # C-GEN-1, C-OP-1, C-ESC-1
        e = self.E(Params.named("TAU", FEAT_ESC=1))
        for f in (dict(op=1, w=0, h=5), dict(op=1, w=5, h=0), dict(op=5, w=0, h=3), dict(op=4, w=0, h=3),
                  dict(op=6, w=1, h=1, sx=0), dict(op=12), dict(op=13), dict(op=14), dict(op=15, subop=63),
                  dict(op=10, w=9, h=9, glyph=3), dict(op=11, w=8, h=8), dict(op=9), dict(op=11, w=1, h=1)):
            e.push(**f)
        n0 = len([x for x in e.port.log if x[4] is not None])
        e.wait_idle()
        reqs = [x for x in e.port.log if x[4] is not None]
        self.assertEqual(len(reqs), 2)          # only the 1x1 SBLIT (one read, one write)
        self.assertEqual(e.status()["gfx_idle"], 1)
        self.assertEqual(n0, 0)

    def test_bar_clamp(self):                                              # C-BAR-1
        e = self.E()
        e.push(op=5, addr=512 * 10, w=2, h=4, fg=1, bg=2, glyph=6)                 # lit = min(6, 4) = 4
        e.push(op=5, addr=512 * 20, w=2, h=4, fg=1, bg=2, glyph=1)
        e.push(op=5, addr=512 * 30, w=1, h=3, fg=1, bg=2, glyph=0x7F, glyph_hi=3)  # L = 511
        e.wait_idle()
        self.assertEqual([e.mem.get(512 * (10 + y)) for y in range(4)], [1, 1, 1, 1])
        self.assertEqual(e.mem.get(512 * 9), M.pattern(512 * 9))
        self.assertEqual([e.mem.get(512 * (20 + y)) for y in range(4)], [2, 2, 2, 1])
        self.assertEqual(e.mem.get(512 * 29), M.pattern(512 * 29))

    def _font_with(self, g, row, nibbles):
        f = [0] * M.FONT_RAM_WORDS
        f[32 * g + 2 * row] = sum(n << (4 * p) for p, n in enumerate(nibbles[:8]))
        f[32 * g + 2 * row + 1] = sum(n << (4 * p) for p, n in enumerate(nibbles[8:]))
        return f

    def test_char_mapping_and_layout(self):                                # C-CHAR-1, C-FONT-1
        e = self.E()
        self.assertEqual(e.glyph_index(M.Cmd(glyph=0x20)), 0)
        self.assertEqual(e.glyph_index(M.Cmd(glyph=0x7E)), 94)
        self.assertEqual(e.glyph_index(M.Cmd(glyph=0x7F)), 0)
        self.assertEqual(e.glyph_index(M.Cmd(glyph=0x00, glyph_hi=1)), 0)     # 0x80
        self.assertEqual(e.glyph_index(M.Cmd(glyph=0x20, glyph_hi=1)), 95)    # 0xA0
        self.assertEqual(e.glyph_index(M.Cmd(glyph=0x7F, glyph_hi=1)), 190)   # 0xFF
        rom = TalosV2(Params(), mutants=self.mutants)
        self.assertEqual(rom.glyph_index(M.Cmd(glyph=0x41, glyph_hi=1)), 0x21)  # ROM ignores glyph_hi
        e.font = self._font_with(190, 3, list(range(16)))
        e.push(op=2, addr=0, glyph=0x7F, glyph_hi=1, fg=0xFFFF, bg=0)
        e.wait_idle()
        T = M.TEXT_W_DARK_V02
        want = [(31 * T[c] // 16) << 11 | (63 * T[c] // 16) << 5 | (31 * T[c] // 16) for c in range(16)]
        self.assertEqual(e.mem.read(512 * 3, 16), want)
        self.assertEqual(e.mem.read(0, 16), [0] * 16)                    # coverage 0: bg, opaque cell

    def test_char_mix_and_tables(self):                                    # C-CHAR-3, -4, -7
        for light in (0, 1):
            e = self.E()
            e.font = self._font_with(0x21, 0, list(range(16)))
            e.mmio_write(R["TEXT_MODE"], light)
            fg, bg = 0xF81F, 0x07E0                                          # R 31 G 0 B 31 over R 0 G 63 B 0
            e.push(op=2, addr=0, glyph=0x41, fg=fg, bg=bg)
            e.wait_idle()
            T = M.TEXT_W_LIGHT_V02 if light else M.TEXT_W_DARK_V02
            for c in range(16):
                wt = T[c]
                want = (31 * wt // 16) << 11 | (63 * (16 - wt) // 16) << 5 | (31 * wt // 16)
                self.assertEqual(e.mem.get(c), want, (light, c))

    def test_char_scales(self):                                            # C-CHAR-6, C-CHAR-5
        e = self.E()
        e.font = [0xFFFFFFFF if (i % 2 == 0) else 0 for i in range(M.FONT_RAM_WORDS)]  # cols 0..7 lit, 8..15 not
        e.push(op=2, addr=0, glyph=0x20, sx=1, sy=3, fg=0xFFFF, bg=0)
        e.wait_idle()
        row = e.mem.read(0, 24)
        self.assertEqual([1 if v else 0 for v in row], [1 if (i * 2 // 3) < 8 else 0 for i in range(24)])
        self.assertEqual(e.mem.read(512 * 47, 24), row)
        self.assertEqual(e.mem.get(512 * 48), M.pattern(512 * 48))

    def test_blit_addressing_blend_key(self):                              # C-BLIT-1..5
        e = self.E()
        e.mem.load(1000, [0xFFFF, 0x0000, 0x07E0, 0xF800])
        e.mem.load(5000 + 7, [0x0000, 0xFFFF, 0x0841, 0x0841])
        for sel, v in ((0, 1000), (2, 5000), (4, 1 << 16 | 0x07E0), (5, 1 | 0 << 1 | 128 << 8)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=4, addr=7, w=4, h=1, fg=0, bg=0)
        e.wait_idle()
        # alpha 128: f*128 + b*128 >> 8; key word (0x07E0) keeps the destination
        self.assertEqual(e.mem.read(5007, 4), [(15 << 11 | 31 << 5 | 15), (15 << 11 | 31 << 5 | 15), 0x0841,
                                               (16 << 11 | 1 << 5 | 0)])
        b, f = 0x8410, 0x8410                                               # 16/32/16
        self.assertEqual(e._blend(b, f, 1, 0), 0x8410)
        self.assertEqual(e._blend(b, f, 2, 0), 31 << 11 | 63 << 5 | 31)
        self.assertEqual(e._blend(b, f, 3, 0), 0)
        self.assertEqual(e._blend(0x0000, 0xFFFF, 3, 0), 0)
        self.assertEqual(e._blend(b, f, 4, 0), 20 << 11 | 40 << 5 | 20)
        self.assertEqual(e._blend(b, f, 7, 0), 20 << 11 | 40 << 5 | 20)
        self.assertEqual(e._blend(0, 0xFFFF, 0, 255), 30 << 11 | 62 << 5 | 30)
        self.assertEqual(e._blend(0, 0xFFFF, 0, 0), 0)

    def test_blit_stride0_and_overlap_order(self):                         # C-BLIT-1 stride 0, C-ORD-1, C-ORD-2
        e = self.E()
        e.mem.load(2 ** 22, [1, 2, 3, 4])
        for sel, v in ((0, 2 ** 22), (1, 0), (2, 2 ** 23), (3, 512)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=4, addr=0, w=4, h=3)
        e.wait_idle()
        for y in range(3):
            self.assertEqual(e.mem.read(2 ** 23 + 512 * y, 4), [1, 2, 3, 4])
        # down overlap one row in one command: row y reads what row y-1 wrote -> row 0 repeated (not a memmove)
        e = self.E()
        e.mem.load(2 ** 22, list(range(100, 104)))
        for sel, v in ((0, 2 ** 22), (2, 2 ** 22 + 512)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=4, addr=0, w=4, h=3)
        e.wait_idle()
        for y in range(4):
            self.assertEqual(e.mem.read(2 ** 22 + 512 * y, 4), list(range(100, 104)))
        # right shift by one inside a row: whole row read first, so a true shift
        e = self.E()
        e.mem.load(2 ** 22, [10, 11, 12, 13, 14])
        for sel, v in ((0, 2 ** 22), (2, 2 ** 22 + 1)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=4, addr=0, w=4, h=1)
        e.wait_idle()
        self.assertEqual(e.mem.read(2 ** 22, 5), [10, 10, 11, 12, 13])

    def test_rev_and_overlap_snapshot(self):                               # C-REV-2, C-OVL-1, C-REV-1
        for params, rev in ((Params.named("TAU"), 1), (Params.named("TAU", FEAT_OVERLAP=1), 0)):
            e = self.E(params)
            for y in range(4):
                e.mem.load(2 ** 22 + 512 * y, [y * 10 + x for x in range(3)])
            for sel, v in ((0, 2 ** 22), (2, 2 ** 22 + 512)):
                e.mmio_write(R["BLT_IDX"], sel)
                e.mmio_write(R["BLT_DATA"], v)
            e.push(op=4, addr=0, w=3, h=3, rev=rev)
            e.wait_idle()
            self.assertEqual([e.mem.read(2 ** 22 + 512 * y, 3) for y in range(4)],
                             [[0, 1, 2], [0, 1, 2], [10, 11, 12], [20, 21, 22]])
        e = self.E()
        e.push(op=1, addr=0, w=2, h=3, fg=5, rev=1)                          # RECT ignores rev
        e.wait_idle()
        self.assertEqual([r[1] for r in e.port.log], [0, 512, 1024])

    def test_wide(self):                                                   # C-WIDE-1, C-WIDE-2
        e = self.E(Params.named("TAU", FEAT_WIDE=1))
        e.mem.load(2 ** 22, list(range(300)))
        for sel, v in ((0, 2 ** 22), (2, 2 ** 22 + 7)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=4, addr=0, w=300, h=1)
        e.wait_idle()
        self.assertEqual(e.mem.read(2 ** 22 + 7, 300), list(range(300)))
        self.assertTrue(all(1 <= r[2] <= 512 for r in e.port.log))

    def test_sblit(self):                                                  # C-SBLIT-1..4
        e = self.E()
        e.mem.load(2 ** 22, list(range(1, 61)))
        for sel, v in ((0, 2 ** 22), (2, 2 ** 23), (4, 1 << 16 | 5), (5, 1 | 1 << 1)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=6, addr=0, w=60, h=60, sx=3, sy=3)
        e.wait_idle()
        self.assertEqual(e.mem.read(2 ** 23, 128), [1 + i // 3 for i in range(127)] + [M.pattern(2 ** 23 + 127)])
        self.assertEqual(e.mem.get(2 ** 23 + 512 * 126), e.mem.get(2 ** 22 + 512 * 42))  # row 126 = source row 42
        self.assertEqual(e.mem.get(2 ** 23 + 512 * 127), M.pattern(2 ** 23 + 512 * 127))
        e = self.E()
        e.mem.load(2 ** 22, list(range(1, 5)))
        for sel, v in ((0, 2 ** 22), (2, 2 ** 23)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=6, addr=0, w=4, h=1, sx=1, sy=0)                           # 1.5x: extent 6, column 2i/3
        e.wait_idle()
        self.assertEqual(e.mem.read(2 ** 23, 7), [1, 1, 2, 3, 3, 4, M.pattern(2 ** 23 + 6)])

    def test_cblit(self):                                                  # C-CBLIT-1, -2
        e = self.E()
        e.clut = list(range(1000, 1256))
        e.mem.load(2 ** 22, [0x0000, 0xFF01, 0x00FF])
        for sel, v in ((0, 2 ** 22), (2, 2 ** 23), (6, 2), (4, 1 << 16 | 0)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=7, addr=0, w=3, h=1)
        e.wait_idle()
        self.assertEqual(e.mem.read(2 ** 23, 3), [1002, 1003, 1001])

    def test_rrect_and_corners(self):                                      # C-RRECT-1, C-CORN-1
        e = self.E(Params.named("TAU", FEAT_CORNERS=1))
        t = [0] * 16
        t[2] = 1
        e.corners = t
        e.push(op=10, addr=0, w=10, h=6, glyph=2, fg=0xFFFF, bg=0)
        e.wait_idle()
        written = sorted(a for (k, a0, n, f, s) in e.port.log for a in range(a0, a0 + n))
        self.assertEqual(written, [0, 9, 512 * 5, 512 * 5 + 9])
        e = self.E(Params.named("TAU", FEAT_CORNERS=1))
        t = [0] * 16
        t[3], t[2] = 3, 1
        e.corners = t
        e.push(op=10, addr=0, w=20, h=9, glyph=3, bg=0)
        e.wait_idle()
        written = sorted(a for (k, a0, n, f, s) in e.port.log for a in range(a0, a0 + n))
        want = sorted([0, 1, 2, 17, 18, 19] + [512 * 8 + x for x in (0, 1, 2, 17, 18, 19)] + [512, 512 + 19, 512 * 7,
                                                                                            512 * 7 + 19])
        self.assertEqual(written, want)
        e = self.E()
        e.corners = list(range(16))
        e.push(op=8, addr=0, w=8, h=5, glyph=99, fg=7, bg=1)                 # r clamped to 15 > h: OOD, safety
        e.push(op=8, addr=512 * 10, w=8, h=6, glyph=2, fg=7, bg=1)           # cuts T[2]=2 row 0, T[1]=1 row 1
        e.wait_idle()
        self.assertEqual(e.mem.read(512 * 10, 8), [1, 1, 7, 7, 7, 7, 1, 1])
        self.assertEqual(e.mem.read(512 * 11, 8), [1, 7, 7, 7, 7, 7, 7, 1])
        self.assertEqual(e.mem.read(512 * 12, 8), [7] * 8)
        self.assertEqual(e.mem.read(512 * 15, 8), [1, 1, 7, 7, 7, 7, 1, 1])
        self.assertFalse(e.monitor.violations)

    def test_dsblit(self):                                                 # C-DSB-1, -2
        e = self.E(Params.named("TAU", FEAT_DSBLIT=1))
        e.mem.load(2 ** 22, [0x0000, 0x0001, 0x0001, 0x0841])
        e.mem.load(2 ** 22 + 512, [0x0001, 0x0001, 0x0841, 0x0841])
        for sel, v in ((0, 2 ** 22), (2, 2 ** 23), (4, 1 << 16 | 1)):
            e.mmio_write(R["BLT_IDX"], sel)
            e.mmio_write(R["BLT_DATA"], v)
        e.push(op=11, addr=0, w=4, h=2, sx=2, sy=2)                          # 1:2 -> 2 x 1
        e.wait_idle()
        # pixel 0: B taps 0,1,1,1 -> (3+2)//4 = 1; pixel 1 (X=2): taps 1,1,1,1 in B, G 0,1,1,1 -> 1, R 0,0,1,1 -> 1
        self.assertEqual(e.mem.read(2 ** 23, 3), [0x0001, 0x0841, M.pattern(2 ** 23 + 2)])
        self.assertEqual(e.mem.get(2 ** 23 + 512), M.pattern(2 ** 23 + 512))
        # the taps never leave the source rectangle (contract 3.12 claim) for every ratio and extent 1..400
        for sel, (n, d) in M.DSB_RATIO.items():
            for s in range(1, 401):
                E = min(127, s * n // d)
                if E:
                    self.assertLessEqual((E - 1) * d // n + 1, s - 1, (sel, s))

    def test_queue_and_status(self):                                       # C-Q-2, -3, -4, C-IDLE-1, C-RET-1
        e = self.E()
        e.set_mem_available(False)
        acc = sum(e.push(op=1, addr=k, w=1, h=1) for k in range(300))
        self.assertEqual((acc, e.status()["gfx_ovf"], e.free(), e.full()), (255, 45, 0, 1))
        self.assertEqual(e.mmio_read(R["FB_GO"]), 1)
        e.set_mem_available(True)
        e.wait_idle()
        self.assertEqual(e.mmio_read(R["FB_GO"]), 2)
        e = self.E()
        e.push(op=1, w=1, h=1)
        e.dispatch()
        self.assertEqual(e.mmio_read(R["FB_GO"]) & 2, 0)                     # in flight: not idle
        e.set_mem_available(False)
        acc = sum(e.push(op=1, w=1, h=1) for k in range(299))
        self.assertEqual((acc, e.ovf), (255, 44))
        self.assertEqual(e.mmio_read(R["GFX_STATUS"]) & 0x1FFFF, 0)          # idle 0, free 0
        e.set_mem_available(True)
        e.wait_idle()
        self.assertEqual(e.mmio_read(R["GFX_STATUS"]) & 0x1FFFF, 1 << 16 | 255)
        self.assertEqual(e.monitor.retired, list(range(256)))
        e = self.E()
        e.set_mem_available(False)
        for _ in range(255 + 70000):
            e.push(op=9)
        self.assertEqual(e.mmio_read(R["GFX_COUNTS"]) & 0xFFFF, 65535)

    def test_fence(self):                                                  # C-FENCE-1
        e = self.E()
        e.push(op=1, addr=0, w=10, h=10, fg=1)
        e.push(op=9)
        e.push(op=1, addr=0, w=1, h=1, fg=2)
        self.assertEqual(e.mmio_read(R["GFX_FENCE"]), 0)
        e.step(10)
        self.assertEqual(e.mmio_read(R["GFX_FENCE"]), 0)                    # 10 rows done, not yet retired
        e.wait_idle()
        self.assertEqual(e.mmio_read(R["GFX_FENCE"]), 1)

    def test_registers(self):                                              # C-REG-1, -2, -3, C-IF-1, C-IF-6
        e = self.E()
        e.mmio_write(R["BLT_IDX"], 7)
        e.mmio_write(R["BLT_DATA"], 0x1FF)
        e.mmio_write(R["BLT_DATA"], 0x123)
        self.assertEqual((e.blt["reindex"], e.blt["src_base"], e.blt_sel), (0xFF, 0x123, 1))
        e.mmio_write(R["BLT_IDX"], 6)
        e.mmio_write(R["BLT_DATA"], 4)
        self.assertEqual(e.blt_sel, 0)
        e.mmio_write(R["FONT_DATA"], 0, 4097 * M.FONT_RAM_WORDS)
        self.assertEqual((e.mmio_read(R["FONT_CTRL"]) >> 16) & 0xFFF, 1)
        self.assertEqual(e.mmio_read(R["FONT_CTRL"]) & 0xFFFF, 6112)
        d = e.decode_go(0x4003 | 1 << 10 | 2 << 12 | 1 << 23 | 0xFF << 24)
        self.assertEqual((d["op"], d["sx"], d["sy"], d["rev"]), (11, 1, 2, 1))
        self.assertEqual([e.decode_go(v)["op"] for v in (0x4001, 0x4002, 0x4007, 0x0005)], [9, 10, 15, 5])
        n = TalosV2(Params(), mutants=self.mutants)
        n.mmio_write(R["DBUF_CPU"], 1)
        self.assertEqual(n.mmio_read(R["DBUF_CPU"]), 0)

    def test_dbuf_rows(self):                                              # C-DBUF-1, -2, -4
        e = self.E()
        e.mmio_write(R["DBUF_CPU"], 1)
        e.push(op=1, addr=512 * 359 + 500, w=40, h=2, fg=9)
        e.wait_idle()
        self.assertEqual(e.mem.read(BUF1 + 512 * 359 + 500, 40), [9] * 40)    # moves whole, past 184,320
        self.assertEqual(e.mem.read(512 * 360 + 500, 40), [9] * 40)         # row 1 starts at 184,820: buffer 0
        self.assertEqual(e.mem.get(512 * 359 + 500), M.pattern(512 * 359 + 500))
        e.mem.load(2 ** 22, [4, 5])
        e.mmio_write(R["BLT_IDX"], 0)
        e.mmio_write(R["BLT_DATA"], 2 ** 22)
        e.push(op=4, addr=512 * 20, w=2, h=1)                                # blit-class: never offset
        e.wait_idle()
        self.assertEqual(e.mem.read(512 * 20, 2), [4, 5])
        e = self.E()
        e.mmio_write(R["DBUF_DISP"], 1)
        e.mmio_write(R["DBUF_DISP"], 1)
        self.assertEqual(e.mmio_read(R["DBUF_DISP"]), 0x80000002)
        e.vblank()
        e.vblank()
        self.assertEqual(e.mmio_read(R["DBUF_DISP"]), 0x80000001)
        e = self.E()
        e.push(op=1, addr=0, w=10, h=50, fg=3)
        e.step(20)
        e.mmio_write(R["DBUF_CPU"], 1)
        e.wait_idle()
        for y in range(50):
            a, b = e.mem.read(512 * y, 10), e.mem.read(BUF1 + 512 * y, 10)
            self.assertTrue(a == [3] * 10 or b == [3] * 10)
            self.assertFalse(a == [3] * 10 and b == [3] * 10)

    def test_dbuf_row_whole_rrect_corners(self):                           # C-DBUF-4 [v0.3], C-RRECT-2
        """A racing DBUF_CPU change: fill + corner words of one row land in ONE buffer (never split)."""
        t = [0, 1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
        base = 100 * 512 + 20

        def run(op, h, pre=None, n=None):
            e = self.E(Params.named("TAU", FEAT_CORNERS=1, DBUF_ENABLE=1))
            e.corners = list(t)
            e.mem.load(base, [0x5555] * 4096)
            e.mem.load(BUF1 + base, [0x5555] * 4096)
            if pre is not None:
                e.mmio_write(R["DBUF_CPU"], pre)
            e.push(op=op, addr=base, w=50, h=h, fg=0x1111, bg=0x2222, glyph=3)
            if n is not None:
                e.step(n)
                e.mmio_write(R["DBUF_CPU"], 1)
            e.wait_idle()
            return [(e.mem.read(base + 512 * y, 50), e.mem.read(BUF1 + base + 512 * y, 50)) for y in range(h)]

        for op, h in ((8, 12), (8, 4), (10, 12), (10, 4)):
            r0, r1 = run(op, h, pre=0), run(op, h, pre=1)
            for n in range(0, 70):
                got = run(op, h, n=n)
                for y in range(h):
                    self.assertTrue(got[y] in (r0[y], r1[y]), "op %d h %d split row %d after %d steps" % (op, h, y, n))

    def test_fills(self):                                                  # C-FILL-1, -3, -5, C-RST-4
        e = self.E()
        e.mem.load(512 * 5, [7] * 400)
        e.mem.load(BUF1 + 512 * 5, [8] * 400)
        e.mem.load(512 * 600, [5] * 400)
        e.mem.load(BUF1 + 512 * 600, [6] * 400)
        e.fill_request(5)
        self.assertEqual(e.lb[512:912], [7] * 400)
        e.flip_request()
        e.fill_request(5)
        self.assertEqual(e.lb[512:912], [7] * 400)                          # no flip before the edge
        e.vblank()
        e.fill_request(5)
        self.assertEqual(e.lb[512:912], [8] * 400)
        e.fill_request(600)
        self.assertEqual(e.lb[0:400], [5] * 400)                            # line >= 360 reads buffer 0
        e.set_mem_available(False)
        e.fill_request(10)
        e.fill_request(11)
        e.fill_request(11)
        e.set_mem_available(True)
        self.assertEqual([f[0] for f in e.fill_log], [5, 5, 5, 600, 10, 11, 11])
        self.assertTrue(all(r[3] for r in e.port.log if r[4] is None) and all(not r[3] for r in e.port.log if r[4] is not None))
        self.assertEqual([r[2] for r in e.port.log], [400] * 7)
        e.reset()
        self.assertEqual((e.fill_seen, e.fill_done_line), (1, 11))

    def test_view(self):                                                   # C-VIEW-1, -2, -6, C-DBL-1
        e = self.E(Params.named("GALLERY"))
        e.mmio_write(R["VIEW_BASE"], (1 << 25) - 100)
        e.mmio_write(R["VIEW_STRIDE"], 1300)
        e.mmio_write(R["VIEW_CTRL"], 1)
        e.mmio_write(R["VID_MODE"], 1)
        e.fill_request(3)
        self.assertEqual(e.fill_log[-1], (3, "ui"))
        e.vblank()
        e.fill_request(3)
        reads = [r for r in e.port.log if r[3]][-3:]
        start = ((1 << 25) - 100 + 1 * 1300) & M.MASK25
        self.assertEqual([(r[1], r[2]) for r in reads], [(start, 400), ((start + 400) & M.MASK25, 400),
                                                         ((start + 800) & M.MASK25, 400)])
        self.assertEqual(e.vlb[2048:2048 + 1200], e.mem.read(start, 1200))
        e.mmio_write(R["VIEW_BASE"], 0)                                      # not taken before the next edge
        e.fill_request(3)
        self.assertEqual([r[1] for r in e.port.log if r[3]][-3], start)
        e.reset()
        self.assertEqual(e.view_active, 0)

    def test_caps_and_params(self):                                        # C-CAP-1, C-PAR-1..3, C-SOC-1
        self.assertEqual(TalosV2(Params.named("GALLERY"), mutants=self.mutants).mmio_read(R["GFX_STATUS"]) >> 17 & 0xFF,
                         0b10011011)
        self.assertEqual(TalosV2(Params.named("TAU"), mutants=self.mutants).caps(), 0x80)
        self.assertEqual(TalosV2(Params.named("TAU", FEAT_WIDE=1, FEAT_OVERLAP=1), mutants=self.mutants).caps(), 0xE0)
        for kw in (dict(VIEW_ENABLE=1, FILL_WORDS=512), dict(VIEW_ENABLE=1, VIEW_LINE_WORDS=1000),
                   dict(VIEW_ENABLE=1, VIEW_LINE_WORDS=2400), dict(TEXT_W_DARK=[17] * 16), dict(VIEW_DBL_EN=1)):
            with self.assertRaises(ElaborationError):
                Params(**kw).validate()
        Params(FILL_WORDS=512, VIEW_LINE_WORDS=7).validate()
        Params(VIEW_ENABLE=1, VIEW_LINE_WORDS=2000).validate()

    def test_reset(self):                                                  # C-RST-1, -3, -5
        e = self.E()
        e.mmio_write(R["BLT_IDX"], 6)
        e.mmio_write(R["BLT_DATA"], 77)
        e.set_mem_available(False)
        for _ in range(300):
            e.push(op=9)
        e.reset()
        self.assertEqual((e.mmio_read(R["GFX_STATUS"]) & 0x1FFFF, e.ovf, e.fence_count), (1 << 16 | 255, 0, 0))
        self.assertEqual(e.blt["reindex"], 77)
        e.mmio_write(R["FB_ADDR"], 5)
        e.push(op=9)
        e.cpu_reset()
        self.assertEqual((e.fb_addr, len(e.queue)), (0, 1))


def mutant_case(m):
    return type("Mut_" + m, (HandChecks,), {"mutants": (m,)})


# =====================================================================================================================
class Vectors(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.files = load_vectors()
        cls.vecs = [v for _, _, vs in cls.files for v in vs]

    def test_headers(self):
        self.assertEqual(len(self.files), 23)
        for f, h, vs in self.files:
            self.assertEqual(h["version"], GV.GEN_VERSION, f)
            self.assertIn("seed", h)
            self.assertEqual(h["vectors"], len(vs))
            for v in vs:
                self.assertEqual(v["generator"]["seed"], h["seed"])
                self.assertEqual(v["generator"]["version"], GV.GEN_VERSION)

    def test_replay_all(self):
        bad = []
        for v in self.vecs:
            r = M.run_vector(v)
            mm = M.compare(v, r)
            if not mm and not r["elaboration_error"] and r["status"]["gfx_idle"] != 1 and v["id"] not in IDLE_EXEMPT:
                mm = ["not idle at the end"]
            if mm:
                bad.append((v["id"], mm[:2]))
        self.assertEqual(bad, [])
        print("\n  replayed %d vectors: all match" % len(self.vecs), file=sys.stderr)

    def test_regeneration_identical(self):
        G = GV.Gen(self.files[0][1]["seed"])
        for f in (GV.gen_rect, GV.gen_bar, GV.gen_char, GV.gen_copy, GV.gen_blit, GV.gen_sblit, GV.gen_cblit,
                  GV.gen_rrect, GV.gen_corners, GV.gen_dsb, GV.gen_fence, GV.gen_esc, GV.gen_dbuf, GV.gen_fill,
                  GV.gen_stat, GV.gen_rst, GV.gen_view, GV.gen_wide, GV.gen_ovl, GV.gen_rev, GV.gen_cap, GV.gen_if,
                  GV.gen_mem):
            f(G)
        for f, h, vs in self.files:
            regen = G.sets[h["set"]]
            self.assertEqual([json.dumps(v, separators=(",", ":")) for v in regen],
                             [json.dumps(v, separators=(",", ":")) for v in vs], f)

    def test_coverage(self):
        ids = contract_rule_ids()
        self.assertEqual(len(ids), 100)
        tagged = {r for v in self.vecs for r in v["rules"]}
        unknown = sorted(tagged - set(ids))
        uncovered = sorted(set(ids) - tagged)
        print("\n  rules: %d in contract 8.1, %d with a vector, uncovered: %s, unknown tags: %s"
              % (len(ids), len(set(ids) & tagged), uncovered or "none", unknown or "none"), file=sys.stderr)
        self.assertEqual(uncovered, [])
        self.assertEqual(unknown, [])

    def test_contract_ids_consistent(self):
        """every C-XXX-N identifier defined in sections 1..7 appears in the 8.1 list."""
        text = read_contract()
        body = text.split("## 1. Scope")[1].split("## 8. PINNED")[0]
        defined = set(re.findall(r"\*\*(C-[A-Z]+-\d+)", body))
        self.assertEqual(sorted(defined - set(contract_rule_ids())), [])

    def test_crc_definition(self):
        m = M.Memory()
        self.assertEqual(m.crc32(), zlib.crc32(M._PATTERN_BLOCK * 512) & 0xFFFFFFFF)
        m.put(3, 0xABCD)
        b = bytearray(M._PATTERN_BLOCK * 512)
        b[6], b[7] = 0xCD, 0xAB
        self.assertEqual(m.crc32(), zlib.crc32(bytes(b)) & 0xFFFFFFFF)
        self.assertEqual(M.pattern(65536 + 5), M.pattern(5))
        self.assertEqual(M.pattern(1), (0x9E37 + 0x1234) & 0xFFFF)


IDLE_EXEMPT = {"view_mode_change_during_fill_free"}

MUTANT_SETS = {"M1": "V-RECT", "M2": "V-BAR", "M3": "V-CHAR", "M4": "V-CHAR", "M5": "V-CHAR", "M6": "V-BLIT",
               "M7": "V-BLIT", "M8": "V-SBLIT", "M9": "V-CBLIT", "M10": "V-RRECT", "M11": "V-DSB", "M12": "V-DBUF",
               "M13": "V-DBUF", "M14": "V-FENCE", "M15": "V-STAT", "M16": "V-STAT", "M17": "V-FILL", "M18": "V-RECT",
               "M19": "V-BLIT", "M20": "V-VIEW", "M21": "V-FILL", "M22": "V-RST", "M23": "V-FILL", "M25": "V-CHAR",
               "M26": "V-WIDE", "M28": "V-OVL", "M29": "V-REV", "M30": "V-SBLIT", "M31": "V-CAP", "M32": "V-DBUF"}


class RedThenGreen(unittest.TestCase):
    """Each mutant must fail at least one hand check AND at least one vector of its plan set."""

    def test_mutants_killed(self):
        files = {h["set"]: vs for _, h, vs in load_vectors()}
        survivors, table = [], []
        for m in sorted(M.MUTANTS, key=lambda s: int(s[1:])):
            suite = unittest.defaultTestLoader.loadTestsFromTestCase(mutant_case(m))
            res = unittest.TestResult()
            suite.run(res)
            hand = len(res.failures) + len(res.errors)
            vkill = None
            for v in files[MUTANT_SETS[m]]:
                try:
                    r = M.run_vector(v, mutants=(m,))
                    mm = M.compare(v, r)
                except Exception as ex:                                     # a hang or crash also kills
                    mm = ["exception " + type(ex).__name__]
                if mm:
                    vkill = v["id"]
                    break
            table.append("%-4s hand checks failed %2d, first vector killed: %s" % (m, hand, vkill))
            if not hand or not vkill:
                survivors.append(m)
        print("\n  " + "\n  ".join(table), file=sys.stderr)
        self.assertEqual(survivors, [])


# =====================================================================================================================
class Weights(unittest.TestCase):
    def test_against_contract_text(self):
        text = read_contract()
        rows = {}
        for line in text.splitlines():
            m = re.match(r"\| `(TEXT_W_DARK|TEXT_W_LIGHT)` \(.*?\) \| (.*) \|$", line)
            if m:
                rows[m.group(1)] = [int(x) for x in m.group(2).split("|")]
        self.assertEqual(rows["TEXT_W_DARK"], list(M.TEXT_W_DARK_V02))
        self.assertEqual(rows["TEXT_W_LIGHT"], list(M.TEXT_W_LIGHT_V02))
        self.assertEqual(list(M.TEXT_W_DARK_V02), [int(x) for x in "0 4 6 7 8 9 10 11 12 13 13 14 15 15 16 16".split()])
        self.assertEqual(list(M.TEXT_W_LIGHT_V02), [int(x) for x in "0 0 1 2 2 3 4 4 5 6 7 8 9 11 13 16".split()])

    def test_method_shape(self):                                           # C-PAR-3, 3.4 method
        for t in (M.TEXT_W_DARK_V02, M.TEXT_W_LIGHT_V02):
            self.assertEqual((len(t), t[0], t[15]), (16, 0, 16))
            self.assertTrue(all(0 <= x <= 16 for x in t))
            self.assertTrue(all(t[i] <= t[i + 1] for i in range(15)))

    def test_against_weight_tool(self):
        import derive_text_weights as d
        self.assertEqual(tuple(d.TABLES["dark_refit"]), M.TEXT_W_DARK_V02)
        self.assertEqual(tuple(d.TABLES["light_refit"]), M.TEXT_W_LIGHT_V02)
        # C-CHAR-4: dark differs from the shipped dark table at c = 5 only, one step lower
        diff = [(c, d.TABLES["dark_shipped"][c] - M.TEXT_W_DARK_V02[c]) for c in range(16)
                if d.TABLES["dark_shipped"][c] != M.TEXT_W_DARK_V02[c]]
        self.assertEqual(diff, [(5, 1)])
        # C-CHAR-7: light differs from the shipped light table at 1, 4, 7..13, one step lower each
        diff = [(c, d.TABLES["light_in_use"][c] - M.TEXT_W_LIGHT_V02[c]) for c in range(16)
                if d.TABLES["light_in_use"][c] != M.TEXT_W_LIGHT_V02[c]]
        self.assertEqual(diff, [(c, 1) for c in (1, 4, 7, 8, 9, 10, 11, 12, 13)])
        self.assertEqual(tuple(d.TABLES["dark_shipped"]), GV.SHIPPED_DARK)
        self.assertEqual(tuple(d.TABLES["light_in_use"]), GV.SHIPPED_LIGHT)

    def test_mix_equals_tool_arithmetic(self):                             # C-CHAR-3 vs engine_mix565
        import derive_text_weights as d
        e = TalosV2(Params.named("TAU"))
        bad = 0
        for wt in range(17):
            for shift, mask in ((11, 31), (5, 63), (0, 31)):
                for f in range(mask + 1):
                    for b in range(mask + 1):
                        fg = (f << shift) | (0x5555 & ~(mask << shift))
                        bg = (b << shift) | (0x2AAA & ~(mask << shift))
                        bad += e.mix(fg, bg, wt) != d.engine_mix565(bg, fg, wt)
        self.assertEqual(bad, 0)

    def test_fit_reproducible_if_themes_present(self):
        import derive_text_weights as d
        dark, light = d.theme_pairs("dark"), d.theme_pairs("light")
        if not dark or not light:
            print("\n  themes/*.json not in the clean room: the theme fit cannot be re-run here (reported)",
                  file=sys.stderr)
            t1, _ = d.derive([((255, 255, 255), (0, 0, 0), 1.0)])
            self.assertEqual((t1[0], t1[15]), (0, 16))                       # the method still runs on one pair
            return
        self.assertEqual(tuple(d.derive(dark)[0]), M.TEXT_W_DARK_V02)
        self.assertEqual(tuple(d.derive(light)[0]), M.TEXT_W_LIGHT_V02)


if __name__ == "__main__":
    prog = unittest.main(exit=False, verbosity=1)
    r = prog.result
    print("\nTOTAL: %d tests run, %d failures, %d errors" % (r.testsRun, len(r.failures), len(r.errors)))
    sys.exit(0 if r.wasSuccessful() else 1)
