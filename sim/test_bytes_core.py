#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""B-1312: fw2/cores/bytes_core.h (the real C, compiled here) against Python: every CRC-32 shape equals zlib.crc32 (whole buffer, in pieces, byte by byte,
nibble table), and the loads equal struct.unpack ('<H', '<I', '>I') through plain and volatile pointers. The header compiles alone with -Wall -Wextra -Werror.
Red then green: each mutant of the header (a wrong polynomial, a missing final xor, a wrong table entry, a swapped byte in a load) must fail the same checks."""
import random, struct, subprocess, sys, tempfile, zlib
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
HDR = ROOT / "fw2/cores/bytes_core.h"

HARNESS = r"""
#include <stdio.h>
#include "bytes_core.h"
static uint8_t buf[1 << 16];
int main(void)
{
    unsigned n, cut;
    while (scanf("%u %u", &n, &cut) == 2) {
        for (unsigned i = 0; i < n; i++) { unsigned v; if (scanf("%x", &v) != 1) return 2; buf[i] = (uint8_t)v; }
        uint32_t a = bytes_crc32(buf, n);
        uint32_t b = BYTES_CRC_DONE(bytes_crc32_update(bytes_crc32_update(BYTES_CRC_INIT, buf, cut), buf + cut, n - cut));
        uint32_t c = BYTES_CRC_INIT; for (unsigned i = 0; i < n; i++) c = bytes_crc32_byte(c, buf[i] | 0x100u);   /* the byte form ignores bits above 7 */
        uint32_t d = BYTES_CRC_DONE(bytes_crc32_update_nib(bytes_crc32_update_nib(BYTES_CRC_INIT, buf, cut), buf + cut, n - cut));
        printf("%08x %08x %08x %08x", a, b, BYTES_CRC_DONE(c), d);
        if (n >= 4) {
            const volatile uint8_t *v = buf;
            printf(" %08x %08x %08x %08x %08x", bytes_ld16le(buf), bytes_ld32le(buf), bytes_ld32be(buf), bytes_ld16le_v(v), bytes_ld32le_v(v));
        }
        printf("\n");
    }
    return 0;
}
"""

def cases():
    rnd = random.Random(1312)
    out = [b"", b"a", b"123456789", b"\x00" * 4, b"\xff" * 4, bytes(range(256))]
    out += [bytes(rnd.randrange(256) for _ in range(rnd.choice((4, 5, 31, 64, 257, 4096)))) for _ in range(60)]
    return out

def run(header_text):
    """Compile the harness against `header_text`; return (compile ok, number of wrong results)."""
    with tempfile.TemporaryDirectory() as td:
        d = Path(td); (d / "bytes_core.h").write_text(header_text); (d / "h.c").write_text(HARNESS)
        r = subprocess.run(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-I", str(d), "-o", str(d / "h"), str(d / "h.c")], capture_output=True, text=True)
        if r.returncode: return False, r.stderr
        cs = cases(); rnd = random.Random(7)
        inp = "".join("%d %d %s\n" % (len(b), rnd.randint(0, len(b)), " ".join("%x" % x for x in b)) for b in cs)
        lines = subprocess.run([str(d / "h")], input=inp, capture_output=True, text=True, check=True).stdout.splitlines()
        bad = 0
        for b, line in zip(cs, lines):
            v = [int(x, 16) for x in line.split()]
            want = [zlib.crc32(b)] * 4
            if len(b) >= 4: want += [struct.unpack_from("<H", b)[0], struct.unpack_from("<I", b)[0], struct.unpack_from(">I", b)[0], struct.unpack_from("<H", b)[0], struct.unpack_from("<I", b)[0]]
            bad += v != want
        return True, bad + abs(len(lines) - len(cs))

fails = 0
def check(name, ok, info=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + (" " + info if info else ""))
    fails += 0 if ok else 1

src = HDR.read_text()
ok, bad = run(src)
check("bytes_core.h compiles alone with -Wall -Wextra -Werror", ok, "" if ok else bad)
if ok: check("CRC-32 (whole, in two pieces, byte by byte, nibble table) and the LE/BE loads equal zlib / struct for %d buffers" % len(cases()), bad == 0, "(%d wrong)" % bad)
check("the check value: CRC-32 of '123456789' is 0xCBF43926", zlib.crc32(b"123456789") == 0xCBF43926)

MUTANTS = {
    "a wrong polynomial in the bitwise loop": ("(c >> 1) ^ (0xEDB88320u & (0u - (c & 1u))); }", "(c >> 1) ^ (0xEDB88321u & (0u - (c & 1u))); }"),
    "a wrong polynomial in the byte form": ("for (int k = 0; k < 8; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));\n    return c;", "for (int k = 0; k < 7; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));\n    return c;"),
    "the byte form keeps bits above 7": ("c ^= b & 0xFFu;", "c ^= b;"),
    "no final xor": ("#define BYTES_CRC_DONE(c) (~(c))", "#define BYTES_CRC_DONE(c) (c)"),
    "a wrong nibble-table entry": ("0x76DC4190u", "0x76DC4191u"),
    "the nibble step done once per byte": ("        c = bytes_crc_nib[c & 15u] ^ (c >> 4);\n        c = bytes_crc_nib[c & 15u] ^ (c >> 4);\n", "        c = bytes_crc_nib[c & 15u] ^ (c >> 4);\n"),
    "ld32le with the halves swapped": ("return bytes_ld16le(p) | (bytes_ld16le(p + 2) << 16);", "return bytes_ld16le(p + 2) | (bytes_ld16le(p) << 16);"),
    "ld32be reads little-endian": ("((uint32_t)p[0] << 24) | ((uint32_t)p[1] << 16) | ((uint32_t)p[2] << 8) | p[3]; }", "((uint32_t)p[3] << 24) | ((uint32_t)p[2] << 16) | ((uint32_t)p[1] << 8) | p[0]; }"),
    "volatile ld16 drops the high byte": ("bytes_ld16le_v(const volatile uint8_t *p) { return (uint32_t)p[0] | ((uint32_t)p[1] << 8); }", "bytes_ld16le_v(const volatile uint8_t *p) { return (uint32_t)p[0]; }"),
}
for name, (a, b) in MUTANTS.items():
    if a not in src: check("mutant applies: " + name, False); continue
    mok, mbad = run(src.replace(a, b, 1))
    check("mutant caught: " + name, mok and mbad > 0)
print("PASSED" if not fails else "FAILED (%d)" % fails)
sys.exit(1 if fails else 0)
