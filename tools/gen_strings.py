#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Build a language file (tau-lang-XX.bin) from strings/XX.tsv; Japanese and Chinese also need a font file the caller supplies (never stored in the repository).

Layout: "TLNG", u16 version 1, u16 count, u32 CRC-32 of everything after the 16-byte header, u32 offset of the glyph pack; then count entries of
(u32 FNV-1a of the English text, u32 offset of the translation from the file start), sorted by hash; the NUL-terminated translations; padding to 4
bytes; a TGLP glyph pack (tools/tau_glyphpack.py, empty when no character needs it). A translation is in the player's screen encoding: Latin-1 bytes,
and for a character above U+00FF two bytes (0x01 + i // 128, 0x80 + i % 128), i being its glyph's number in the pack (fw2/gfx/gfx.h).

strings/limits.txt holds every built-in string and the widest its translation may be drawn (a Latin character 8 px, a wide one 16): a table that misses
a key, has one that is not listed, or is too wide is refused."""
import argparse
import struct
import unicodedata
import sys
import zlib
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import tau_glyphpack as gp

MAGIC, VERSION, HEAD = b"TLNG", 1, 16
WIDE_MAX = 30 * 128                                  # lead bytes 0x01..0x1E (0x1F is the built-in names)
LIMITS = Path(__file__).resolve().parent.parent / "strings" / "limits.txt"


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


FONTS = ("SpaceGrotesk-SemiBold.tfnt", "SpaceGrotesk-Bold.tfnt", "Tamzen8x16r.tfnt", "Tamzen8x16b.tfnt")
_advances = []


def advances():
    """the advance tables of the selectable fonts (fw2/generated/fonts, the records tools/gen_font_atlases.py writes), from the space on"""
    if not _advances:
        for name in FONTS:
            body = (LIMITS.parent.parent / "fw2/generated/fonts" / name).read_bytes()[12:]
            off = 24 + 4 * body[20]
            n = sum(b - a + 1 for a, b in (struct.unpack_from("<HH", body, 24 + 4 * i) for i in range(body[20])))
            _advances.append(list(body[off:off + n]))
    return _advances


def width(text):
    """pixels in the widest of the fonts: a wide character is 16, an accented letter is as its base letter"""
    def adv(font, c):
        if ord(c) > 0xFF:
            return 16
        o = ord(unicodedata.normalize("NFD", c)[0])
        return font[o - 0x20 if 0x20 <= o <= 0x7E else ord("N") - 0x20]
    return max(sum(adv(f, c) for c in text) for f in advances())


def read_limits(path=LIMITS):
    """-> {english: max px}"""
    return {en: int(px) for en, px in (l.rsplit("\t", 1) for l in Path(path).read_text(encoding="utf-8").splitlines() if l and not l.startswith("#"))}


def check(rows, limits):
    """-> the problems of a table against the limits, as text"""
    have = dict(rows)
    bad = ["missing: %r" % k for k in limits if k not in have]
    bad += ["not a listed string: %r" % k for k in have if k not in limits]
    # a limit is the room of the place; where the English text itself is wider in some font, the translation may be as wide as that
    bad += ["too wide (%d > %d px): %r -> %r" % (width(v), max(limits[k], width(k)), k, v) for k, v in have.items() if k in limits and width(v) > max(limits[k], width(k))]
    return bad


def encode(text, index):
    out = bytearray()
    for c in text:
        if ord(c) > 0xFF:
            i = index[c]
            out += bytes((1 + i // 128, 0x80 + i % 128))
        else:
            out.append(ord(c))
    return bytes(out)


def build(rows, render, bpp=4):
    """rows from read_table; render(chars) -> {code point: 16 x 16 coverage rows} -> the file bytes."""
    keys = sorted((fnv1a(en), tr) for en, tr in rows)
    if len({h for h, _ in keys}) != len(keys):
        raise ValueError("two keys have the same hash: reword one")
    chars = sorted({c for _, tr in keys for c in tr if ord(c) > 0xFF})
    if len(chars) > WIDE_MAX:
        raise ValueError("more than %d different wide characters" % WIDE_MAX)
    index = {c: i for i, c in enumerate(chars)}
    blob, entries = bytearray(), bytearray()
    for h, tr in keys:
        entries += struct.pack("<II", h, HEAD + 8 * len(keys) + len(blob))
        blob += encode(tr, index) + b"\0"
    while (HEAD + len(entries) + len(blob)) % 4:
        blob += b"\0"
    cells = render(chars) if chars else {}
    pack = gp.write_pack({cp: gp.pack_cell(r, bpp) for cp, r in cells.items()}, bpp)
    body = bytes(entries) + bytes(blob) + pack
    return struct.pack("<4sHHII", MAGIC, VERSION, len(keys), zlib.crc32(body) & 0xFFFFFFFF, HEAD + len(entries) + len(blob)) + body


def main(argv):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("table")
    ap.add_argument("--font", help="needed when the table has characters above U+00FF")
    ap.add_argument("--out", required=True)
    a = ap.parse_args(argv)
    rows = read_table(a.table)
    bad = check(rows, read_limits())
    if bad:
        print("\n".join(bad[:20]))
        return 1
    if not a.font and any(ord(c) > 0xFF for _, t in rows for c in t):
        print("%s needs --font" % a.table)
        return 1
    data = build(rows, lambda chars: gp.render_cells(a.font, chars))
    Path(a.out).write_bytes(data)
    print("%s: %d bytes" % (a.out, len(data)))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
