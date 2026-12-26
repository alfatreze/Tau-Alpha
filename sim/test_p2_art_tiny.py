#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The library's 42 x 42 cover (fw2/art/art.c, made while the cover loads): equal to an independent 3 x 3 average of the centred 128 x 128 picture for several cover sizes and both mailbox
orders, nothing written outside its place, and no cover is named after a load (the caller names it) or a failed one. Mutant: the averages use a 2 x 2 step."""
import random, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import tau_image as ti
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)[:300])); fails += not ok
def twin(w, h, clut, idx):
    x0, y0, out = (128 - w) // 2, (128 - h) // 2, []
    def px(x, y): x -= x0; y -= y0; return clut[idx[y * w + x]] if 0 <= x < w and 0 <= y < h else 0
    for ty in range(42):
        for tx in range(42):
            c = [px(1 + 3 * tx + i, 1 + 3 * ty + j) for j in range(3) for i in range(3)]
            out.append(sum(v >> 11 for v in c) // 9 << 11 | sum(v >> 5 & 63 for v in c) // 9 << 5 | sum(v & 31 for v in c) // 9)
    return out
with tempfile.TemporaryDirectory() as td:
    d = Path(td); exes = {}
    for bug in (0, 1):
        src = (ROOT / "fw2/art/art.c").read_text()
        a = "#define TAGB "; assert src.count(a) == 1
        src = "\n".join("#define TAGB ((const volatile uint8_t *)tagwin)" if ln.startswith(a) else ln for ln in src.split("\n")).replace('#include "../', '#include "%s/fw2/' % ROOT).replace('#include "art.h"', '#include "%s/fw2/art/art.h"' % ROOT)
        if bug: assert src.count("i = x / 3u;") == 1; src = src.replace("i = x / 3u;", "i = x / 2u % ART_TINY;")
        (d / "art.c").write_text(src)
        (d / "h.c").write_text((ROOT / "sim/p2_art_tiny_harness.c").read_text().replace('"../fw2/art/art.c"', '"art.c"').replace('"../fw2/', '"%s/fw2/' % ROOT))
        exes[bug] = d / f"h{bug}"
        r = subprocess.run(["cc", "-std=gnu11", "-O1", "-w", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined", "-DP2_HOST", "-include", str(ROOT / "sim/p2_host_regs.h"), "-o", str(exes[bug]), str(d / "h.c")], capture_output=True, text=True)
        if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    rnd = random.Random(3); caught = False
    for w, h in ((128, 128), (128, 96), (96, 128), (127, 101), (64, 64)):
        clut = [rnd.randrange(65536) for _ in range(256)]; idx = bytes(rnd.randrange(256) for _ in range(w * h))
        (d / "c").write_bytes(ti.pack(ti.F_PAL, 8, w, h, 256, b"".join(c.to_bytes(2, "little") for c in clut) + idx))
        want = twin(w, h, clut, idx)
        for swap in "01":
            o = subprocess.run([str(exes[0]), str(d / "c"), swap], capture_output=True, text=True); ln = o.stdout.split("\n")
            if o.returncode: check(f"{w}x{h}", False, o.stderr); continue
            got = [int(v) for v in ln[2].split()]
            check(f"{w} x {h}, mailbox order {swap}: the averages, nothing outside", ln[0] == "0 0" and ln[1] == "0" and got == want, (ln[:2], [(i % 42, i // 42) for i in range(1764) if got[i] != want[i]][:8]))
            check("... a failed load names no cover", ln[3].split()[0] != "0" and ln[3].split()[1] == "0", ln[3])
        bad = subprocess.run([str(exes[1]), str(d / "c"), "0"], capture_output=True, text=True).stdout.split("\n"); caught |= len(bad) < 3 or [int(v) for v in bad[2].split()] != want
    check("mutant (a 2 x 2 step) is caught", caught)
print("PASSED" if not fails else f"FAILED ({fails})"); sys.exit(1 if fails else 0)
