#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/text_tables_preview.py (2026-12-11, D-T28). Preview: the engine's text pixels (C-CHAR-3, 5/6/5 fields) with the shipped (old) and the contract's derived (new) weight tables, for two fonts and both polarities."""
import struct, sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageFont
ROOT = Path(__file__).resolve().parent.parent
OLD = {"dark": (0,4,6,7,8,10,10,11,12,13,13,14,15,15,16,16), "light": (0,1,1,2,3,3,4,5,6,7,8,9,10,12,13,16)}
NEW = {"dark": (0,4,6,7,8,9,10,11,12,13,13,14,15,15,16,16), "light": (0,0,1,2,2,3,4,4,5,6,7,8,9,11,13,16)}
def load(path):
    b = path.read_bytes(); assert b[:4] == b"TFNT"
    nr = b[32]
    pos = 36
    ranges = [struct.unpack_from("<HH", b, pos + 4*i) for i in range(nr)]; pos += 4*nr
    n = sum(l-f+1 for f, l in ranges); adv = list(b[pos:pos+n]); pos += (n + 3) // 4 * 4
    words = struct.unpack_from("<%dI" % (n*32), b, pos)
    return ranges, adv, words
def glyph_cov(font, code):
    ranges, adv, words = font; idx = 0
    for f, l in ranges:
        if f <= code <= l: idx += code - f; break
        idx += l - f + 1
    else: return None, 8
    g = words[idx*32:(idx+1)*32]
    rows = []
    for y in range(16):
        w0, w1 = g[2*y], g[2*y+1]
        rows.append([(w0 >> (4*k)) & 15 for k in range(8)] + [(w1 >> (4*k)) & 15 for k in range(8)])
    return rows, adv[idx]
def c565(v): return ((v >> 11) & 31, (v >> 5) & 63, v & 31)
def mix(fg, bg, wt):
    f, b = c565(fg), c565(bg)
    return tuple((f[i]*wt + b[i]*(16-wt)) // 16 for i in range(3))
def to8(r, g, b): return ((r << 3) | (r >> 2), (g << 2) | (g >> 4), (b << 3) | (b >> 2))
def hex565(s):
    s = s.strip()
    if s.startswith("0x"): return int(s, 16)
    r, g, b = int(s[1:3], 16), int(s[3:5], 16), int(s[5:7], 16)
    return ((r >> 3) << 11) | ((g >> 2) << 5) | (b >> 3)
import json
th = json.load(open(ROOT / "themes/tau.json"))
POL = {"dark": ("text on a dark ground (TEXT_W_DARK)", hex565(th["dark"]["text_primary"]), hex565(th["dark"]["surface"])),
       "light": ("text on a light ground (TEXT_W_LIGHT)", hex565(th["light"]["text_primary"]), hex565(th["light"]["surface"]))}
FONTS = (("Tamzen Regular (default)", "Tamzen8x16r.tfnt"), ("Space Grotesk SemiBold", "SpaceGrotesk-SemiBold.tfnt"))
TEXT = "Volume 75%  The quick brown fox 0123456789 Rg"
ZOOM = 3
def render(font, tbl, fg, bg):
    W = sum(glyph_cov(font, ord(c))[1] for c in TEXT) + 4
    im = Image.new("RGB", (W, 20), to8(*c565(bg)))
    x = 2
    for ch in TEXT:
        rows, a = glyph_cov(font, ord(ch))
        if rows:
            for y in range(16):
                for k in range(16):
                    c = rows[y][k]
                    if c and x + k < W: im.putpixel((x + k, 2 + y), to8(*mix(fg, bg, tbl[c])))
        x += a
    return im
tiles = []
for fname, fn in FONTS:
    font = load(ROOT / "fw2/generated/fonts" / fn)
    for pol, (plabel, fg, bg) in POL.items():
        o, n = render(font, OLD[pol], fg, bg), render(font, NEW[pol], fg, bg)
        diff = sum(1 for p, q in zip(list(o.tobytes()), list(n.tobytes())) if p != q)
        tiles.append((fname + " / " + plabel, o, n, diff))
pad, lab = 8, 16
Wt = max(t[1].width for t in tiles) * ZOOM
H = len(tiles) * (20 * ZOOM * 2 + lab * 2 + pad) + 30
out = Image.new("RGB", (Wt + 2*pad, H), (128, 128, 128)); d = ImageDraw.Draw(out)
y = 6
d.text((pad, y), "Text weight tables: shipped (old) above, contract-derived (new) below. 3x zoom, C-CHAR-3 arithmetic, Tau theme colours.", fill=(255, 255, 255)); y += 24
for label, o, n, diff in tiles:
    d.text((pad, y), f"{label}   [{diff} pixels differ]", fill=(255, 255, 255)); y += lab
    for nm, im in (("old", o), ("new", n)):
        out.paste(im.resize((im.width*ZOOM, im.height*ZOOM), Image.NEAREST), (pad, y)); y += 20*ZOOM
    y += pad
out.save(ROOT / "docs/specs/features/font_preview/text_tables_old_new.png"); print("ok", out.size, [(t[0][:20], t[3]) for t in tiles])
