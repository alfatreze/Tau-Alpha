#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""UTF-8 text with a glyph pack (fw2/gfx/cjk.c) over a simulated screen: every pixel of a drawn character is the pack's coverage in the asked colours, whichever way the mailbox halves run, a
character is uploaded once, a cell is not overwritten under a queued copy, and a missing pack or character falls back to the built-in font."""
import random, struct, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import tau_glyphpack as tg
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)[:300]))
    if not ok: fails += 1
def ramp(fg, bg, i):
    ch = lambda c: (c >> 11, (c >> 5) & 63, c & 31)
    r, g, b = [(f * i + k * (15 - i) + 7) // 15 for f, k in zip(ch(fg), ch(bg))]
    return r << 11 | g << 5 | b

with tempfile.TemporaryDirectory() as td:
    exe = Path(td) / "t"
    r = subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-Wno-unknown-pragmas", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                        "-I", str(ROOT / "fw2/gfx"), "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_cjk_harness.c")], capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    rnd = random.Random(11)
    cps = list(range(0x4E00, 0x4E00 + 260))
    cells = {cp: [[rnd.randrange(256) for _ in range(16)] for _ in range(16)] for cp in cps}
    pack = Path(td) / "p.tglp"; pack.write_bytes(tg.write_pack({cp: tg.pack_cell(v, 2) for cp, v in cells.items()}, 2))
    want = lambda cp, fg, bg: [[ramp(fg, bg, tg.quantise(c, 2) * 5) for c in row] for row in cells[cp]]
    def run(lines, pk=pack, swap=0):
        out = Path(td) / "fb.bin"
        o = subprocess.run([str(exe), str(pk), str(out), str(swap)], input="".join(f"{x} {y} {fg} {bg} {s.encode().hex()}\n" for x, y, fg, bg, s in lines), capture_output=True, text=True, check=True).stdout.splitlines()
        fb = struct.unpack("<%dH" % (1024 * 512), out.read_bytes())
        return o[0], [tuple(map(int, x.split())) for x in o[1:]], lambda x, y: [[fb[(y + r) * 512 + x + c] for c in range(16)] for r in range(16)]
    for swap in (0, 1):
        ok, res, at = run([(10, 20, 65535, 0, chr(cps[0]) + "Ab" + chr(cps[1])), (10, 40, 0xF800, 0x001F, chr(cps[0]))], swap=swap)
        half = "swapped" if swap else "straight"
        check(f"{half} mailbox: the glyphs' pixels are the pack's coverage in the asked colours", ok == "1" and at(10, 20) == want(cps[0], 65535, 0) and at(42, 20) == want(cps[1], 65535, 0) and at(10, 40) == want(cps[0], 0xF800, 0x001F))
        check(f"{half} mailbox: Latin letters come from the built-in font and the advance is returned", res[0][:2] == (58, 48) and at(26, 20)[0][:8] == [65535] * 8, res)
    check("a character drawn twice is uploaded once (the probe aside)", res[1][2] == res[0][2], res)
    many = [(16 * (i % 24), 16 * (i // 24), 65535, 0, chr(cp)) for i, cp in enumerate(cps)]
    ok, res, at = run(many + [(0, 300, 65535, 0, chr(cps[0]))])
    check("more characters than cells: every one is still drawn right and no cell is overwritten under a queued copy", all(at(x, y) == want(ord(s), 65535, 0) for x, y, _, _, s in many[:: 13]) and at(0, 300) == want(cps[0], 65535, 0) and res[-1][3] == 0, res[-1])
    ok, res, at = run([(0, 0, 65535, 0, "A" + chr(0x30A2))])
    check("a character neither font has is '?'", res[0][:2] == (16, 16), res)
    none = Path(td) / "none"; none.write_bytes(b"")
    ok, res, at = run([(0, 0, 65535, 0, "日本語 中文")], pk=none)
    check("with no language loaded the languages' own names still draw, from the built-in glyphs (no '?')", ok == "0" and res[0][:2] == (88, 88) and res[0][2] == 5, (ok, res))
    bad = Path(td) / "bad"; bad.write_bytes(b"TGLPnope")
    ok, res, at = run([(0, 0, 65535, 0, "A" + chr(cps[0]))], pk=bad)
    check("a damaged pack leaves Latin-1 only", ok == "0" and res[0][:2] == (16, 16), (ok, res))
    ok, res, at = run([(380, 0, 65535, 0, chr(cps[0]) * 3), (0, 350, 65535, 0, chr(cps[0]))])
    check("nothing is drawn past the right or bottom edge", res[0][0] == 396 and res[1][0] == 0, res)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
