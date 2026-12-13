#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""B-1214: stream_take_fast() (fw2/cores/stream_core.h, Mera's window refill) copies exactly what stream_take() copies, for every ring alignment, read index, wrap and length, with an
unaligned ring base too (the byte fallback), leaves the same rd/avail/min_avail, and writes nothing outside [dst, dst+n) and reads nothing outside the ring (guard pages checked by
AddressSanitizer on the host). Mutant: the merge shift off by one is caught."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
C = r'''
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "stream_core.h"
int main(void)
{
    uint32_t seed = 12345u, bad = 0, cases = 0;
    for (uint32_t cap = 64; cap <= 100; cap += 36) {                   /* 64 (word multiple) and 100 */
        for (uint32_t base = 0; base < 4; base++) {                    /* ring base alignment 0..3 */
            uint8_t *raw = malloc(cap + base); uint8_t *ring = raw + base;     /* exact size: an over-read past the ring is an ASan error */
            for (uint32_t i = 0; i < cap; i++) { seed = seed * 1664525u + 1013904223u; ring[i] = (uint8_t)(seed >> 24); }
            for (uint32_t rd = 0; rd < cap; rd++) {
                for (uint32_t n = 0; n <= cap; n++) {
                    for (uint32_t da = 0; da < 4; da++) {
                        stream_t a, b; stream_init(&a, cap, 1); stream_init(&b, cap, 1);
                        a.open = b.open = 1; a.min_avail = b.min_avail = 0xFFFFFFFFu;
                        a.rd = b.rd = rd; a.avail = b.avail = cap;
                        uint8_t *d1 = malloc(n + 16), *d2 = malloc(n + 16);
                        memset(d1, 0xA5, n + 16); memset(d2, 0xA5, n + 16);
                        stream_take(&a, ring, d1 + da, n);
                        stream_take_fast(&b, ring, d2 + da, n);
                        cases++;
                        if (memcmp(d1, d2, n + 16) || a.rd != b.rd || a.avail != b.avail || a.min_avail != b.min_avail) { if (bad < 5) printf("MISMATCH cap %u base %u rd %u n %u da %u\n", cap, base, rd, n, da); bad++; }
                        free(d1); free(d2);
                    }
                }
            }
            free(raw);
        }
    }
    printf("cases %u bad %u\n", cases, bad);
    return bad != 0;
}
'''
fails = 0
def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    if not ok: fails += 1
def run(src_extra=""):
    with tempfile.TemporaryDirectory() as td:
        td = Path(td); (td / "t.c").write_text(C)
        inc = ROOT / "fw2/cores"
        hdr = (inc / "stream_core.h").read_text()
        if src_extra:
            hdr = hdr.replace("const uint32_t sh = 8u * sa;", "const uint32_t sh = 8u * sa + 8u;"); (td / "stream_core.h").write_text(hdr); inc = td
        r = subprocess.run(["cc", "-std=gnu11", "-O1", "-g", "-fsanitize=address,undefined", "-Wall", "-Wextra", "-Werror", "-I", str(inc), "-o", str(td / "t"), str(td / "t.c")], capture_output=True, text=True)
        if r.returncode: print(r.stderr); sys.exit(1)
        p = subprocess.run([str(td / "t")], capture_output=True, text=True)
        return p.returncode, p.stdout + p.stderr
rc, out = run()
check("stream_take_fast == stream_take over all alignments, wraps and lengths (ASan: no out-of-range access)", rc == 0 and "bad 0" in out)
if rc: print(out[-600:])
rc, out = run("mut")
check("mutant (merge shift wrong) is caught", rc != 0)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
