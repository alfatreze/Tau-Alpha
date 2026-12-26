#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Glyph pack writer and reader for CJK text (spec docs/specs/features/settings-ui/LOCALIZATION_SPEC.md sections 1a and 1b, owner decision D-R04).

FEASIBILITY TOOL, host only: it renders the characters of a text to 16 x 16 cells from a font file the caller supplies (the font is never stored in the
repository), quantises the coverage to 1, 2 or 4 bits and writes a pack: header "TGLP", version 1, bpp, cell size, count, CRC-32 of the rest, a sorted
code point table (u32), a byte offset table (u32) and the glyph bytes (row-major, most significant bits first). `read_pack` parses it back. The firmware
reader and the stash drawing are NOT written yet; this only measures sizes and proves the container round-trips."""
import struct
import sys
import zlib

MAGIC = b"TGLP"
VERSION = 1
CELL = 16
BASELINE = 14                                # the ideographic box is 0.88 em above the baseline and 0.12 em below: this centres it in the cell


def quantise(cov, bpp):
    """cov 0..255 -> an integer of bpp bits (1 bit: threshold 128)."""
    if bpp == 1:
        return 1 if cov >= 128 else 0
    levels = (1 << bpp) - 1
    return (cov * levels + 127) // 255


def pack_cell(rows, bpp):
    """rows: CELL lists of CELL coverage values (0..255) -> bytes, row-major, MSB first, rows padded to a byte."""
    out = bytearray()
    for row in rows:
        acc = nb = 0
        for c in row:
            acc = (acc << bpp) | quantise(c, bpp)
            nb += bpp
            while nb >= 8:
                out.append((acc >> (nb - 8)) & 0xFF)
                nb -= 8
        if nb:
            out.append((acc << (8 - nb)) & 0xFF)
    return bytes(out)


def unpack_cell(data, bpp):
    """The inverse of pack_cell: quantised values (not the original coverage) as CELL rows of CELL ints."""
    rowb = (CELL * bpp + 7) // 8
    rows = []
    for r in range(CELL):
        chunk = data[r * rowb:(r + 1) * rowb]
        bits = int.from_bytes(chunk, "big")
        total = rowb * 8
        rows.append([(bits >> (total - (i + 1) * bpp)) & ((1 << bpp) - 1) for i in range(CELL)])
    return rows


def write_pack(glyphs, bpp):
    """glyphs: {code point: bytes} (each exactly the packed cell size) -> the pack bytes."""
    if bpp not in (1, 2, 4):
        raise ValueError("bpp must be 1, 2 or 4")
    cps = sorted(glyphs)
    size = CELL * ((CELL * bpp + 7) // 8)
    body = bytearray()
    for cp in cps:
        if len(glyphs[cp]) != size:
            raise ValueError("glyph U+%04X has %d bytes, expected %d" % (cp, len(glyphs[cp]), size))
    body += b"".join(struct.pack("<I", cp) for cp in cps)
    body += b"".join(struct.pack("<I", i * size) for i in range(len(cps)))
    body += b"".join(glyphs[cp] for cp in cps)
    head = struct.pack("<4sHBBI", MAGIC, VERSION, bpp, CELL, len(cps))
    return head + struct.pack("<I", zlib.crc32(body) & 0xFFFFFFFF) + bytes(body)


def read_pack(data):
    """The pack bytes -> (bpp, {code point: bytes}); raises ValueError on any inconsistency (bad magic, version, size or CRC)."""
    if len(data) < 16 or data[:4] != MAGIC:
        raise ValueError("not a glyph pack")
    _, ver, bpp, cell, n = struct.unpack("<4sHBBI", data[:12])
    crc = struct.unpack("<I", data[12:16])[0]
    if ver != VERSION or cell != CELL or bpp not in (1, 2, 4):
        raise ValueError("unsupported pack (version %d, cell %d, bpp %d)" % (ver, cell, bpp))
    size = CELL * ((CELL * bpp + 7) // 8)
    body = data[16:]
    if len(body) != n * (8 + size) or (zlib.crc32(body) & 0xFFFFFFFF) != crc:
        raise ValueError("pack size or CRC mismatch")
    cps = struct.unpack("<%dI" % n, body[:4 * n])
    offs = struct.unpack("<%dI" % n, body[4 * n:8 * n])
    gl = body[8 * n:]
    if list(cps) != sorted(set(cps)) or any(o != i * size for i, o in enumerate(offs)):
        raise ValueError("pack tables are not sorted or not dense")
    return bpp, {cp: gl[o:o + size] for cp, o in zip(cps, offs)}


def render_cells(font_path, chars, px=CELL):
    """Render each character to a CELL x CELL coverage grid with PIL (needs Pillow; the font file is the caller's)."""
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(font_path, px, layout_engine=ImageFont.Layout.BASIC)
    cells = {}
    for ch in chars:
        im = Image.new("L", (CELL, CELL), 0)
        ImageDraw.Draw(im).text((0, BASELINE), ch, font=font, fill=255, anchor="ls")
        pix = im.load()
        cells[ord(ch)] = [[pix[x, y] for x in range(CELL)] for y in range(CELL)]
    return cells


def main(argv):
    import argparse
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--font", required=True, help="a TrueType or OpenType font file (not stored in the repository)")
    ap.add_argument("--text", required=True, help="a UTF-8 text file; its distinct characters become the pack")
    ap.add_argument("--bpp", type=int, default=1, choices=(1, 2, 4))
    ap.add_argument("--out", help="write the pack here")
    a = ap.parse_args(argv)
    chars = sorted({c for c in open(a.text, encoding="utf-8").read() if not c.isspace()})
    cells = render_cells(a.font, chars)
    pack = write_pack({cp: pack_cell(r, a.bpp) for cp, r in cells.items()}, a.bpp)
    print("%d glyphs, %d bpp: %d bytes (%.1f bytes per glyph incl. tables), zlib %d bytes" % (len(chars), a.bpp, len(pack), len(pack) / max(1, len(chars)), len(zlib.compress(pack, 9))))
    if a.out:
        open(a.out, "wb").write(pack)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
