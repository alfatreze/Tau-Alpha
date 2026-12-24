#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Album covers in theme shades (fw2/cores/artrecolor_core.h): which themes do it by default, and that dark stays darker than light."""
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


def luma(c):
    r, g, b = c >> 11, (c >> 5) & 63, c & 31
    return ((r << 3 | r >> 2) * 299 + (g << 2 | g >> 4) * 587 + (b << 3 | b >> 2) * 114) // 1000


with tempfile.TemporaryDirectory() as td:
    exe = str(Path(td) / "h")
    subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                    str(ROOT / "sim/p2_artrecolor_harness.c"), "-o", exe], check=True)
    out = subprocess.run([exe], capture_output=True, text=True, check=True).stdout.splitlines()

defaults, flat, order, shades = set(), set(), [], []
for head, row in zip(out[:-2:2], out[1:-2:2]):
    name, rest = head.split("|")
    mode, on, is_flat, n = (int(x) for x in rest.split())
    cols = [int(x, 16) for x in row.split()]
    if on:
        defaults.add(name)
    if is_flat:
        flat.add(name)
    ls = [luma(c) for c in cols]
    if any(b < a - 4 for a, b in zip(ls, ls[1:])):
        order.append((name, mode))
    if is_flat and not 3 <= len(set(cols)) <= 4:
        shades.append((name, mode, len(set(cols))))
check("only DMG and CLASSIC GB recolour covers by default: %s" % sorted(defaults), defaults == {"DMG", "CLASSIC GB"})
check("they use flat shades, the others blend", flat == defaults)
check("a darker grey never comes out lighter %s" % order[:4], not order)
check("the handheld look has at most four shades %s" % shades, not shades)
check("a one-colour cover is handled", len(out[-2]) == 4 and len(out[-1]) == 4)
print("test_p2_artrecolor: %s" % ("PASSED" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
