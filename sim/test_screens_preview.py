#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The exact screen preview (tools/screens) against real Pocket screenshots: every pixel of the compared areas must be equal. The fixtures are the owner's own captures of 0.7.5 on a Pocket (menu, meter list
dark and light, Configure, Now Playing); magenta marks what is left out: the live meter, the album cover (its rounding changed in 0.8). Also: the committed module is current with the firmware sources, and
every meter of the release bin runs in the interpreter without a fault. Usage: test_screens_preview.py [tau-packs.bin ...] (default: the newest release zip)."""
import json, subprocess, sys, tempfile, zipfile
from pathlib import Path
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]; T = ROOT / "tools/screens"
# The one known fault in a capture: on the Pocket the white gear of the selected row (light) came out dark blue, a white fill after a copy that kept the copy's colour (B-1492, fixed in fw2/gfx/gfx.c).
FIXED = {"meters_light": ((304, 88, 314, 98), (0, 0, 41), (255, 255, 255))}      # box, colour in the capture, colour now
NAMES = ("menu", "meters_dark", "meters_light", "configure_bars", "nowplaying_text", "nowplaying_foot")
def release_bin(td):
    git = subprocess.run(["git", "-C", str(ROOT), "rev-parse", "--path-format=absolute", "--git-common-dir"], capture_output=True, text=True).stdout.strip()   # a worktree has no zips: use the main checkout's
    zips = [z for d in [ROOT] + ([Path(git).parent] if git else []) for z in sorted((d / "release").glob("alfatreze.TAU_[0-9]*.zip"), key=lambda p: [int(n) for n in p.name.split("_")[1].split(".")])][-1:]
    if not zips: return None
    p = Path(td) / "tau-packs.bin"; p.write_bytes(zipfile.ZipFile(zips[-1]).read("Assets/tau/alfatreze.TAU/tau-packs.bin")); return p
fails = subprocess.run([sys.executable, str(T / "build.py"), "--check"]).returncode
with tempfile.TemporaryDirectory() as td:
    bins = [Path(a) for a in sys.argv[1:]] or [release_bin(td)]
    if not bins[0]: print("SKIP: no release zip here; give a tau-packs.bin"); sys.exit(fails)
    r = subprocess.run(["node", str(T / "dump.mjs"), td] + [str(b) for b in bins], capture_output=True, text=True)
    if r.returncode: sys.exit(r.stderr)
    for n in NAMES:
        a = Image.frombytes("RGBA", (400, 360), (Path(td) / (n + ".rgba")).read_bytes()).convert("RGB").load(); b = Image.open(T / "fixtures" / (n + ".png")).convert("RGB").load(); seen = off = 0
        for y in range(360):
            for x in range(400):
                want = b[x, y]
                if n in FIXED:
                    (x0, y0, x1, y1), was, now = FIXED[n]
                    if x0 <= x <= x1 and y0 <= y <= y1 and want == was: want = now
                if want != (255, 0, 255): seen += 1; off += a[x, y] != want
        print("%-4s %-16s %6d pixels compared, %d differ" % ("ok" if not off else "FAIL", n, seen, off)); fails += off > 0
    for line in r.stdout.splitlines():
        j = json.loads(line)
        for m in j["rows"]:
            good = m["shown"] and not m["fault"] and not m["struck"]; fails += not good
            print("%-4s meter %s" % ("ok" if good else "FAIL", m["name"]))
sys.exit(1 if fails else 0)
