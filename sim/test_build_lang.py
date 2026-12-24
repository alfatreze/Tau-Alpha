#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/build_lang.py: every table becomes a file beside the font licence, and a missing font or an incomplete table refuses the build (make_release uses it). The
real fonts are not in the repository: a render that draws blanks stands in."""
import sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import build_lang as bl, gen_strings as gs, tau_glyphpack as gp
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1
with tempfile.TemporaryDirectory() as td:
    gp.render_cells = lambda font, chars, px=16: {ord(c): [[0] * 16 for _ in range(16)] for c in chars}
    font = Path(td) / "f.otf"; font.write_bytes(b"x")
    names = bl.build_all(Path(td) / "out", {"ja": font, "zh": font})
    check("twelve languages and the licence", len(names) == 13 and all((Path(td) / "out" / n).stat().st_size for n in names))
    try: bl.build_all(Path(td) / "no", {}); ok = False
    except ValueError as e: ok = "font" in str(e)
    check("Japanese and Chinese without their fonts are refused", ok)
    real = gs.read_table
    gs.read_table = lambda p: real(p)[1:]
    try: bl.build_all(Path(td) / "short", {"ja": font, "zh": font}); ok = False
    except ValueError as e: ok = "missing" in str(e)
    check("a table with a string missing is refused", ok)
print("test_build_lang: %s" % ("PASSED" if not fails else "%d FAILED" % fails))
sys.exit(1 if fails else 0)
