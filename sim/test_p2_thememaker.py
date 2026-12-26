#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The theme editor's data (fw2/cores/thememaker_core.h): new / delete / accents on a list kept against a Python model, the stored section survives a round trip and a damaged one reads as empty,
the OKLab maths agrees with a floating-point reference, and the picker's grid and REFINE grid offer the colours they say."""
import math, random, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim"))
import mutate     # mutant builds (sim/mutants/)
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)[:300]))
    if not ok: fails += 1
def build(td, bug):
    exe = Path(td) / f"t{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                                    "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_thememaker_harness.c")], bug), capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    return exe
def ask(exe, text): return subprocess.run([str(exe)], input=text, capture_output=True, text=True, check=True).stdout.splitlines()

def oklab(c):
    """the floating-point reference: RGB565 -> (L, a, b)"""
    def lin(v): return v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4
    r, g, b = lin((c >> 11) / 31), lin(((c >> 5) & 63) / 63), lin((c & 31) / 31)
    l, m, s = [x ** (1 / 3) for x in (.4122214708 * r + .5363325363 * g + .0514459929 * b, .2119034982 * r + .6806995451 * g + .1073969566 * b, .0883024619 * r + .2817187008 * g + .6299787005 * b)]
    return (.2104542553 * l + .7936177850 * m - .0040720468 * s, 1.9779984951 * l - 2.4285922050 * m + .4505937099 * s, .0259040371 * l + .7827717662 * m - .8086757660 * s)
def chroma(c): return math.hypot(*oklab(c)[1:])

def results(exe):
    r = {}
    o = ask(exe, "N 0 " * 9 + "S")
    names = [x.split(" ", 3)[:3] for x in o[-1].strip("[]").split("][")]
    r["eight themes at most, numbered 1..8"] = o[:9] == [str(i) for i in range(8)] + ["-1"] and [f"{a[0]} {a[1]} {a[2]}" for a in names] == [f"MY THEME {i}" for i in range(1, 9)]
    o = ask(exe, "N 0 N 0 N 0 D 1 N 0 S")
    r["delete closes the gap and a new theme takes the free number"] = [x.split(" ")[2] for x in o[-1].strip("[]").split("][")] == ["1", "3", "2"]
    o = ask(exe, "N 0 W 0 0 100 W 0 1 200 R 0 1 A 0 0 S")
    v = o[-1].strip("[]").split(" ")[3:]
    n = int(v[0]); dark, light = [int(x) for x in v[1:1 + n]], [int(x) for x in v[1 + n:]]
    r["accents are removed and added in both modes together"] = dark[:4] == [100, 100, 102, 103] and light[:4] == [200, 200, 202, 203]
    o = ask(exe, "N 0 " + "A 0 0 " * 2)
    r["the accent list stops at eleven"] = o[-1] == "-1 11"
    o = ask(exe, "N 15 R 0 0 R 0 0")     # CLASSIC GB: two accents
    r["the last accent cannot be removed"] = o[-1] == "0 1"
    o = ask(exe, "N 0 N 3 L 99999 0 L 0 1 L 1 9 L 17 255 " + "T 3 T 100 T 9999")
    r["a saved set loads back equal; a wrong version, count or record reads as empty; a short one too"] = o[2:] == ["2 1", "0 0", "0 0", "0 0", "0", "0", "2"]
    rnd = random.Random(3)
    cols = [rnd.randrange(65536) for _ in range(500)] + [0, 0xFFFF, 0xF800, 0x07E0, 0x001F]
    o = ask(exe, "".join(f"H {c} " for c in cols))
    worst = 0; err = 0.0
    for c, line in zip(cols, o):
        l, ch, a, b, back = map(int, line.split())
        L, A, B = oklab(c)
        err = max(err, abs(l / 16384 - L), abs(ch / 16384 - math.hypot(A, B)))
        for x, y in zip(((back >> 11), (back >> 5) & 63, back & 31), ((c >> 11), (c >> 5) & 63, c & 31)): worst = max(worst, abs(x - y))
    r["lightness and chroma agree with the floating-point reference"] = err < .01
    r["a colour comes back from lightness, chroma and hue within one step"] = worst <= 1
    g = list(map(int, ask(exe, "G")[0].split()))
    r["the grid is 12 x 9 colours, all different but black twins, the first row greys from black to white"] = len(g) == 108 and len(set(g)) >= 106 and g[0] == 0 and g[11] == 0xFFFF and all(
        (c >> 11) == (((c >> 5) & 63) >> 1) == (c & 31) for c in g[:12])
    rows = [[oklab(c)[0] for c in g[k * 12:k * 12 + 12]] for k in range(1, 9)]
    r["every colour of a grid row looks as light as its neighbours"] = all(max(x) - min(x) < .05 for x in rows)
    r["the grid rows run from very dark to very light"] = all(rows[i][c] < rows[i + 1][c] for i in range(7) for c in range(12)) and max(rows[0]) < .26 and min(rows[7]) > .91
    r["every grid colour is found again as its own cell"] = all(g[int(ask(exe, f"M {c}")[0])] == c for c in g[::7])
    for c in (0x4BD4, 0xFD20, 0x8410, 0x1002):
        f = list(map(int, ask(exe, f"F {c} 0")[0].split())); row, col, here = map(int, ask(exe, f"P {c}")[0].split())
        near = abs(oklab(here)[0] - oklab(c)[0]) < .03 and abs(chroma(here) - chroma(c)) < .035
        r[f"REFINE around 0x{c:04X}: the cursor cell looks like the colour and there is room to choose"] = near and f[row * 12 + col] == here and len(set(f)) >= (20 if c == 0x1002 else 50)
        r[f"REFINE around 0x{c:04X} runs from pure to grey in every row"] = all(chroma(f[k * 12 + 11]) < .02 and all(chroma(f[k * 12 + i]) >= chroma(f[k * 12 + i + 1]) - .012 for i in range(11)) for k in range(9) if oklab(f[k * 12])[0] > .4)     # below that RGB565 has too few steps to order them
    r["REFINE of black and white starts at the top and the bottom row"] = [ask(exe, "P 0")[0].split()[0], ask(exe, "P 65535")[0].split()[0]] == ["0", "8"]
    o = ask(exe, "N 0 W 0 0 100 W 0 1 200 V 0 0 1 V 0 1 -1 V 0 0 -1 V 0 1 1 S")
    v = o[-1].strip("[]").split(" ")[3:]
    n = int(v[0])
    r["an accent moves along the list in both modes, not past its ends"] = o[-5:-1] == ["1", "0", "0", "2"] and v[1:4] == ["100", "102", "101"] and v[1 + n:4 + n] == ["200", "202", "201"]
    r["a copy of every built-in theme looks like its source"] = ask(exe, " ".join(f"E {i}" for i in range(20))) == ["0"] * 20
    r["an unreadable pick is drawn as picked, a readable one is only suggested"] = ask(exe, "X") == ["3 2081 1 1 1"]
    r["REFINE hue turns"] = ask(exe, "F 19412 0") != ask(exe, "F 19412 3")
    return r

with tempfile.TemporaryDirectory() as td:
    for n, ok in results(build(td, 0)).items(): check(n, ok)
    for bug in (1, 2):
        try: bad = [n for n, ok in results(build(td, bug)).items() if not ok]
        except subprocess.CalledProcessError: bad = ["crash"]
        check(f"mutant {bug} caught", bad)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
