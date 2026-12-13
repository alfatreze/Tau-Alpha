#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Tests for tools/derive_text_weights.py (the glyph coverage -> blend weight table, derived from first principles).

Correction of 2026-11-26 (Talos v2 contract v0.2, D-T25 item 1): the fit must score the engine's REAL text arithmetic,
which is contract rule C-CHAR-3 (each RGB565 field mixed directly: floor((fg*w + bg*(16-w))/16) on the 5/6/5 values).
The first version of the tool mixed 8-bit bit-replicated channels and truncated back to 565, a different arithmetic in
about 30 % of the cases; the check `engine mix == C-CHAR-3` below fails on that version and passes on the corrected one.
"""
import os, sys
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
import derive_text_weights as d

fails = 0
def check(name, ok, extra=""):
    global fails
    print(("PASS " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)))
    fails += 0 if ok else 1


# ---- contract rule C-CHAR-3, written here independently of the tool -------------------------------------------------
def c_char3(fg565, bg565, w):
    """One output word: each field out = floor((fg*w + bg*(16-w)) / 16) for R (5 bits), G (6 bits), B (5 bits)."""
    out = 0
    for shift, mask in ((11, 31), (5, 63), (0, 31)):
        f, b = (fg565 >> shift) & mask, (bg565 >> shift) & mask
        out |= ((f * w + b * (16 - w)) // 16) << shift
    return out


def expand(p):                       # the panel's view of a 565 word (bit replication), as the tool's colours are held
    return d.unpack565(p)


# 1. the arithmetic: every field value pair and every weight, on each channel (the other two channels held at a pattern;
#    only the channel under test is compared). 104,448 cases; the first tool got 31,620 of them wrong.
bad = []
for w in range(17):
    for chan, (shift, mask) in enumerate(((11, 31), (5, 63), (0, 31))):
        for f in range(mask + 1):
            for b in range(mask + 1):
                fg = (f << shift) | (0x5555 & ~(mask << shift))
                bg = (b << shift) | (0x2AAA & ~(mask << shift))
                got = d.blend565(expand(bg), expand(fg), w)[chan]
                want = expand(c_char3(fg, bg, w))[chan]
                if got != want:
                    bad.append((chan, f, b, w))
check("the tool's engine mix is exactly contract rule C-CHAR-3 (all 5/6/5 field pairs, weights 0..16)", not bad,
      f"{len(bad)} cases differ, first {bad[:3]}")
check("engine_mix565 on words equals C-CHAR-3 on words (spot: white on black, every weight)",
      all(d.engine_mix565(0x0000, 0xFFFF, w) == c_char3(0xFFFF, 0x0000, w) for w in range(17)))

# 2. the fit
dark = d.theme_pairs("dark"); light = d.theme_pairs("light")
check("the themes give (text, ground) pairs for both polarities", len(dark) > 10 and len(light) > 10, (len(dark), len(light)))
check("36 weighted pairs per polarity (tau.json and ocean.json)", len(dark) == 36 and len(light) == 36, (len(dark), len(light)))
td, _ = d.derive(dark); tl, _ = d.derive(light)
for name, t in (("dark", td), ("light", tl)):
    check(f"{name}: 16 entries in 0..16, untouched pixel is the background (0) and a solid one the foreground (16)",
          len(t) == 16 and t[0] == 0 and t[15] == 16 and all(0 <= w <= 16 for w in t), t)
    check(f"{name}: the table never decreases", all(t[i] <= t[i + 1] for i in range(15)), t)
check("deterministic: the same inputs give the same table", d.derive(dark)[0] == td)
check("dark refit is the contract v0.2 table", td == list(d.TABLES["dark_refit"]), td)
check("light refit is the contract v0.2 table", tl == list(d.TABLES["light_refit"]), tl)
# physics: light text on a dark ground needs MORE weight than plain linear alpha at mid coverage, dark on light needs LESS
lin = d.linear_table()
check("light-on-dark mid coverage is heavier than linear alpha", td[7] > lin[7] and td[8] > lin[8], (td, lin))
check("dark-on-light mid coverage is lighter than linear alpha", tl[7] < lin[7] and tl[8] < lin[8], (tl, lin))
# brute force on one pair: the chosen weight is the minimiser of the squared L* error
fg, bg = (255, 255, 255), (0, 0, 0)
t1, _ = d.derive([(fg, bg, 1.0)])
ok = True
for c in range(1, 15):
    a = c / 15
    best = min(range(17), key=lambda w: d.pair_error(bg, fg, a, w))
    ok &= (t1[c] == best) or (t1[c] == t1[c - 1] > best)          # allowed to differ only where monotonicity lifted it
check("one pair: every entry is the brute-force minimiser (up to the non-decreasing rule)", ok, t1)

# 3. the metric (defined in the tool's report()): the refit is no worse than every other table on its own polarity
md = {k: d.report(d.TABLES[k], dark)[0] for k in ("dark_shipped", "dark_v01", "dark_refit")}
ml = {k: d.report(d.TABLES[k], light)[0] for k in ("light_in_use", "light_v01", "light_refit")}
check("dark: refit mean |dL*| below the shipped table and below the v0.1 'derived' table",
      md["dark_refit"] < md["dark_shipped"] and md["dark_refit"] < md["dark_v01"], md)
check("dark: on the engine's arithmetic the v0.1 'derived' table is WORSE than the shipped one (the D-T25 finding)",
      md["dark_v01"] > md["dark_shipped"], md)
check("light: refit mean |dL*| below the table in use and below the v0.1 'derived' table",
      ml["light_refit"] < ml["light_in_use"] and ml["light_refit"] < ml["light_v01"], ml)
check("derived table has a lower mean L* error than linear alpha on the dark palette", md["dark_refit"] < d.report(lin, dark)[0])
check("dark refit differs from the shipped table at c = 5 only", [c for c in range(16) if d.TABLES["dark_refit"][c] != d.TABLES["dark_shipped"][c]] == [5])

# 4. colour helpers
check("565 round trip of white and black", d.unpack565(d.pack565((255, 255, 255))) == (255, 255, 255) and d.unpack565(0) == (0, 0, 0))
check("blend with weight 0 is the background and weight 16 the foreground",
      d.blend565((10, 20, 30), (200, 100, 50), 0) == d.unpack565(d.pack565((10, 20, 30)))
      and d.blend565((10, 20, 30), (200, 100, 50), 16) == d.unpack565(d.pack565((200, 100, 50))))
print("derive_text_weights test:", "all passed" if not fails else f"{fails} FAILED")
sys.exit(1 if fails else 0)
