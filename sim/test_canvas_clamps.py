#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""SDK canvas model against contract C-BAR-1 (lit = min(L, h)) and C-SBLIT-2 (output extents clamp to 127)."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "sdk" / "sdk"))
from conformance import canvas
fails = 0
def check(n, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + n); fails += 0 if ok else 1
c = canvas.Canvas() if hasattr(canvas, "Canvas") else None
check("canvas class found", c is not None)
if c is not None:
    W = canvas.W
    c.apply(("rect", "0", "0", "400", "360", "1"))
    c.apply(("bar", "10", "20", "4", "10", "300", "7", "9"))      # lit 300 > h 10: the whole column is lit, nothing above it is touched
    check("lit above h lights the column, writes nothing above it", all(c.px[y * W + 11] == 7 for y in range(20, 30)) and c.px[19 * W + 11] == 1 and c.px[30 * W + 11] == 1)
    c.apply(("bar", "50", "20", "4", "10", "0", "7", "9"))
    check("lit 0 draws all background", all(c.px[y * W + 51] == 9 for y in range(20, 30)))
    c.apply(("rect", "0", "0", "400", "360", "1")); c.apply(("rect_stash", "0", "400", "100", "200", "5"))
    c.apply(("sblit", "0", "400", "0", "0", "50", "100", "3"))     # 150 x 300 asked: 127 x 127 written
    check("sblit clamps width and height to 127", c.px[126 * W + 126] == 5 and c.px[127 * W + 100] == 1 and c.px[100 * W + 127] == 1)
print("PASSED" if not fails else "FAILED")
sys.exit(1 if fails else 0)
