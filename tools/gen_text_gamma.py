#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Text anti-aliasing weight table: fit, report and check (Apache-2.0, Tau Alpha). Rewritten clean-room from the callers (tools/gen_themes.py, docs/specs/reference/HELIOS.md,
docs/specs/features/graphics/FONT_SPEC.md, THEME_SPEC.md) and the shipped tables in src/fpga/core/tau_talos.sv (cov_weight, cov_weight_light).

    python3 tools/gen_text_gamma.py            # fit the dark-polarity table, print the report and the SystemVerilog function
    python3 tools/gen_text_gamma.py --check    # same report; fail unless tau_talos.sv carries the fitted dark table and the pinned light table

THE PROBLEM. A glyph pixel has a 4-bit coverage c (0..15), a = c/15. The engine blends per RGB565 field with an integer weight w in 0..16:
    out = (fg * w + bg * (16 - w)) // 16        (R: 5 bits, G: 6 bits, B: 5 bits, fields not expanded)
A pixel covered by a emits that fraction of the foreground's LIGHT, so the ideal result mixes in linear light (field value / field max, the sRGB transfer curve):
    ideal = encode(a * decode(fg) + (1 - a) * decode(bg)) * field_max
THE FIT. For every c in 1..14 pick the w that minimises  sum over (fg, bg, channel) of  luma_weight * ((hw - ideal) / field_max)^2  where fg runs over
FG (text and accent colours) and bg over backgrounds() (gradient ramps and surfaces). c = 0 -> 0 and c = 15 -> 16 are fixed (exact). The reported RMS is
sqrt(sum / number of (fg, bg, channel) terms) at that c. "old w" is the plain linear table (c, with 15 -> 16).

API used by gen_themes.py: FB (Path of the RTL file), FG (list of RGB565; None means "the themes' dark roles and accents"), backgrounds() (list of RGB565),
LUMA (per-channel weights R, G, B), channels(c565) -> [(value, field_max)] x3, ideal(fv, fm, bv, bm, a), hw(fv, bv, w, fm), mix565(c1, c2, num, den)
(per field: (c1 * (den - num) + c2 * num) // den), fit() -> (table of 16, rows) with rows (c, old_w, new_w, rms_after, rms_before) per coverage.
"""
import re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FB = ROOT / "src" / "fpga" / "core" / "tau_talos.sv"
LUMA = (0.2126, 0.7152, 0.0722)
LEVELS, COV = 16, 15
FG = None            # None: resolved from the themes (dark roles + every palette accent)
LIGHT_PINNED = [0, 0, 1, 2, 2, 3, 4, 4, 5, 6, 7, 8, 9, 11, 13, 16]   # the light table in tau_talos.sv


def channels(c):
    return [((c >> 11) & 31, 31), ((c >> 5) & 63, 63), (c & 31, 31)]


def mix565(c1, c2, num, den):
    out = 0
    for sh, m in ((11, 31), (5, 63), (0, 31)):
        a, b = (c1 >> sh) & m, (c2 >> sh) & m
        out |= ((a * (den - num) + b * num) // den) << sh
    return out


def _dec(x):
    return x / 12.92 if x <= 0.04045 else ((x + 0.055) / 1.055) ** 2.4


def _enc(y):
    return y * 12.92 if y <= 0.0031308 else 1.055 * y ** (1 / 2.4) - 0.055


def ideal(fv, fm, bv, bm, a):
    return _enc(a * _dec(fv / fm) + (1 - a) * _dec(bv / bm)) * fm


def hw(fv, bv, w, fm):
    return (fv * w + bv * (LEVELS - w)) // LEVELS


def _gt():
    sys.path.insert(0, str(ROOT / "tools"))
    import gen_themes
    return gen_themes


def _dark_sets(themes=None):
    gt = _gt()
    themes = themes or gt.load()
    acc = [c for _, c in gt.palette()]
    fg, bgs = [], []
    for t in themes:
        d = t["dark"]
        fg += [gt.snap(d["text_primary"]), gt.snap(d["text_secondary"]), gt.snap(d["faint"])] + [gt.acc_eff(a, "dark") for a in acc]
        for a in acc:
            bgs += gt.ramp(gt.grad_top(gt.acc_eff(a, "dark"), d["bg_luma"]), gt.snap(d["bg_bottom"]))[::5]
        bgs += [gt.snap(d["surface"]), gt.snap(d["base"]), gt.snap(d["chrome"])]
    return fg, bgs


def backgrounds():
    return _dark_sets()[1]


def _rms(w, c, fgs, bgs):
    a = c / float(COV)
    e = n = 0.0
    for f in fgs:
        for b in bgs:
            for (fv, fm), (bv, bm), lw in zip(channels(f), channels(b), LUMA):
                want = ideal(fv, fm, bv, bm, a)
                got = hw(fv, bv, w, fm)
                e += lw * ((got - want) / fm) ** 2
                n += 1
    return (e / n) ** 0.5


def fit():
    fgs = FG if FG is not None else _dark_sets()[0]
    bgs = backgrounds()
    table, rows = [], []
    for c in range(COV + 1):
        old = LEVELS if c == COV else c
        if c in (0, COV):
            w = 0 if c == 0 else LEVELS
            table.append(w)
            rows.append((c, old, w, 0.0, 0.0))
            continue
        best = min(range(LEVELS + 1), key=lambda w: _rms(w, c, fgs, bgs))
        table.append(best)
        rows.append((c, old, best, _rms(best, c, fgs, bgs), _rms(old, c, fgs, bgs)))
    return table, rows


def verilog(name, table):
    o = ["    function [4:0] %s(input [3:0] c);" % name, "        case (c)"]
    for c, w in enumerate(table):
        o.append("            4'd%d : %s = 5'd%d;" % (c, name, w) if c < 10 else "            4'd%d: %s = 5'd%d;" % (c, name, w))
    o += ["        endcase", "    endfunction"]
    return "\n".join(o)


def rtl_tables():
    txt = FB.read_text()
    dark = [int(m) for m in re.findall(r"4'd\d+\s*:\s*cov_weight\s*=\s*5'd(\d+);", txt)]
    light = [int(m) for m in re.findall(r"4'd\d+\s*:\s*cov_weight_light\s*=\s*5'd(\d+);", txt)]
    return dark, light


def main():
    table, rows = fit()
    print("coverage   old w   new w   RMS err before   after    improvement")
    print("-" * 66)
    for c, old, new, after, before in rows:
        if c in (0, COV):
            print("%5d %8d %7d      exact            exact" % (c, old, new))
        else:
            print("%5d %8d %7d %14.4f %14.4f %8.2fx" % (c, old, new, before, after, before / after))
    print()
    print("table: " + ", ".join(map(str, table)))
    if "--check" not in sys.argv:
        print()
        print(verilog("cov_weight", table))
        print()
        return
    print()
    dark, light = rtl_tables()
    bad = []
    if dark != table:
        bad.append("%s cov_weight is %s, the fit is %s" % (FB.name, dark, table))
    if light != LIGHT_PINNED:
        bad.append("%s cov_weight_light is %s, pinned %s" % (FB.name, light, LIGHT_PINNED))
    if bad:
        sys.exit("FAIL: " + "; ".join(bad))
    print("%s matches (dark and light tables)." % FB.name)
    gt = _gt()
    lt, _ = gt.light_fit(gt.load())
    if lt != LIGHT_PINNED:
        print("note: best light fit for the current themes is %s (pinned %s); refit only if text looks off" % (lt, LIGHT_PINNED))


if __name__ == "__main__":
    main()
