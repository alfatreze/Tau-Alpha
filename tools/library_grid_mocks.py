#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mock sheets for the library page (now playing row, grouping) and the grid views of the themes and meters, 400 x 360 with the player's own font, theme seeds and meter previews.
Usage: python3 tools/library_grid_mocks.py OUT_DIR   (needs Pillow). Track, album and playlist names are invented."""
import json, re, struct, sys
from pathlib import Path
from PIL import Image, ImageDraw
R = Path(__file__).resolve().parent.parent
rgb = lambda c: ((c >> 11) * 255 // 31, ((c >> 5) & 63) * 255 // 63, (c & 31) * 255 // 31)
mix = lambda a, b, t: tuple(round(x + (y - x) * t) for x, y in zip(a, b))


class Font:
    def __init__(self, path):
        d = path.read_bytes(); p = 28
        _, _, _, nr, _, _ = struct.unpack_from("<HBBBBH", d, p); p += 8
        rng = [struct.unpack_from("<HH", d, p + 4 * i) for i in range(nr)]; p += 4 * nr
        codes = [c for a, b in rng for c in range(a, b + 1)]; n = len(codes)
        self.adv = d[p:p + n]; p += (n + 3) // 4 * 4
        self.w = struct.unpack_from("<%dI" % (n * 32), d, p); self.i = {c: i for i, c in enumerate(codes)}

    def width(self, s): return sum(self.adv[self.i.get(ord(c), self.i[32])] for c in s)

    def text(self, im, x, y, s, fg, maxw=None):
        px = im.load()
        while maxw and s and self.width(s) > maxw: s = s[:-1]
        for c in s:
            i = self.i.get(ord(c), self.i[32])
            for r in range(16):
                for k in range(16):
                    cov = (self.w[i * 32 + r * 2 + k // 8] >> (4 * (k % 8))) & 15
                    if cov and 0 <= x + k < im.width and 0 <= y + r < im.height: px[x + k, y + r] = mix(px[x + k, y + r], fg, cov / 15)
            x += self.adv[i]
        return x


F = Font(R / "fw2/generated/fonts/SpaceGrotesk-SemiBold.tfnt")
THEMES = []
for m in re.finditer(r'\{ "([^"]+)",(.*?)\n  \} \}', (R / "fw2/cores/theme_seeds.h").read_text(), re.S):
    v = [rgb(int(x, 16)) for x in re.findall(r"0x([0-9A-F]{4})u", m.group(2).split("{\n", 1)[1].split("} },")[0])]
    THEMES.append(dict(name=m.group(1), bg=v[0], text=v[1], chrome=v[2], on=v[3], zones=v[4:7], acc=v[7:]))
TAU = THEMES[0]
BG, FG, ACC = TAU["bg"], TAU["text"], TAU["acc"][0]
DIM, SURF, LINE, ONA = mix(BG, FG, .55), mix(BG, FG, .10), mix(BG, FG, .2), (0, 0, 0)


def cover(n):
    c = Image.new("RGB", (128, 128)); d = ImageDraw.Draw(c)
    for y in range(128): d.line([(0, y), (127, y)], fill=(30 + y, 60 + y // 2, 160 - y // 2))
    d.ellipse([60, 14, 112, 66], fill=(250, 200, 70)); d.polygon([(0, 128), (46, 52), (92, 128)], fill=(40, 70, 60)); d.polygon([(40, 128), (94, 72), (128, 110), (128, 128)], fill=(200, 60, 70))
    return c.resize((n, n), Image.BOX)


def icon(im, x, y, kind, c, s=18):
    k = 8; m = Image.new("L", (s * k, s * k)); d = ImageDraw.Draw(m); u = s * k / 18
    B = lambda *a, f=255: d.rectangle([v * u for v in a], fill=f)
    E = lambda *a, f=255: d.ellipse([v * u for v in a], fill=f)
    P = lambda pts, f=255: d.polygon([(a * u, b * u) for a, b in pts], fill=f)
    if kind == "star":
        import math
        P([(9 + (8.5 if i % 2 == 0 else 3.6) * math.sin(i * math.pi / 5), 9.6 - (8.5 if i % 2 == 0 else 3.6) * math.cos(i * math.pi / 5)) for i in range(10)])
    elif kind == "list":
        for i in range(3): B(1, 3 + i * 5, 3, 5 + i * 5); B(6, 3 + i * 5, 17, 5 + i * 5)
    elif kind == "clock": E(1, 1, 17, 17); E(3, 3, 15, 15, f=0); B(8, 5, 10, 10); B(8, 8.4, 13, 10.2)
    elif kind == "bars": B(2, 9, 5, 16); B(7.5, 5, 10.5, 16); B(13, 1, 16, 16)
    elif kind == "person": E(5, 1, 13, 9); d.pieslice([1.5 * u, 10 * u, 16.5 * u, 26 * u], 180, 360, fill=255)
    elif kind == "disc": E(1, 1, 17, 17); E(6.5, 6.5, 11.5, 11.5, f=0); E(8, 8, 10, 10)
    elif kind == "note": E(2, 11, 8, 17); B(6.3, 2, 8, 14); B(6.3, 2, 15, 5); B(13.3, 2, 15, 11); E(9, 8.5, 15, 14.5)
    elif kind == "shuffle":
        d.line([(1 * u, 5 * u), (5 * u, 5 * u), (11 * u, 13 * u), (14 * u, 13 * u)], fill=255, width=int(2 * u)); d.line([(1 * u, 13 * u), (5 * u, 13 * u), (11 * u, 5 * u), (14 * u, 5 * u)], fill=255, width=int(2 * u))
        P([(13, 1.5), (17.5, 5), (13, 8.5)]); P([(13, 9.5), (17.5, 13), (13, 16.5)])
    im.paste(Image.new("RGB", (s, s), c), (x, y), m.resize((s, s), Image.LANCZOS))


def right(im, x, y, s, c): F.text(im, x - F.width(s), y, s, c)


def page(title, pos=None, tabs=False):
    im = Image.new("RGB", (400, 360), BG); d = ImageDraw.Draw(im)
    x = F.text(im, 20, 8, title, ACC)
    if tabs: right(im, 380, 8, "L R  UP NEXT 3", DIM)
    elif pos: right(im, 380, 8, pos, DIM)
    return im, d


def foot(im, a, b): F.text(im, 20, 322, a, DIM); F.text(im, 20, 340, b, DIM)


def card(im, d, sel, y=32, h=54):
    d.rounded_rectangle([12, y, 387, y + h - 1], 8, fill=ACC if sel else SURF)
    im.paste(cover(h - 12), (20, y + 6))
    x = 20 + h - 12 + 12; f = ONA if sel else FG
    for i, b in enumerate((9, 14, 6)): d.rectangle([x + i * 4, y + 21 - b, x + i * 4 + 2, y + 21], fill=f if sel else ACC)
    F.text(im, x + 18, y + 8, "NOW PLAYING", ONA if sel else ACC); right(im, 377, y + 8, "4 / 12", ONA if sel else DIM)
    F.text(im, x, y + 28, "Paper Lanterns", f, 290)


ITEMS = [("star", "FAVORITES", "38"), ("list", "PLAYLISTS", "6"), ("clock", "RECENT", "50"), ("bars", "MOST PLAYED", "50"), ("person", "ARTISTS", "124"), ("disc", "ALBUMS", "211"), ("note", "ALL TRACKS", "2,480"), ("shuffle", "SHUFFLE ALL", "")]


def lib_now():
    im, d = page("LIBRARY", "1/8")
    for i, t in enumerate(("ARTISTS", "ALBUMS", "ALL TRACKS", "SHUFFLE ALL", "PLAYLISTS", "FAVORITES", "MOST PLAYED", "RECENT")):
        if i == 0: d.rectangle([0, 34, 399, 63], fill=ACC)
        F.text(im, 20, 41 + i * 30, t, ONA if i == 0 else FG)
    foot(im, "UP DOWN MOVE  LEFT RIGHT PAGE  X MENU", "A OPEN OR PLAY  B BACK  L R QUEUE"); return im


def lib_a(sel=0):
    im, d = page("LIBRARY", tabs=True); card(im, d, sel == 0); y = 91
    for i, (k, t, n) in enumerate(ITEMS):
        if i in (4, 7): d.rectangle([20, y + 3, 379, y + 3], fill=LINE); y += 7
        on = sel == i + 1
        if on: d.rectangle([0, y, 399, y + 25], fill=ACC)
        icon(im, 22, y + 4, k, ONA if on else ACC); F.text(im, 52, y + 5, t, ONA if on else FG); right(im, 380, y + 5, n, ONA if on else DIM); y += 26
    foot(im, "UP DOWN MOVE  X MENU", "A OPEN  B BACK  L R QUEUE"); return im


def lib_b(sel=0):
    im, d = page("LIBRARY", tabs=True); card(im, d, sel == 0)
    F.text(im, 16, 91, "YOURS", DIM); F.text(im, 206, 91, "COLLECTION", DIM)
    for i, (k, t, n) in enumerate(ITEMS):
        x, y = 12 + (i // 4) * 190, 110 + (i % 4) * 51; on = sel == i + 1
        d.rounded_rectangle([x, y, x + 184, y + 45], 6, fill=ACC if on else SURF)
        icon(im, x + 10, y + 14, k, ONA if on else ACC)
        F.text(im, x + 38, y + (6 if n else 15), t, ONA if on else FG, 140)
        if n: F.text(im, x + 38, y + 24, n, ONA if on else DIM)
    foot(im, "UP DOWN LEFT RIGHT MOVE  X MENU", "A OPEN  B BACK  L R QUEUE"); return im


def lib_album():
    im, d = page("Paper Lanterns", "4/12"); im.paste(cover(40), (20, 32)); F.text(im, 72, 34, "The Quiet Harbour", FG); F.text(im, 72, 53, "2019   12 TRACKS   47 MIN", DIM)
    d.rectangle([20, 79, 379, 79], fill=LINE)
    for i, (t, n) in enumerate((("First Light", "3:41"), ("Tidewater", "4:05"), ("Salt and Copper", "3:28"), ("Paper Lanterns", "5:12"), ("Northbound", "2:57"), ("Low Season", "4:44"), ("The Ferryman's Radio", "3:36"), ("Half a Moon", "4:19"))):
        y = 84 + i * 29; on = i == 4; play = i == 3
        if on: d.rectangle([0, y, 399, y + 28], fill=ACC)
        if play:
            for j, b in enumerate((9, 14, 6)): d.rectangle([24 + j * 4, y + 21 - b, 26 + j * 4, y + 21], fill=ACC)
        else: right(im, 40, y + 7, str(i + 1), ONA if on else DIM)
        F.text(im, 52, y + 7, t, ONA if on else ACC if play else FG, 260); right(im, 380, y + 7, n, ONA if on else DIM)
    foot(im, "UP DOWN MOVE  LEFT RIGHT PAGE  X MENU", "A PLAY  B BACK  L R QUEUE"); return im


def thumb(key):
    t = json.loads((R / "meters" / key / "thumb.json").read_text()); im = Image.new("RGB", (56, 32)); o = []
    for b in bytes.fromhex(t["rle"]): o += [rgb(t["palette"][b >> 5])] * ((b & 31) + 1)
    im.putdata(o[:56 * 32]); return im


def bars_thumb():
    im = Image.new("RGB", (56, 32), SURF); d = ImageDraw.Draw(im)
    for i, h in enumerate((8, 14, 22, 27, 20, 25, 16, 11, 18, 9, 6)): d.rectangle([2 + i * 5, 30 - h, 4 + i * 5, 29], fill=ACC)
    return im


def meters(sel=4, cur=1):
    ks = [("bars", "BARS"), ("chladni", "CHLADNI"), ("layered_wave", "LAYERED WAVE"), ("lyrics", "LYRICS"), ("sound_map", "SOUND MAP"), ("vu_master", "MASTER VU"), ("waterfall_grid", "WATERFALL"), ("winamp_bars", "WINAMP BARS"), ("winamp_scope", "WINAMP SCOPE")]
    im, d = page("METERS", "%s  %d/9" % (ks[sel][1], sel + 1))
    for i, (k, n) in enumerate(ks):
        x, y = 14 + (i % 3) * 126, 36 + (i // 3) * 94
        if i == sel: d.rounded_rectangle([x - 5, y - 5, x + 124 - 5, y + 86], 6, fill=ACC)
        im.paste((bars_thumb() if k == "bars" else thumb(k)).resize((112, 64), Image.NEAREST), (x + 1, y + 1))
        d.rectangle([x, y, x + 113, y + 65], outline=ACC if i == sel else LINE)
        F.text(im, x + 1, y + 69, n, ONA if i == sel else FG, 98 if i == cur else 112)
        if i == cur: right(im, x + 113, y + 69, "*", ONA if i == sel else ACC)
    foot(im, "A SET  X CONFIGURE  Y LIST", "B BACK  START CLOSE"); return im


def themes(sel=5, cur=0, first=0):
    im, d = page("THEME", "%d/20" % (sel + 1))
    for i, t in enumerate(THEMES[first:first + 12]):
        i += first; x, y = 14 + ((i - first) % 3) * 126, 37 + ((i - first) // 3) * 71
        if i == sel: d.rounded_rectangle([x - 5, y - 5, x + 119, y + 66], 7, fill=FG); d.rounded_rectangle([x - 2, y - 2, x + 116, y + 63], 5, fill=BG)
        d.rectangle([x, y, x + 114, y + 61], fill=t["bg"], outline=None if i == sel else mix(t["bg"], t["text"], .3))
        F.text(im, x + 6, y + 4, t["name"], t["text"])
        if i == cur: right(im, x + 109, y + 4, "*", t["acc"][0])
        for j, h in enumerate((7, 12, 18, 10, 20, 15, 9, 14)): d.rectangle([x + 7 + j * 6, y + 45 - h, x + 10 + j * 6, y + 45], fill=t["acc"][0])
        for j, a in enumerate(t["acc"][:4]): d.rectangle([x + 62 + j * 12, y + 29, x + 70 + j * 12, y + 37], fill=a)
        for j in range(12): d.rectangle([x + 62 + j * 4, y + 42, x + 64 + j * 4, y + 45], fill=t["zones"][0 if j < 7 else 1 if j < 10 else 2])
        d.rectangle([x + 1, y + 50, x + 113, y + 60], fill=t["chrome"]); d.rectangle([x + 7, y + 54, x + 107, y + 55], fill=mix(t["chrome"], t["on"], .4)); d.rectangle([x + 7, y + 54, x + 50, y + 55], fill=t["on"])
    foot(im, "A PICK  X ACCENTS  Y LIST", "B BACK  START CLOSE"); return im


def sheet(path, shots, cols):
    rows = (len(shots) + cols - 1) // cols; s = Image.new("RGB", (cols * 816 + 16, rows * 772 + 16), (58, 58, 62))
    for i, (cap, im) in enumerate(shots):
        x, y = 16 + (i % cols) * 816, 12 + (i // cols) * 772; t = Image.new("RGB", (400, 18), (58, 58, 62)); F.text(t, 0, 1, cap, (235, 235, 235))
        s.paste(t.resize((800, 36), Image.NEAREST), (x, y)); s.paste(im.resize((800, 720), Image.NEAREST), (x, y + 38))
    s.save(path)


if __name__ == "__main__":
    out = Path(sys.argv[1])
    sheet(out / "library_mocks_2026-12-24.png", [("TODAY", lib_now()), ("A: GROUPED LIST", lib_a(0)), ("B: TWO COLUMNS", lib_b(0)), ("AN ALBUM, OPENED FROM NOW PLAYING", lib_album())], 2)
    sheet(out / "grid_mocks_2026-12-24.png", [("METERS", meters()), ("THEMES", themes())], 2)
