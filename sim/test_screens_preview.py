#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The exact screen preview (tools/screens). On main it is compared pixel by pixel with real captures; 0.9 changed the menus and the colours of every one of those, and there are no captures of 0.9 yet, so here only
pictures found in tools/screens/fixtures are compared (none so far). What is always checked: the background of every built-in theme is whole in both modes, and the committed module is current with the firmware sources, and
every meter of the release bin runs in the interpreter without a fault. Usage: test_screens_preview.py [tau-packs.bin ...] (default: the newest release zip)."""
import json, subprocess, sys, tempfile, zipfile
from pathlib import Path
from PIL import Image
ROOT = Path(__file__).resolve().parents[1]; T = ROOT / "tools/screens"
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
        if not (T / "fixtures" / (n + ".png")).exists(): continue
        a = Image.frombytes("RGBA", (400, 360), (Path(td) / (n + ".rgba")).read_bytes()).convert("RGB").load(); b = Image.open(T / "fixtures" / (n + ".png")).convert("RGB").load(); seen = off = 0
        for y in range(360):
            for x in range(400):
                if b[x, y] != (255, 0, 255): seen += 1; off += a[x, y] != b[x, y]
        print("%-4s %-16s %6d pixels compared, %d differ" % ("ok" if not off else "FAIL", n, seen, off)); fails += off > 0
    for line in r.stdout.splitlines():
        j = json.loads(line)
        if "themes" in j:
            print("%-4s background of %d themes, dark and light" % ("FAIL" if j["broken"] else "ok", j["themes"]), *j["broken"]); fails += len(j["broken"]); continue
        for m in j["rows"]:
            good = m["shown"] and not m["fault"] and not m["struck"]; fails += not good
            print("%-4s meter %s" % ("ok" if good else "FAIL", m["name"]))
sys.exit(1 if fails else 0)
