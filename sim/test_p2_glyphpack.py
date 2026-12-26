#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The player's reader of glyph packs (fw2/cores/glyphpack_core.h) against the writer (tools/tau_glyphpack.py): every glyph comes back at 1, 2 and 4 bits, a damaged or cut pack is refused,
UTF-8 is decoded as Python does (bad bytes never stall it), and the stash cache never gives two live characters one cell."""
import random, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import mutate     # mutant builds (sim/mutants/)
import tau_glyphpack as tg
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)[:300]))
    if not ok: fails += 1
def build(td, bug):
    exe = Path(td) / f"t{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                                    "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_glyphpack_harness.c")], bug), capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    return exe
def ask(exe, pack, text): return subprocess.run([str(exe), str(pack)], input=text, capture_output=True, text=True, check=True).stdout.splitlines()

def results(exe, td):
    r = {}
    rnd = random.Random(7)
    cps = sorted(rnd.sample(range(0x3040, 0x9FFF), 60))
    for bpp in (1, 2, 4):
        cells = {cp: [[rnd.randrange(256) for _ in range(16)] for _ in range(16)] for cp in cps}
        data = tg.write_pack({cp: tg.pack_cell(v, bpp) for cp, v in cells.items()}, bpp)
        p = Path(td) / f"p{bpp}.tglp"; p.write_bytes(data)
        o = ask(exe, p, "O " + "".join(f"F {cp} " for cp in cps) + "F 65 F 12351 F 40960")
        want = [" ".join(str(tg.quantise(c, bpp) * 15 // ((1 << bpp) - 1)) for row in cells[cp] for c in row) + " " for cp in cps]
        r[f"{bpp} bit: every glyph is found and expands to what was written"] = o[0] == f"1 {len(cps)} {bpp}" and o[1:-3] == want
        r[f"{bpp} bit: a character the pack lacks is not found"] = o[-3:] == ["-", "-", "-"]
    n = len(data)
    damage = [(0, 1), (4, 1), (6, 3), (7, 1), (8, 1), (11, 128), (12, 1), (16, 1), (16 + 4 * 60, 1), (16 + 4 * 60 + 3, 128), (n - 1, 4)] + [(rnd.randrange(n), 1 << rnd.randrange(8)) for _ in range(40)]
    r["any damaged byte refuses the pack"] = ask(exe, p, "".join(f"X {a} {b} " for a, b in damage)) == ["0"] * len(damage)
    r["a cut pack is refused, the whole one is not"] = ask(exe, p, "".join(f"T {k} " for k in (0, 3, 15, 16, 100, n - 1, n))) == ["0"] * 6 + ["1"]
    texts = ["Tau Alpha", "曲を再生中", "设置 1/2", "é€𝄞"]
    bad = [b"\x80", b"\xc3", b"\xe3\x81", b"\xf0\x80\x80\x80", b"\xed\xa0\x80", b"\xff\x41", b"\xc0\xaf", b"A\xe3\x81B"]
    o = ask(exe, p, "".join(f"U {t.encode().hex()} " for t in texts) + "".join(f"U {b.hex()} " for b in bad))
    r["UTF-8 decodes as Python does"] = [list(map(int, x.split())) for x in o[:4]] == [[ord(c) for c in t] for t in texts]
    r["bad bytes give U+FFFD and decoding goes on to the end"] = all(65533 in map(int, x.split()) for x in o[4:]) and o[-1].split()[-1] == "66"
    o = ask(exe, p, "".join(f"C {1000 + i} " for i in range(190)) + "C 1000 C 5000 C 1001 C 1000")
    first = [tuple(map(int, x.split())) for x in o[:190]]
    rects = [(x, y) for *_, x, y in first]
    r["190 characters get 190 different cells, all to be drawn, none evicted"] = len(set(rects)) == 190 and all(f == 1 and e == 0 for _, f, e, *_ in first)
    r["the cells stay inside the two free areas of the stash"] = all((264 <= x <= 376 and 400 <= y <= 512) or (112 <= x <= 384 and 600 <= y <= 696) for x, y in rects)
    again, new, gone, kept = [x.split() for x in o[190:]]
    r["a cached character is not drawn again; a new one takes the least recently used cell and says so"] = (
        again[1] == "0" and new[1:3] == ["1", "1"] and new[0] == "1" and gone[1] == "1" and kept[1] == "0")
    o = ask(exe, p, f"P 65535 0 P 0 65535 P {0xF800} {0x001F}")
    a, b, c = [list(map(int, x.split())) for x in o]
    r["the palette runs from the background to the text colour"] = a[0] == 0 and a[15] == 65535 and b[0] == 65535 and b[15] == 0 and c[0] == 0x001F and c[15] == 0xF800 and a == sorted(a)
    return r

with tempfile.TemporaryDirectory() as td:
    for n, ok in results(build(td, 0), td).items(): check(n, ok)
    for bug in (1, 2):
        try: bad = [n for n, ok in results(build(td, bug), td).items() if not ok]
        except subprocess.CalledProcessError: bad = ["crash"]
        check(f"mutant {bug} caught", bad)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
