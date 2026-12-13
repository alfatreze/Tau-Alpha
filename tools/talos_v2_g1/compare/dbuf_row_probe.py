#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""C-DBUF-4 probe: a racing DBUF_CPU change (0 -> 1) after n engine steps of one frame-offset command; every row must
land whole in ONE buffer (which rows move is FREE, C-ORD-5). Each model is checked against itself:
the reference row is the same command run with the buffer fixed at 0 (row in buffer 0) and fixed at 1 (buffer 1).

  python3 dbuf_row_probe.py            -> prints, per model and command, the step counts that split a row
Writes stimulus/own_dbuf_race.jsonl (the swept stimuli, neutral format) for the main differential as well.
"""
import json
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(os.path.abspath(os.path.join(HERE, "..", "..", "..")), "work", "talos_v2_g1", "compare")
sys.path.insert(0, HERE)
import adapters as AD  # noqa: E402

BUF1 = 1 << 20
CASES = {
    "RRECT": ("GALLERY", dict(op=8, addr=100 * 512 + 20, w=50, h=12, fg=0x1111, bg=0x2222, glyph=3), 50, 12),
    "RRECT_r_gt_half_h": ("GALLERY", dict(op=8, addr=100 * 512 + 20, w=50, h=4, fg=0x1111, bg=0x2222, glyph=3), 50, 4),
    "CORNERS": ("GALLERY", dict(op=10, addr=100 * 512 + 20, w=50, h=12, fg=0x1111, bg=0x2222, glyph=3), 50, 12),
    "CORNERS_r_gt_half_h": ("GALLERY", dict(op=10, addr=100 * 512 + 20, w=50, h=4, fg=0x1111, bg=0x2222, glyph=3),
                            50, 4),
    "RECT": ("TAU", dict(op=1, addr=100 * 512 + 20, w=50, h=12, fg=0x1111), 50, 12),
    "BAR": ("TAU", dict(op=5, addr=100 * 512 + 20, w=50, h=12, fg=0x1111, bg=0x2222, glyph=5), 50, 12),
    "CHAR": ("TAU", dict(op=2, addr=100 * 512 + 20, fg=0xFFFF, bg=0x0000, glyph=0x41), 16, 16),
    "COPY": ("TAU", dict(op=3, addr=100 * 512 + 20, w=50, h=12, fg=0, bg=200 * 512), 50, 12),
}
CORNERS = [0, 1, 2, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16]
SETS = {"TAU": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1),
        "GALLERY": dict(BLIT_BLEND_ENABLE=1, DBUF_ENABLE=1, FONT_RAM_ENABLE=1, FEAT_CORNERS=1, FEAT_DSBLIT=1,
                        VIEW_ENABLE=1, VIEW_DBL_EN=1)}


def stim(name, n, pre_buf=None):
    setname, cmd, w, h = CASES[name]
    acts = [["push", cmd, 1]]
    if pre_buf is not None:
        acts = [["dbuf_cpu", pre_buf]] + acts
    else:
        acts += [["step", n], ["dbuf_cpu", 1]]
    return dict(id="own:dbuf_race/%s/n%d" % (name, n), origin="own", set=setname, tags=["dbuf", "timing", "race"],
                free=True, params=SETS[setname], decode_bits=None,
                init=dict(regions=[[200 * 512, list(range(1, 513)) * 12]], corners=CORNERS, font_seed=7,
                          clut_seed=1),
                actions=acts)


def rows(side, A, w, h, off):
    _, g = side.memory()
    return [[g(off + A + 512 * y + x) for x in range(w)] for y in range(h)]


def main():
    out = []
    print("%-18s %-3s %s" % ("command", "mdl", "step counts n after which some row is split between the buffers"))
    for name, (setname, cmd, w, h) in CASES.items():
        A = cmd["addr"]
        for cls in (AD.SideA, AD.SideB):
            s0 = stim(name, 0, pre_buf=0)
            s0["init"] = AD.expand_init(s0["init"])
            r0, _ = AD.run_side(cls, dict(s0, decode_bits=10 if setname == "GALLERY" else 9))
            ref0 = rows(r0, A, w, h, 0)
            init_rows = rows(cls(dict(s0, decode_bits=10 if setname == "GALLERY" else 9)), A, w, h, BUF1)
            init0 = rows(cls(dict(s0, decode_bits=10 if setname == "GALLERY" else 9)), A, w, h, 0)
            split = []
            for n in range(0, 60):
                s = stim(name, n)
                if cls is AD.SideA:
                    out.append(s)
                s = dict(s, init=AD.expand_init(s["init"]), decode_bits=10 if setname == "GALLERY" else 9)
                side, _ = AD.run_side(cls, s)
                b0, b1 = rows(side, A, w, h, 0), rows(side, A, w, h, BUF1)
                bad = [y for y in range(h) if not ((b0[y] == ref0[y] and b1[y] == init_rows[y]) or
                                                   (b1[y] == ref0[y] and b0[y] == init0[y]))]
                if bad:
                    split.append((n, bad[:4]))
            print("%-18s %-3s %s" % (name, cls.name, split[:8] if split else "none"))
    with open(os.path.join(OUT, "stimulus", "own_dbuf_race.jsonl"), "w") as fh:
        for s in out:
            fh.write(json.dumps(s, separators=(",", ":")) + "\n")


if __name__ == "__main__":
    main()
