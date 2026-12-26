#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The player's screens take their width from GFX_W (fw2/gfx/gfx.h), so the docked 640-wide picture is a layout and not a second set of screens.

1. No number in fw2/ui or fw2/gfx that only fits a 400-pixel screen (the right edge or a full-width box) outside comments; the exceptions are listed with their reason.
2. The handheld values of the shared layout are today's: GFX_W 400, stride 512, and every NP_* that is written from GFX_W.
3. Now Playing at GFX_W = 640 stays on the screen."""
import re, sys
from pathlib import Path
R = Path(__file__).resolve().parents[1]; bad = []
def chk(ok, m):
    if not ok: bad.append(m)
def code(p): return re.sub(r"/\*.*?\*/|//[^\n]*", lambda m: "\n" * m[0].count("\n"), p.read_text(errors="replace"), flags=re.S)
EDGE = re.compile(r"\b(399|400|396|392|388|384|380|376|372|368|364)u?\b")
OK = {("fw2/gfx/gfx.h", "#define GFX_W 400u"): "the one place the width is a number",
      ("fw2/gfx/gfx.c", "uint16_t gfx_scr_w = 400u;"): "the wide build starts at the handheld width",
      ("fw2/gfx/gfx.c", "gfx_scr_w > 400u ? 6u : 2u"): "which of the two widths the engine shows",
      ("fw2/ui/views.c", "docked ? 640u : 400u"): "the two widths",
      ("fw2/ui/nowplaying.c", "np_lay = &np_lays[GFX_W <= 400u"): "which of the two widths",
      ("fw2/ui/nowplaying.c", "{  8u,  8u, 128u, 152u, 240u,"): "the handheld row of the layout table, compared with ui_consts.h and regions.h below",
      ("fw2/ui/meters_internal.h", "#define MTR_BOX_MAX 400u"): "the widest box of a loadable meter, not a position",
      ("fw2/ui/layered_wave.inc", "LW_HMAX >= 400u + 4u"): "the history ring's size, not a position; checked again with the wide layout",
      ("fw2/ui/layered_wave.inc", "MV_LAYERED_WAVE(RES), 16, 400)"): "the most columns the ring holds (the meter's own setting), not a position"}
used = set()
for d in ("fw2/ui", "fw2/gfx"):
    for p in sorted((R / d).iterdir()):
        if p.suffix not in (".c", ".h", ".inc"): continue
        rel = str(p.relative_to(R))
        for n, line in enumerate(code(p).split("\n"), 1):
            if not EDGE.search(line): continue
            k = next((k for k in OK if k[0] == rel and k[1] in line), None)
            if k: used.add(k)
            else: bad.append(f"{rel}:{n}: a number that only fits a 400-wide screen: {line.strip()[:110]}")
for k in OK: chk(k in used, f"exception not needed any more: {k}")
def defs(*files):
    o = {}
    for f in files:
        for m in re.finditer(r"^#define (\w+)\s+(.+?)\s*$", code(R / f), re.M): o.setdefault(m[1], m[2])
    return o
D = defs("fw2/ui/ui_consts.h", "fw2/ui/regions.h")
def val(name, w):
    e = D[name]
    for _ in range(8): e = re.sub(r"\b[A-Z]\w+\b", lambda m: str(w) if m[0] == "GFX_W" else "(" + D[m[0]] + ")", e)
    return eval(re.sub(r"(\d+)u\b", r"\1", e).replace("/", "//"))
TODAY = dict(NP_METER_X=16, NP_METER_W=368, NP_META_X=152, NP_META_W=240, NP_PB_X=18, NP_PB_W=364, NP_CENTRE_X=200, NP_BAR_R_X=236, NP_BAR_R_W=164, NP_BAR_R_X0=270)
for k, v in TODAY.items(): chk(val(k, 400) == v, f"{k} on the handheld is {val(k, 400)}, not {v}")
for w in (400, 640):
    for x, n in (("NP_METER_X", "NP_METER_W"), ("NP_META_X", "NP_META_W"), ("NP_PB_X", "NP_PB_W"), ("NP_BAR_R_X", "NP_BAR_R_W")):
        chk(val(x, w) + val(n, w) <= w, f"{x} + {n} leaves a {w}-wide screen")
F = ["COV_X", "COV_Y", "COV_S", "META_X", "META_W", "PILL_Y", "TITLE_Y", "ARTIST_Y", "ALBUM_Y", "FAULT_Y", "PB_X", "PB_W", "PB_Y", "TIME_Y", "CENTRE_X",
     "METER_X", "METER_W", "METER_Y0", "METER_Y1", "HEAD_Y0", "HEAD_Y1", "FOOT_Y0"]                       # np_lay_t's order
np = code(R / "fw2/ui/nowplaying.c"); rows = [[int(x) for x in re.findall(r"(\d+)u", r)] for r in re.findall(r"\{([^{}]*)\}", np[np.index("np_lays[4]"):np.index("np_lay = ")])]
chk([len(r) for r in rows] == [len(F)] * 4, f"np_lays has four layouts of {len(F)} values: {[len(r) for r in rows]}")
st = re.search(r"typedef struct \{ uint16_t ([^;]*); \} np_lay_t", code(R / "fw2/ui/ui_consts.h"))
chk(st and [x.strip().upper() for x in st[1].split(",")] == F, "np_lay_t's fields are the names above, in this order")
for f, v in zip(F, rows[0]): chk(val("NP_" + f, 400) == v, f"the wide build's handheld layout: {f} is {v}, the plain build says {val('NP_' + f, 400)}")
FT = val("NP_FOOT_Y1", 400)
for i, r in enumerate(rows[1:], 1):
    L = dict(zip(F, r)); box = {"cover": (L["COV_X"], L["COV_Y"], L["COV_S"], L["COV_S"]), "text": (L["META_X"], L["PILL_Y"], L["META_W"], L["ALBUM_Y"] + 16 - L["PILL_Y"]),
        "meter": (L["METER_X"], L["METER_Y0"], L["METER_W"], L["METER_Y1"] - L["METER_Y0"]), "bar": (L["PB_X"], L["PB_Y"], L["PB_W"], L["TIME_Y"] + 16 - L["PB_Y"])}
    chk(L["COV_S"] in (128, 192, 256), f"layout {i}: the cover is a size the art code scales to")
    for a, (x, y, w, h) in box.items():
        chk(x + w <= 640 and y + h <= 332, f"layout {i}: {a} leaves the picture or runs into the footer")
        for b, (X, Y, W, H) in box.items(): chk(a >= b or x + w <= X or X + W <= x or y + h <= Y or Y + H <= y, f"layout {i}: {a} and {b} overlap")
g = (R / "fw2/gfx/gfx.h").read_text()
chk("#define P2_WIDE 0" in g and re.search(r"#else\n#define GFX_W 400u\n#define GFX_STRIDE 512u\n#endif", g), "the header alone is the 400-wide screen (the host tests); fw2/build.sh decides for the player")
chk('WIDE="${WIDE:-1}"' in (R / "fw2/build.sh").read_text(), "the player is built for the docked picture unless WIDE=0 is asked for")
print("\n".join(bad) if bad else "PASSED: fw2/ui and fw2/gfx have no fixed 400-pixel positions; the handheld layout is unchanged"); print("FAILED" if bad else "", end=""); sys.exit(bool(bad))
