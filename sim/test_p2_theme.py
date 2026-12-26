#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Theme arithmetic (fw2/cores/theme_gen_core.h, theme_core.h): contrast against an independent floating-point statement, a fitted colour always passes (random colours and backgrounds, for every
floor the themes use), a colour that already passes is left alone, the accent step wraps over a theme's list and a saved index this build lacks falls back."""
import random, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import mutate     # mutant builds (sim/mutants/)
import theme_set as TS
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)))
    if not ok: fails += 1
def build(td, bug):
    exe = Path(td) / f"t{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-I", str(ROOT / "fw2/cores"), "-o", str(exe),
                                    str(ROOT / "sim/p2_theme_harness.c")], bug), capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return exe
def ask(exe, text): return [list(map(int, l.split())) for l in subprocess.run([str(exe)], input=text, capture_output=True, text=True).stdout.splitlines()]
rnd = random.Random(5)
pairs = [(rnd.randrange(65536), rnd.randrange(65536)) for _ in range(600)]
with tempfile.TemporaryDirectory() as td:
    g = build(td, 0)
    out = ask(g, "".join(f"C {a} {b}\n" for a, b in pairs))
    check("contrast equals the floating-point WCAG ratio within 1 %", all(abs(o[0] / 100 - TS.cr(a, b)) <= 0.01 * TS.cr(a, b) + 0.02 for o, (a, b) in zip(out, pairs)))
    for floor in (24, 26, 30, 45):
        out = ask(g, "".join(f"F {a} {b} {floor}\n" for a, b in pairs))
        short = [(a, b) for (c, r), (a, b) in zip(out, pairs) if r < floor * 10 and TS.cr(0, b) >= floor / 10 + .1]
        check(f"a fitted colour passes {floor / 10}:1 wherever black or white can", not short and all(TS.cr(c, b) >= floor / 10 - .06 for (c, r), (a, b) in zip(out, pairs) if r >= floor * 10), short[:3])
        check(f"a colour already at {floor / 10}:1 is untouched", all(c == a for (c, r), (a, b) in zip(out, pairs) if TS.cr(a, b) >= floor / 10 + .1))
    check("the accent step wraps over the list both ways", [x[0] for x in ask(g, "P 10 11 1\nP 0 11 -1\nP 2 4 1\nP 2 4 -1\nP 9 2 -1\n")] == [0, 10, 3, 1, 1])
    check("an invalid saved index falls back to the default", [x[0] for x in ask(g, "V 3 19 1\nV 25 19 1\nV 31 2 0\n")] == [3, 1, 0])
    for bug, what, probe in ((1, "a fit that stops short", "F 33808 32768 45\n"), (2, "the pick clamps instead of wrapping", "P 10 11 1\nP 0 11 -1\n")):
        check(f"mutant {bug} ({what}) is caught", ask(build(td, bug), probe) != ask(g, probe))
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
