#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Tests for tools/tau_glyphpack.py: the cell packing at 1, 2 and 4 bits round-trips, the pack parses back, and every corruption is refused."""
import os
import random
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "tools"))
import tau_glyphpack as g

fails = 0


def check(name, ok):
    global fails
    print(("ok   " if ok else "FAIL ") + name)
    fails += 0 if ok else 1


rng = random.Random(7)
for bpp in (1, 2, 4):
    rows = [[rng.randrange(256) for _ in range(g.CELL)] for _ in range(g.CELL)]
    data = g.pack_cell(rows, bpp)
    check("cell size at %d bpp is %d bytes" % (bpp, g.CELL * ((g.CELL * bpp + 7) // 8)), len(data) == g.CELL * ((g.CELL * bpp + 7) // 8))
    back = g.unpack_cell(data, bpp)
    check("cell round trip at %d bpp" % bpp, all(back[y][x] == g.quantise(rows[y][x], bpp) for y in range(g.CELL) for x in range(g.CELL)))
check("quantise 1 bit: 127 -> 0, 128 -> 1", g.quantise(127, 1) == 0 and g.quantise(128, 1) == 1)
check("quantise 2 bits: 0 -> 0, 255 -> 3", g.quantise(0, 2) == 0 and g.quantise(255, 2) == 3)
check("quantise 4 bits: 255 -> 15", g.quantise(255, 4) == 15)

glyphs = {cp: g.pack_cell([[rng.randrange(256) for _ in range(g.CELL)] for _ in range(g.CELL)], 2) for cp in (0x3042, 0x4E00, 0x20, 0x9F8D)}
pack = g.write_pack(glyphs, 2)
bpp, back = g.read_pack(pack)
check("pack round trip", bpp == 2 and back == glyphs)
check("empty pack round trip", g.read_pack(g.write_pack({}, 4)) == (4, {}))


def refused(data):
    try:
        g.read_pack(data)
        return False
    except ValueError:
        return True


check("bad magic refused", refused(b"XXXX" + pack[4:]))
check("truncated pack refused", refused(pack[:-1]))
check("flipped glyph byte refused (CRC)", refused(pack[:-3] + bytes([pack[-3] ^ 1]) + pack[-2:]))
check("version 2 refused", refused(pack[:4] + b"\x02\x00" + pack[6:]))
check("too short refused", refused(b"TGLP"))
try:
    g.write_pack({1: b"x"}, 1)
    check("wrong glyph size refused on write", False)
except ValueError:
    check("wrong glyph size refused on write", True)
try:
    g.write_pack({}, 3)
    check("bpp 3 refused on write", False)
except ValueError:
    check("bpp 3 refused on write", True)
# every single-byte corruption of a body is refused or yields the same glyphs (the CRC makes it refused)
bad = 0
for i in range(16, len(pack), 7):
    b = bytearray(pack); b[i] ^= 0x55
    if not refused(bytes(b)):
        bad += 1
check("single-byte corruptions in the body are all refused", bad == 0)
print("glyphpack: %d failure(s)" % fails)
sys.exit(1 if fails else 0)
