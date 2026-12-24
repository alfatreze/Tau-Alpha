#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Build a language file (tau-lang-XX.bin) from strings/XX.tsv and a font file the caller supplies (never stored in the repository).

Layout: "TLNG", u16 version 1, u16 count, u32 CRC-32 of everything after the 16-byte header, u32 offset of the glyph pack; then count entries of
(u32 FNV-1a of the English text, u32 offset of the translation from the file start), sorted by hash; the NUL-terminated UTF-8 translations; padding to 4
bytes; a TGLP glyph pack (tools/tau_glyphpack.py) with every character the translations use above U+00FF."""
import argparse
import struct
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tau_glyphpack as gp

MAGIC, VERSION, HEAD = b"TLNG", 1, 16


def fnv1a(text):
    h = 0x811C9DC5
    for b in text.encode("utf-8"):
        h = ((h ^ b) * 0x01000193) & 0xFFFFFFFF
    return h


def read_table(path):
    """-> [(english, translation)]; raises ValueError on a malformed or repeated line."""
    rows, seen = [], set()
    for n, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), 1):
        if not line or line.startswith("#"):
            continue
        part = line.split("\t")
        if len(part) != 2 or not part[0] or not part[1] or part[0] in seen:
            raise ValueError("%s line %d: want one new key, one tab, one translation" % (path, n))
        seen.add(part[0])
        rows.append((part[0], part[1]))
    return rows


def build(rows, render, bpp=4):
    """rows from read_table; render(chars) -> {code point: 16 x 16 coverage rows} -> the file bytes."""
    keys = sorted((fnv1a(en), tr) for en, tr in rows)
    if len({h for h, _ in keys}) != len(keys):
        raise ValueError("two keys have the same hash: reword one")
    blob, entries = bytearray(), bytearray()
    for h, tr in keys:
        entries += struct.pack("<II", h, HEAD + 8 * len(keys) + len(blob))
        blob += tr.encode("utf-8") + b"\0"
    while (HEAD + len(entries) + len(blob)) % 4:
        blob += b"\0"
    chars = sorted({c for _, tr in keys for c in tr if ord(c) > 0xFF})
    pack = gp.write_pack({cp: gp.pack_cell(r, bpp) for cp, r in render(chars).items()}, bpp)
    body = bytes(entries) + bytes(blob) + pack
    return struct.pack("<4sHHII", MAGIC, VERSION, len(keys), zlib.crc32(body) & 0xFFFFFFFF, HEAD + len(entries) + len(blob)) + body


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("table")
    ap.add_argument("--font", required=True)
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    data = build(read_table(a.table), lambda chars: gp.render_cells(a.font, chars))
    Path(a.out).write_bytes(data)
    print("%s: %d bytes" % (a.out, len(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
