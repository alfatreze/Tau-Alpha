#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Tests for the Talos v2 model (contract v0.2, G1 cold rebuild B). Run: python3 model/test_model.py (exit 0 = pass).

1. Hand-computed checks of the contract rules, written independently of the model's internals (public API only).
2. Weight tables: contract text, C-PAR-3 ranges, C-CHAR-4/-7 differences, the weight tool's arithmetic and tables.
3. Every vector file replays on the model; every file carries generator version and seed; regeneration is identical.
4. Coverage: every rule identifier of the contract has at least one vector.
5. Red-then-green: each deliberately broken model variant (mutant) fails at least one vector of its set.
"""
import json
import os
import re
import sys
import unittest

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.abspath(os.path.join(HERE, '..', '..', '..', '..'))      # the repository root (imported from the cold G1 tree, 2026-12-11)
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.join(ROOT, "tools"))
import talos_v2_model as T  # noqa: E402
import gen_vectors as G  # noqa: E402

CONTRACT = os.path.join(ROOT, "docs", "specs", "features", "talos", "TALOS_ENGINE_V2_CONTRACT.md")
VEC_DIR = os.path.join(ROOT, "work", "talos_v2_g1", "b", "vectors")
TAU = T.NAMED_SETS["TAU"]
GALLERY = T.NAMED_SETS["GALLERY"]


def contract_rule_ids():
    with open(CONTRACT) as fh:
        text = fh.read()
    return set(m.group(1) for m in re.finditer(r"\*\*(C-[A-Z]+-\d+) (PINNED|MATCH|FREE|CHANGE|OPT-IN|REQUIREMENT)", text))


def load_vectors():
    out = []
    for f in sorted(os.listdir(VEC_DIR)):
        if f.endswith(".jsonl"):
            with open(os.path.join(VEC_DIR, f)) as fh:
                out += [json.loads(line) for line in fh if line.strip()]
    return out


VECTORS = load_vectors()


def snapshot(m, addrs):
    return {a: m.mem.read(a) for a in addrs}


class HandChecks(unittest.TestCase):
    def test_rect_run_bar(self):
        m = T.TalosV2(TAU)
        before = snapshot(m, range(512 * 9, 512 * 14))
        m.push(1, addr=512 * 10 + 3, w=4, h=2, fg=0xABCD)
        m.push(0, addr=512 * 13, w=5, h=200, fg=0x1111)           # RUN: h ignored
        m.wait_idle()
        for a, v in before.items():
            y, x = divmod(a, 512)
            inside = (y in (10, 11) and 3 <= x < 7)
            run = (y == 13 and x < 5)
            want = 0xABCD if inside else 0x1111 if run else v
            self.assertEqual(m.mem.read(a), want, hex(a))
        # BAR: lit = min(L, h), nothing above the bar (C-BAR-1)
        for L in (0, 1, 9, 10, 11, 300):
            m = T.TalosV2(TAU)
            before = snapshot(m, range(0, 512 * 12))
            m.push(5, addr=512, w=2, h=10, glyph=L & 127, glyph_hi=L >> 7, fg=1, bg=2)
            m.wait_idle()
            lit = min(L, 10)
            for a, v in before.items():
                y, x = divmod(a, 512)
                if x < 2 and 1 <= y <= 10:
                    want = 2 if (y - 1) < 10 - lit else 1
                else:
                    want = v
                self.assertEqual(m.mem.read(a), want, (L, hex(a)))

    def test_corners_gallery_cases(self):
        """C-CORN-1, the two cases written in the contract."""
        for (w, h, r, table, expect) in (
                (10, 6, 2, {2: 1, 1: 0}, {0: [(0, 1), (9, 10)], 5: [(0, 1), (9, 10)]}),
                (20, 9, 3, {3: 3, 2: 1, 1: 0}, {0: [(0, 3), (17, 20)], 8: [(0, 3), (17, 20)],
                                                1: [(0, 1), (19, 20)], 7: [(0, 1), (19, 20)]})):
            m = T.TalosV2(GALLERY, 10)
            tab = [0] * 16
            for k, v in table.items():
                tab[k] = v
            m.load_corners(tab)
            A = 512 * 20 + 7
            before = snapshot(m, [A + 512 * y + x for y in range(-1, h + 1) for x in range(-1, w + 1)])
            m.push(10, addr=A, w=w, h=h, glyph=r, fg=0x1111, bg=0xBEEF)
            m.wait_idle()
            for a, v in before.items():
                y, x = divmod(a - A + 1, 512)
                x -= 1
                hit = any(x0 <= x < x1 for x0, x1 in expect.get(y, []))
                self.assertEqual(m.mem.read(a), 0xBEEF if hit else v, (w, h, y, x))

    def test_rrect_fill_then_corners(self):
        m = T.TalosV2(TAU)
        m.load_corners([0, 1, 2, 4] + [0] * 12)
        A = 512 * 30
        m.push(8, addr=A, w=12, h=8, glyph=3, fg=7, bg=9)
        m.wait_idle()
        row = lambda y: [m.mem.read(A + 512 * y + x) for x in range(12)]
        self.assertEqual(row(0), [9] * 4 + [7] * 4 + [9] * 4)        # cut TABLE[3] = 4
        self.assertEqual(row(1), [9, 9] + [7] * 8 + [9, 9])          # cut TABLE[2] = 2
        self.assertEqual(row(2), [9] + [7] * 10 + [9])               # cut TABLE[1] = 1
        self.assertEqual(row(3), [7] * 12)
        self.assertEqual(row(7), row(0))
        m2 = T.TalosV2(TAU)
        m2.push(8, addr=A, w=12, h=8, glyph=100, fg=7, bg=9)          # 7-bit field clamped to 15
        m2.load_corners([0] * 16)
        m2.wait_idle()
        self.assertEqual([m2.mem.read(A + x) for x in range(12)], [7] * 12)

    def test_glyph_index(self):
        gi = T.glyph_index
        self.assertEqual([gi(c, 1) for c in (0x00, 0x1F, 0x20, 0x41, 0x7E, 0x7F, 0x9F, 0xA0, 0xFF)],
                         [0, 0, 0, 33, 94, 0, 0, 95, 190])
        self.assertEqual([gi(c, 0) for c in (0x20, 0x7E, 0x7F, 0x41)], [0, 94, 0, 33])

    def test_char_pixel_and_font_layout(self):
        """C-FONT-1 layout and C-CHAR-3 mix for one pixel of a hand-made glyph, 1x and 3x."""
        m = T.TalosV2(TAU)
        g = 0x42 - 0x20
        font = [0] * T.FONT_WORDS
        font[32 * g + 2 * 5 + 1] = 0xC << (4 * 3)          # row 5, pixel 8 + 3 = 11 has coverage 12
        m.load_font(font)
        m.push(2, addr=512 * 50, glyph=0x42, fg=0xFFFF, bg=0x0000)
        m.push(2, addr=512 * 100, glyph=0x42, sx=3, sy=3, fg=0xF800, bg=0x001F)
        m.wait_idle()
        wt = T.TEXT_W_DARK_V02[12]                         # 15
        want = ((31 * wt) // 16) << 11 | ((63 * wt) // 16) << 5 | (31 * wt) // 16
        self.assertEqual(m.mem.read(512 * 55 + 11), want)
        self.assertEqual(m.mem.read(512 * 55 + 10), 0)
        # 3x: output (i, j) uses source (floor(i/3), floor(j/3)): pixel 11, row 5 -> i 33..35, j 15..17
        want3 = ((31 * wt) // 16) << 11 | ((31 * (16 - wt)) // 16)
        for j in range(48):
            for i in range(48):
                v = m.mem.read(512 * (100 + j) + i)
                self.assertEqual(v, want3 if (i // 3 == 11 and j // 3 == 5) else 0x001F, (i, j))

    def test_text_mix_floor(self):
        self.assertEqual(T.text_mix(0xFFFF, 0x0000, 9), (31 * 9 // 16) << 11 | (63 * 9 // 16) << 5 | 31 * 9 // 16)
        self.assertEqual(T.text_mix(0x1234, 0x5678, 0), 0x5678)
        self.assertEqual(T.text_mix(0x1234, 0x5678, 16), 0x1234)

    def test_blend(self):
        bw = T.blend_word
        self.assertEqual(bw(0xFFFF, 0x0000, 0, 0), 0x0000)
        self.assertEqual(bw(0xFFFF, 0x0000, 0, 255), (31 * 255 // 256) << 11 | (63 * 255 // 256) << 5 | 31 * 255 // 256)
        self.assertEqual(bw(0x0841, 0x1082, 1, 0), ((1 + 2) // 2) << 11 | ((2 + 4) // 2) << 5 | (1 + 2) // 2)
        self.assertEqual(bw(0xFFFF, 0xFFFF, 2, 0), 0xFFFF)
        self.assertEqual(bw(0x0841, 0x0000, 3, 0), 0)
        self.assertEqual(bw(0xFFFF, 0x0000, 4, 0), (31 // 4) << 11 | (63 // 4) << 5 | 31 // 4)
        self.assertEqual(bw(0xFFFF, 0x0000, 7, 0), bw(0xFFFF, 0x0000, 4, 0))

    def test_blit_key_blend_cblit(self):
        m = T.TalosV2(TAU)
        for f, v in ((0, 512 * 600), (2, 0), (4, 1 << 16 | 0x0F0F), (5, 1 | 0 << 1 | 128 << 8)):
            m.mmio_write(T.R_BLT_IDX, f)
            m.mmio_write(T.R_BLT_DATA, v)
        src = [0x0F0F, 0xFFFF, 0x0000]
        for i, v in enumerate(src):
            m.mem.write(512 * 600 + i, v)
        for i in range(3):
            m.mem.write(512 * 3 + i, 0x0000)
        m.push(4, addr=512 * 3, w=3, h=1)
        m.wait_idle()
        self.assertEqual([m.mem.read(512 * 3 + i) for i in range(3)], [0x0000, T.blend_word(0xFFFF, 0, 0, 128), 0])
        m.mmio_write(T.R_BLT_IDX, 6)
        m.mmio_write(T.R_BLT_DATA, 250)
        m.load_clut(list(range(256)))
        m.mem.write(512 * 600, 0xAB0A)
        m.push(7, addr=512 * 4, w=1, h=1)
        m.wait_idle()
        self.assertEqual(m.mem.read(512 * 4), (0x0A + 250) & 255)

    def test_sblit_and_dsblit_geometry(self):
        m = T.TalosV2(GALLERY, 10)
        for f, v in ((0, 0), (1, 512), (2, 1 << 20), (3, 512)):
            m.mmio_write(T.R_BLT_IDX, f)
            m.mmio_write(T.R_BLT_DATA, v)
        S = 512 * 700
        m.push(6, addr=0, w=60, h=60, sx=3, sy=3, fg=S >> 16, bg=S & 0xFFFF)
        m.wait_idle()
        self.assertEqual(sorted(set(a // 512 - 2048 for a in m.writes)), list(range(127)))
        self.assertEqual(sorted(set(a % 512 for a in m.writes)), list(range(127)))
        self.assertEqual(m.mem.read((1 << 20) + 512 * 126 + 126), m.mem.read(S + 512 * 42 + 42))
        # 1.5x: extent floor(3s/2), column floor(2i/3)
        m2 = T.TalosV2(TAU)
        m2.mmio_write(T.R_BLT_IDX, 2)
        m2.mmio_write(T.R_BLT_DATA, 1 << 20)
        m2.push(6, addr=0, w=43, h=1, sx=1, sy=0, fg=S >> 16, bg=S & 0xFFFF)
        m2.wait_idle()
        self.assertEqual(len(m2.writes), 64)
        self.assertEqual([m2.mem.read((1 << 20) + i) for i in range(64)], [m2.mem.read(S + (2 * i) // 3) for i in range(64)])
        # DSBLIT 1:2 on a 4 x 2 source: one output = rounded average of the four taps
        m3 = T.TalosV2(GALLERY, 10)
        m3.mmio_write(T.R_BLT_IDX, 2)
        m3.mmio_write(T.R_BLT_DATA, 1 << 20)
        px = [0x0001, 0x0002, 0x0800, 0x0020, 0x0000, 0x0000, 0x0000, 0x0000]
        for i, v in enumerate(px[:4]):
            m3.mem.write(S + i, v)
        for i, v in enumerate(px[4:]):
            m3.mem.write(S + 512 + i, v)
        m3.push(11, addr=0, w=4, h=2, sx=2, sy=2, fg=S >> 16, bg=S & 0xFFFF)
        m3.wait_idle()
        # taps (0,0),(1,0),(0,1),(1,1): blue 1+2+0+0 = 3 -> (3+2)//4 = 1; second output X=2: red 1 -> (1+2)//4 = 0,
        # green 1 -> 0
        self.assertEqual(m3.mem.read(1 << 20), 0x0001)
        self.assertEqual(m3.mem.read((1 << 20) + 1), 0x0000)
        self.assertEqual(len(m3.writes), 2)

    def test_queue_and_fence(self):
        m = T.TalosV2(TAU)
        m.set_mem_ready(False)
        acc = sum(m.push(0, w=1) for _ in range(300))
        self.assertEqual((acc, m.status()["ovf"], m.status()["free"], m.mmio_read(T.R_FB_GO) & 1), (255, 45, 0, 1))
        m = T.TalosV2(TAU)
        m.push(1, w=4, h=4)
        m.step(1)                                            # dispatched
        m.set_mem_ready(False)
        acc = sum(m.push(0, w=1) for _ in range(299))
        self.assertEqual((acc, m.status()["ovf"]), (255, 44))
        m.set_mem_ready(True)
        m.wait_idle()
        self.assertEqual(m.status()["retired"], 256)
        m = T.TalosV2(TAU)
        for k in range(5):
            m.push(9)
            m.push(12)
        self.assertEqual(m.mmio_read(T.R_GFX_STATUS) >> 16 & 1, 0)
        m.wait_idle()
        self.assertEqual((m.mmio_read(T.R_GFX_FENCE), m.mmio_read(T.R_GFX_STATUS) >> 16 & 1), (5, 1))

    def test_dbuf_row_rule(self):
        m = T.TalosV2(TAU)
        m.set_dbuf_cpu(1)
        a = 512 * 359 + 500
        before = [m.mem.read(a + x) for x in range(20)]
        m.push(1, addr=a, w=20, h=2, fg=0x7777)
        m.wait_idle()
        self.assertEqual([m.mem.read(T.BUF1 + a + x) for x in range(20)], [0x7777] * 20)   # row 0 moves whole
        self.assertEqual([m.mem.read(a + x) for x in range(20)], before)
        self.assertEqual([m.mem.read(a + 512 + x) for x in range(20)], [0x7777] * 20)       # row 1 starts >= 184,320

    def test_fill_and_flip(self):
        m = T.TalosV2(TAU)
        for row in (100, 360):
            m.mem.write(512 * row, 0x1000 + row)
            m.mem.write(T.BUF1 + 512 * row, 0x2000 + row)
        m.flip_request()
        m.fill_request(100)
        m.run()
        self.assertEqual(m.lb[0], 0x1064)               # no edge yet: buffer 0
        m.vblank()
        m.fill_request(100)
        m.run()
        self.assertEqual(m.lb[0], 0x2064)               # line 100 from buffer 1 after the edge
        m.fill_request(360)
        m.run()
        self.assertEqual(m.lb[0], 0x1168)               # line 360 from buffer 0 although buffer 1 is displayed
        self.assertEqual(m.fill_reports, [100, 100, 360])
        m2 = T.TalosV2(TAU)
        m2.mem.write(512 * 360, 0x1168)
        m2.mem.write(T.BUF1 + 512 * 360, 0x2168)
        m2.flip_request()
        m2.vblank()
        m2.fill_request(360)
        m2.run()
        self.assertEqual(m2.lb[0], 0x1168)              # lines >= 360 read buffer 0
        self.assertEqual((m2.fill_seen, m2.fill_done_line), (1, 360))

    def test_overlap_snapshot_and_rev(self):
        base = 512 * 100 + 60
        for params, rev in ((dict(TAU, FEAT_OVERLAP=1), 0), (dict(TAU), 1)):
            m = T.TalosV2(params)
            area = [base - 1600 + 512 * y + x for y in range(32) for x in range(90)]
            for a in area:
                m.mem.write(a, (a * 7 + 3) & 0xFFFF)
            orig = snapshot(m, [base + 512 * y + x for y in range(12) for x in range(64)])
            m.push(3, addr=base + 512 * 3, w=64, h=12, fg=base >> 16, bg=base & 0xFFFF, rev=rev)
            m.wait_idle()
            for y in range(12):
                for x in range(64):
                    self.assertEqual(m.mem.read(base + 512 * (y + 3) + x), orig[base + 512 * y + x])
        m = T.TalosV2(TAU)
        m.push(4, addr=512 * 10, w=5, h=4, rev=1)
        m.wait_idle()
        self.assertEqual([a for _, a, _ in m.write_log], [512 * 13, 512 * 12, 512 * 11, 512 * 10])
        m = T.TalosV2(TAU)
        m.push(1, addr=512 * 10, w=5, h=4, rev=1)
        m.wait_idle()
        self.assertEqual([a for _, a, _ in m.write_log], [512 * 10, 512 * 11, 512 * 12, 512 * 13])

    def test_caps_and_elaboration(self):
        self.assertEqual(T.caps_of(T.elaborate(TAU)), 0x80)
        self.assertEqual(T.caps_of(T.elaborate(GALLERY)), 0x80 | 1 | 2 | 8 | 16)
        self.assertEqual(T.caps_of(T.elaborate(dict(TAU, FEAT_WIDE=1, FEAT_OVERLAP=1, FEAT_ESC=1))), 0x80 | 4 | 32 | 64)
        m = T.TalosV2(GALLERY, 10)
        self.assertEqual(m.mmio_read(T.R_GFX_STATUS) >> 17 & 0xFF, 0x9B)
        self.assertEqual(m.mmio_read(T.R_GFX_STATUS) >> 25 & 0x3F, 0)
        for bad in (dict(FILL_WORDS=512, VIEW_ENABLE=1), dict(VIEW_ENABLE=1, VIEW_LINE_WORDS=1000),
                    dict(VIEW_ENABLE=1, VIEW_LINE_WORDS=2400), dict(TEXT_W_DARK=[17] * 16), dict(VIEW_DBL_EN=1)):
            self.assertRaises(T.ElaborationError, T.elaborate, bad)
        T.elaborate(dict(FILL_WORDS=512, VIEW_LINE_WORDS=1000))

    def test_registers(self):
        m = T.TalosV2(TAU)
        m.mmio_write(T.R_BLT_IDX, 7)
        m.mmio_write(T.R_BLT_DATA, 42)
        m.mmio_write(T.R_BLT_DATA, 1234)
        self.assertEqual((m.reindex, m.src_base, m.blt_idx), (42, 1234, 1))
        for _ in range(4097):
            m.mmio_write(T.R_FONT_IDX, 6111)
            m.mmio_write(T.R_FONT_DATA, 0)
        self.assertEqual(m.mmio_read(T.R_FONT_CTRL), 1 << 31 | 1 << 16 | 6112)
        m.mmio_write(T.R_CLUT_IDX, 255)
        m.mmio_write(T.R_CLUT_DATA, 5)
        m.mmio_write(T.R_CLUT_DATA, 6)
        self.assertEqual((m.clut[255], m.clut[0]), (5, 6))

    def test_reset(self):
        m = T.TalosV2(TAU)
        m.fill_request(12)
        m.run()
        m.set_mem_ready(False)
        for _ in range(10):
            m.push(1, addr=0, w=3, h=3, fg=1)
        m.push(9)
        m.reset()
        st = m.status()
        self.assertEqual((st["idle"], st["free"], st["fence"], st["ovf"], st["fill_seen"], st["fill_done_line"]),
                         (1, 255, 0, 0, 1, 12))
        m.set_mem_ready(True)
        m.run()
        self.assertEqual(len(m.writes), 0)


class V03Clarifications(unittest.TestCase):
    """Contract v0.3 clusters F1, F2, F4, T3 (reproducers in work/talos-g1-compare/repro)."""

    def test_f1_fill_pending_at_reset_is_served(self):
        m = T.TalosV2(TAU)
        m.set_mem_ready(False)
        m.fill_request(7)
        m.reset()
        m.set_mem_ready(True)
        m.run()
        st = m.status()
        self.assertEqual((st["fill_seen"], st["fill_done_line"], st["fill_done_count"]), (1, 7, 1))
        self.assertEqual(m.fill_reports, [7])

    def test_f2_vid_mode_pending(self):
        m = T.TalosV2(GALLERY)
        m.mmio_write(0x280, 1)
        self.assertEqual(m.mmio_read(0x280), 0x6)
        self.assertEqual(m.view_en_in, 1)
        m.vblank()
        self.assertEqual(m.mmio_read(0x280), 0x10005)
        m.mmio_write(0x280, 1)                      # same as latched: not pending
        self.assertEqual(m.mmio_read(0x280) & 2, 0)

    def test_f4_overlap_blend_dst_rows_overlap(self):
        base = 512 * 40
        res = []
        for ovl in (0, 1):
            m = T.TalosV2(dict(TAU, FEAT_OVERLAP=ovl))
            for i in range(4096):
                m.mem.write(262144 + i, (i * 37 + 5) & 0xFFFF)
                m.mem.write(32768 + i, (i * 11 + 9) & 0xFFFF)
            m.mmio_write(0xC0, 0)
            for v in (262144, 512, 32768, 16, 0, 3, 0):    # src_base, src_stride, dst_base, dst_stride, key, blend
                m.mmio_write(0xC4, v)
            m.push(4, w=32, h=4)
            m.wait_idle()
            res.append([m.mem.read(32768 + i) for i in range(16 * 3 + 32)])
        self.assertEqual(res[0], res[1])
        # a real source/destination overlap is still a snapshot (C-OVL-1)
        m = T.TalosV2(dict(TAU, FEAT_OVERLAP=1))
        m.push(3, addr=100 + 512, w=8, h=3, fg=0, bg=100)
        m.step(1)
        m.step(1)
        self.assertIsNotNone(m._snap)
        m = T.TalosV2(dict(TAU, FEAT_OVERLAP=1))
        m.push(3, addr=5000, w=8, h=3, fg=0, bg=100)
        m.step(2)
        self.assertIsNone(m._snap)

    def test_t3_row_split_at_crossing(self):
        m = T.TalosV2(TAU)
        m.push(1, addr=524283, w=10, h=1, fg=0xABCD)
        m.wait_idle()
        wr = [(a, n) for k, a, n, f, q in m.reqs if k.startswith("wr")]
        self.assertEqual(wr, [(524283, 5), (0, 5)])
        self.assertEqual(m.mem.read(0), 0xABCD)
        m = T.TalosV2(TAU)                                    # blit class, 2^25
        for i in range(6):
            m.mem.write((1 << 25) - 3 + i if i < 3 else i - 3, i + 1)
        m.mmio_write(0xC0, 0)
        m.mmio_write(0xC4, (1 << 25) - 3)
        m.mmio_write(0xC0, 2)
        m.mmio_write(0xC4, 1 << 20)
        m.push(4, addr=0, w=6, h=1)
        m.wait_idle()
        rd = [(a, n) for k, a, n, f, q in m.reqs if k == "rd"]
        self.assertEqual(rd, [((1 << 25) - 3, 3), (0, 3)])


class WordCounts(unittest.TestCase):
    """Contract 7.3 word-count ceilings and C-MEM-5 lengths, on the model's own request log."""

    def run1(self, params, op, decode=None, sticky=(), corners=None, **kw):
        m = T.TalosV2(params, decode)
        for f, v in sticky:
            m.mmio_write(T.R_BLT_IDX, f)
            m.mmio_write(T.R_BLT_DATA, v)
        if corners:
            m.load_corners(corners)
        m.push(op, **kw)
        m.wait_idle()
        rd = sum(n for k, _, n, fill, _ in m.reqs if k == "rd" and not fill)
        wr = sum(n for k, _, n, fill, _ in m.reqs if k != "rd")
        self.assertTrue(all(1 <= n <= 512 for _, _, n, _, _ in m.reqs))
        return rd, wr

    def test_ceilings(self):
        S = dict(fg=(512 * 700) >> 16, bg=(512 * 700) & 0xFFFF)
        self.assertEqual(self.run1(TAU, 1, addr=0, w=127, h=16), (0, 127 * 16))
        self.assertEqual(self.run1(TAU, 2, addr=0, sx=3, sy=3), (0, 48 * 48))
        rd, wr = self.run1(TAU, 4, sticky=((4, 1 << 16 | 7), (5, 1)), addr=0, w=127, h=16, **S)
        self.assertTrue(rd <= 2 * 127 * 16 and wr <= 127 * 16)
        for sx in range(4):
            rd, wr = self.run1(TAU, 6, sticky=((2, 1 << 20),), addr=0, w=40, h=40, sx=sx, sy=sx, **S)
            out = min(127, 40 * T.SBLIT_RATIO[sx][1] // T.SBLIT_RATIO[sx][0]) ** 2
            self.assertTrue(rd <= out and wr == out, (sx, rd, wr, out))
        for sx in range(4):
            rd, wr = self.run1(GALLERY, 11, 10, sticky=((2, 1 << 20),), addr=0, w=120, h=120, sx=sx, sy=sx, **S)
            out = min(127, 120 * T.DSBLIT_RATIO[sx][0] // T.DSBLIT_RATIO[sx][1]) ** 2
            self.assertTrue(rd <= 4 * out and wr == out, (sx, rd, wr, out))
        tab = [0, 1, 2, 4, 6, 7, 8, 9, 10, 11, 12, 13, 13, 14, 14, 15]
        rd, wr = self.run1(TAU, 8, corners=tab, addr=0, w=100, h=50, glyph=8)
        cuts = sum(tab[8 - k] for k in range(8))
        self.assertTrue(rd == 0 and wr <= 100 * 50 + 4 * cuts)
        rd, wr = self.run1(GALLERY, 10, 10, corners=tab, addr=0, w=100, h=50, glyph=8)
        self.assertTrue(rd == 0 and wr <= 4 * cuts)
        self.assertEqual(self.run1(TAU, 9), (0, 0))


class WeightTables(unittest.TestCase):
    def test_contract_text(self):
        with open(CONTRACT) as fh:
            text = fh.read()
        rows = {}
        for name in ("TEXT_W_DARK", "TEXT_W_LIGHT"):
            line = [ln for ln in text.splitlines() if ln.startswith("| `%s`" % name) and "v0.2 default" in ln][0]
            rows[name] = [int(x) for x in line.split("|")[2:18]]
        self.assertEqual(rows["TEXT_W_DARK"], list(T.TEXT_W_DARK_V02))
        self.assertEqual(rows["TEXT_W_LIGHT"], list(T.TEXT_W_LIGHT_V02))
        self.assertEqual(list(T.TEXT_W_DARK_V02), [0, 4, 6, 7, 8, 9, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16])
        self.assertEqual(list(T.TEXT_W_LIGHT_V02), [0, 0, 1, 2, 2, 3, 4, 4, 5, 6, 7, 8, 9, 11, 13, 16])

    def test_ranges_and_method_constraints(self):
        for t in (T.TEXT_W_DARK_V02, T.TEXT_W_LIGHT_V02):
            self.assertEqual(len(t), 16)
            self.assertTrue(all(0 <= x <= 16 for x in t))              # C-PAR-3
            self.assertEqual((t[0], t[15]), (0, 16))                  # method: T[0] = 0, T[15] = 16
            self.assertTrue(all(t[i] <= t[i + 1] for i in range(15)))  # method: made non-decreasing

    def test_change_rules_against_tool_tables(self):
        import derive_text_weights as d
        self.assertEqual(list(d.TABLES["dark_refit"]), list(T.TEXT_W_DARK_V02))
        self.assertEqual(list(d.TABLES["light_refit"]), list(T.TEXT_W_LIGHT_V02))
        sd = d.TABLES["dark_shipped"]
        diff_d = [c for c in range(16) if sd[c] != T.TEXT_W_DARK_V02[c]]
        self.assertEqual(diff_d, [5])                                  # C-CHAR-4: c = 5 only
        self.assertEqual(T.TEXT_W_DARK_V02[5], sd[5] - 1)             # one step lower
        sl = d.TABLES["light_in_use"]
        diff_l = [c for c in range(16) if sl[c] != T.TEXT_W_LIGHT_V02[c]]
        self.assertEqual(diff_l, [1, 4, 7, 8, 9, 10, 11, 12, 13])      # C-CHAR-7
        self.assertTrue(all(T.TEXT_W_LIGHT_V02[c] == sl[c] - 1 for c in diff_l))

    def test_model_mix_is_tool_engine_mix(self):
        """The model's C-CHAR-3 arithmetic equals the tool's engine_mix565 on every field pair and weight."""
        import derive_text_weights as d
        bad = 0
        for w in range(17):
            for shift, mask in ((11, 31), (5, 63), (0, 31)):
                for f in range(mask + 1):
                    for b in range(mask + 1):
                        fg = (f << shift) | (0x5555 & ~(mask << shift))
                        bg = (b << shift) | (0x2AAA & ~(mask << shift))
                        if T.text_mix(fg, bg, w) != d.engine_mix565(bg, fg, w):
                            bad += 1
        self.assertEqual(bad, 0)

    def test_refit_reproducible_if_themes_present(self):
        import derive_text_weights as d
        if not d.theme_pairs("dark"):
            self.skipTest("themes/*.json are not in this tree: the fit itself cannot be re-run here (REPORT.md)")
        self.assertEqual(d.derive(d.theme_pairs("dark"))[0], list(T.TEXT_W_DARK_V02))
        self.assertEqual(d.derive(d.theme_pairs("light"))[0], list(T.TEXT_W_LIGHT_V02))


class Vectors(unittest.TestCase):
    def test_all_vectors_pass(self):
        self.assertGreater(len(VECTORS), 300)
        fails = []
        for v in VECTORS:
            errs = T.check_vector(v)
            if errs:
                fails.append((v["id"], errs[:2]))
        self.assertEqual(fails, [])

    def test_generator_version_and_seed(self):
        for v in VECTORS:
            gen = v["generator"]
            self.assertEqual((gen["version"], gen["seed"]), (G.GEN_VERSION, G.DEFAULT_SEED), v["id"])

    def test_regeneration_identical(self):
        sets = G.generate(G.DEFAULT_SEED)
        regen = [v for name in sorted(sets) for v in sets[name]]
        self.assertEqual(json.dumps(regen, sort_keys=True), json.dumps(VECTORS, sort_keys=True))

    def test_coverage(self):
        ids = contract_rule_ids()
        self.assertEqual(len(ids), 100)
        covered = set(r for v in VECTORS for r in v["rules"])
        self.assertEqual(sorted(ids - covered), [], "rule IDs without a vector")
        self.assertEqual(sorted(covered - ids), [], "vectors naming rules the contract does not define")


# mutant -> vector sets that must kill it (plan section 5 numbering where one exists)
MUTANTS = {
    "M1_rect_short": ["V-RECT"], "M2_bar_noclamp": ["V-BAR"], "M3_glyph_no_bit7": ["V-CHAR"],
    "M4_tables_swapped": ["V-CHAR"], "M5_mix_round": ["V-CHAR"], "M6_blend255": ["V-BLIT"],
    "M7_key_ignored": ["V-BLIT"], "M8_sblit_no_row_clamp": ["V-SBLIT"], "M9_cblit_no_reindex": ["V-CBLIT"],
    "M10_cut_index_k": ["V-RRECT", "V-CORN"], "M10_corners_fg": ["V-CORN"], "M10_corners_fill": ["V-CORN"],
    "M11_dsb_trunc": ["V-DSB"], "M12_dbuf_blit": ["V-DBUF"], "M13_flip_immediate": ["V-DBUF", "V-FILL"],
    "M14_fence_counts_all": ["V-FENCE"], "M15_idle_ignores_inflight": ["V-STAT"], "M16_full_accepts": ["V-STAT"],
    "M17_fill_399": ["V-FILL"], "M19_word_by_word": ["V-BLIT", "V-SBLIT", "V-WIDE"],
    "M20_view_stride_ignored": ["V-VIEW"], "M21_fill_offset_all": ["V-FILL"], "M22_reset_clears_fill": ["V-RST"],
    "M23_fill_drop_second": ["V-FILL"], "M24_fill_report_first": ["V-FILL"], "M25_old_dark": ["V-CHAR"],
    "M26_wide_mod128": ["V-WIDE"], "M27_wide_chunked": ["V-WIDE"], "M28_overlap_topdown": ["V-OVL"],
    "M29_rev_ignored": ["V-REV"], "M29_rev_on_rect": ["V-REV"], "M31_caps_wrong": ["V-CAP"],
    "M32_dbuf_per_word": ["V-DBUF"],
}


class RedThenGreen(unittest.TestCase):
    def test_each_mutant_is_killed(self):
        survivors = []
        for mut, sets in MUTANTS.items():
            killed = False
            for v in VECTORS:
                if v["set"] in sets:
                    try:
                        if T.check_vector(v, mutants=(mut,)):
                            killed = True
                            break
                    except Exception:
                        killed = True                      # a crash or hang guard also counts as caught
                        break
            if not killed:
                survivors.append(mut)
        self.assertEqual(survivors, [])

    def test_green_model_passes_the_same_sets(self):
        for v in VECTORS[:40]:
            self.assertEqual(T.check_vector(v), [], v["id"])


if __name__ == "__main__":
    unittest.main(verbosity=1)
