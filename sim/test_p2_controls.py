#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Settings > CONTROLS (fw2/cores/controls_core.h): a read-only list of every button with icons. Up/Down move and wrap, the page scrolls to keep the highlight in view, B or Left goes back, the volume
speaker follows the five ranges of the icon sheet, and every icon id is a real icon; also that every key listed is one the firmware really handles (checked against main_player.c / nowplaying.c)."""
import re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); import mutate     # mutant builds (sim/mutants/)
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)))
    if not ok: fails += 1
def build(td, bug):
    exe = Path(td) / f"c{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wextra", "-Werror", "-Wno-unused-function", "-I", str(ROOT / "fw2/cores"), "-o", str(exe), str(ROOT / "sim/p2_controls_harness.c")], bug), capture_output=True, text=True)
    if r.returncode: print(r.stderr); sys.exit(1)
    return exe
def run(exe, keys):
    return subprocess.run([str(exe)], input=keys, capture_output=True, text=True).stdout.strip().split("\n")
with tempfile.TemporaryDirectory() as td:
    g = build(td, 0)
    o = run(g, "")
    m = re.match(r"open sel=0 top=0 n=(\d+) vis=(\d+)", o[0]); n, vis = int(m[1]), int(m[2])
    check("the page opens on the first row and has more rows than fit (it scrolls)", n > vis, o[0])
    o = run(g, "U")
    check("Up from the first row wraps to the last and scrolls to the end", o[1] == f"U sel={n-1} top={n-vis} back=0", o[1])
    o = run(g, " ".join("D" * n))
    check("Down n times wraps back to the first row at the top", o[-2] == "D sel=0 top=0 back=0", o[-2])
    o = run(g, " ".join("D" * vis))
    check("the highlight scrolls the page one row when it leaves the bottom", o[vis] == f"D sel={vis} top=1 back=0", o[vis])
    o = run(g, "D B"); check("B goes back", o[2].endswith("back=1"), o)
    o = run(g, "L"); check("Left goes back", o[1].endswith("back=1"), o)
    o = run(g, "v 0 v 1 v 33 v 34 v 66 v 67 v 99 v 100")
    ic = [int(x.split("icon=")[1]) for x in o[1:9]]
    check("volume speaker: 0 mute, 1-33 / 34-66 / 67-99 the three speakers, 100 the full one (the five ranges of the sheet)", ic == [9, 10, 10, 11, 11, 12, 12, 13], ic)
    check("every icon id used by a row is a real icon", o[-1] == "icons: ok", o[-1])
    for bug, what, scen in ((1, "Up/Down clamp instead of wrapping", "U"), (2, "the volume ranges are off by one at their ends", "v 33 v 66 v 99")):
        b = build(td, bug)
        check(f"mutant caught: {what}", run(b, scen) != run(g, scen))
src = (ROOT / "fw2/app/main_player.c").read_text() + (ROOT / "fw2/ui/nowplaying.c").read_text()
for key, pat in (("A play/pause", "KEY_A) mp3play_act(MPA_PLAYPAUSE"), ("B restart", "KEY_B) mp3play_act(MPA_RESTART"), ("X meter", "KEY_X) meters_next"), ("Y EQ", "KEY_Y) halcyon_cycle"),
                 ("L accent", "KEY_L1) theme_pick_step"), ("Select+L repeat", "KEY_L1) mp3play_act(MPA_REPEAT"), ("Select+X preset", "KEY_X) meters_preset_next"), ("Select+Y fullscreen", "KEY_Y) views_switch(cur == V_FULLSCREEN"),
                 ("Select+A favorite", "(edge & KEY_A) && mp3play_np()->valid) (void)ustate_fav_toggle"), ("Select+B", "(P2_DIAG ? V_INFO : V_ABOUT)"), ("Select+Up album", "KEY_UP) mp3play_act(MPA_ALBUM"), ("Select+Left seek 1 s", "KEY_LEFT) mp3play_act(MPA_SEEK, -1)")):
    check(f"the firmware handles: {key}", pat in src, pat)
core = (ROOT / "fw2/cores/controls_core.h").read_text()
check("W1: the list says what the METERS page keys do (MENU > METERS: A SET, X CONFIGURE) and what Start+X does", '{ "MENU > METERS",   "A SET  X CONFIGURE"' in core and '"START + X",        "METER CONFIGURE"' in core)
check("W1: the text fits the columns in the widest font (Space Grotesk): the key in 136 px (132), the action in 224 px (161)", len("MENU > METERS") <= 13 and len("A SET  X CONFIGURE") <= 18)
check("chapters: Start+Y opens the playing track's CHAPTERS (main_player.c) and Y in the library opens a track's (transport/browser.c); both are listed", "(keys & KEY_START) && (edge & KEY_Y)) (void)chapters_view_open_playing()" in src and "(edge & KEY_Y) && chapters_open(0)" in (ROOT / "fw2/transport/browser.c").read_text() and '"START + Y",        "CHAPTERS (BOOK)"' in core and '"LIBRARY: Y",       "CHAPTERS (BOOK)"' in core and len("CHAPTERS (BOOK)") <= 18)
check("the firmware really opens Configure on Start+X (main_player.c)", "(keys & KEY_START) && (edge & KEY_X)) views_switch(V_CONFIGURE)" in src)
# the library's keys (transport/browser.c), and every row of the list in every language: the key fits before the action and the action on the screen (icons that do not fit are left out)
br = (ROOT / "fw2/transport/browser.c").read_text()
rows = re.findall(r'^    \{ "([^"]+)",\s+(.*?)\{ (\w+), (\w+), (\w+) \} \},$', core, re.M)
listed = {(k, w) for k, x, *_ in rows for w in re.findall(r'"([^"]+)"', x)}
for row, pat in ((("LIBRARY: X", "QUEUE / PLAYLIST"), "else if (menu_build()) { ui.page = PG_MENU"), (("LIBRARY: SEL+X", "FAVORITE"), "if (sel) { if (n && track) fav_note("),
                 (("LIBRARY: L/R", "UP NEXT"), "if (edge & (KEY_L1 | KEY_R1)) { ui.page = PG_QUEUE"), (("LEFT / RIGHT", "LIBRARY: PAGE"), "if (edge & KEY_RIGHT) br_page(&b, 1)"),
                 (("SEL + UP/DOWN", "PLAYLIST: SORT"), "if (sel && (edge & (KEY_UP | KEY_DOWN)) && br_cur(&b)->kind == BK_ULIST)")):
    check(f"listed and handled in the library: {row}", row in listed and pat in br)
check("listed: Select+A FAVORITE, Select+B ABOUT (INFO PAGE in the Diagnostic Build)", ("SEL + A", "FAVORITE") in listed and 'P2_DIAG ? "INFO PAGE" : "ABOUT"' in core)
sys.path.insert(0, str(ROOT / "tools")); import gen_strings as gs
view = (ROOT / "fw2/ui/controls_view.c").read_text()
def at(k):      # a position on the handheld: a number, or (GFX_W - n) with GFX_W = 400
    m = re.search(r"#define %s (?:(\d+)u|\(GFX_W - (\d+)u\))" % k, view); return int(m[1]) if m[1] else 400 - int(m[2])
px = {k: at(k) for k in ("KEY_X0", "WHAT_X", "ICON_R")}
bad = []
for table in [None] + sorted((ROOT / "strings").glob("*.tsv")):
    d = dict(gs.read_table(table)) if table else {}
    for k, x, *_ in rows:
        room = 400 - 12 - px["WHAT_X"]
        if gs.width(d.get(k, k)) > px["WHAT_X"] - px["KEY_X0"] - 4: bad.append((table and table.stem, d.get(k, k), gs.width(d.get(k, k))))
        bad += [(table and table.stem, d.get(w, w), gs.width(d.get(w, w)), room) for w in re.findall(r'"([^"]+)"', x) if gs.width(d.get(w, w)) > room]
check("icons are left out when the text needs their room", "w + more + 8u > room) { n = 0; break; }" in view)
check("every row fits its columns in every language and font", len(rows) > 25 and not bad, bad)
import json
maps = json.loads((ROOT / "dist/Cores/alfatreze.TAU/input.json").read_text())["input"]["controllers"][0]["mappings"]
check("the Pocket's own button list (input.json): at most 8 names of at most 19 characters, Start is Settings and Select the library", len(maps) <= 8 and all(len(m["name"]) <= 19 for m in maps)
      and {m["key"]: m["name"] for m in maps}.items() >= {"pad_btn_start": "Settings", "pad_btn_select": "Library, modifier"}.items())
print("FAILED" if fails else "PASSED"); sys.exit(1 if fails else 0)
