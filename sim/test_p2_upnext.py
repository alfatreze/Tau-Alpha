#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The temporary "Up next" list (docs/specs/features/playback/UPNEXT_QUEUE_SPEC.md): its rules with the play queue, and the library screen that fills and edits it (the real
fw2/transport/browser.c), driven by commands and key presses. Mutants of the rules must be caught."""
import subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import mutate, toolchain

fails = 0


def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ((" " + str(extra)[:300]) if (extra and not ok) else ""))
    if not ok: fails += 1


def build(d, bug):
    exe = d / f"h{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function", "-Wno-unknown-pragmas", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                                    "-o", str(exe), str(ROOT / "sim/p2_upnext_harness.c")], bug), env=toolchain.host_env(), capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    return exe


def run(exe, cmds):
    """-> one dict per command: cur, pos, up, ret, head, rows"""
    o = subprocess.run([str(exe)], input="\n".join(cmds) + "\n", capture_output=True, text=True)
    if o.returncode: return [{"cur": None, "pos": None, "up": None, "ret": None, "head": o.stderr[-300:], "rows": []}] * len(cmds)
    out, head, rows = [], "", []
    for ln in o.stdout.splitlines():
        if ln.startswith("H "): head, rows = ln[2:], []
        elif ln.startswith("R "): rows.append(ln[2:])
        else:
            a, b, c = ln[2:].split("|")
            cur, pos = a.split()
            out.append({"cur": int(cur), "pos": int(pos), "up": [int(x) for x in b.split()], "ret": int(c), "head": head, "rows": rows})
    return out


def results(exe):
    r = {}
    o = run(exe, ["start 2 0", "add 9 0", "add 7 0", "add 5 1", "add 6 1"])
    r["play next goes ahead of add to queue, in the order asked"] = o[-1]["up"] == [5, 6, 9, 7]
    o = run(exe, ["start 2 0", "add 9 0", "add 7 0", "next 1", "next 1", "next 1", "next 1"])
    r["Up next plays first, is consumed, then the queue goes on where it was"] = [x["cur"] for x in o[3:]] == [9, 7, 3, 4] and o[4]["pos"] == 2 and o[-1]["up"] == []
    o = run(exe, ["start 2 2", "add 9 0", "next 1", "next 0", "next 1"])
    r["repeat one repeats the current track; a skip moves to Up next, which then repeats"] = [x["cur"] for x in o[2:]] == [2, 9, 9]
    o = run(exe, ["start 11 1", "add 4 0", "next 1", "next 1"])
    r["repeat all wraps after Up next"] = [x["cur"] for x in o[2:]] == [4, 0]
    o = run(exe, ["start 11 0", "add 4 0", "next 1", "next 1"])
    r["Up next still plays at the end of the queue, which then ends"] = o[2]["cur"] == 4 and o[3]["ret"] == 0xFFFF
    o = run(exe, ["start 3 0", "add 9 0", "next 1", "prev", "next 1"])
    r["previous from an Up next track returns to the track before it"] = [x["cur"] for x in o[2:]] == [9, 3, 4]
    o = run(exe, ["start 3 0", "add 9 0", "add 1 0", "peek 0", "peek 1", "peek 2", "peek 3", "next 1", "peek 1", "peek 2"])
    r["what plays after this: Up next, then the queue"] = [o[i]["ret"] for i in (3, 4, 5, 6, 8, 9)] == [3, 9, 1, 4, 1, 4]
    o = run(exe, ["start 3 0", "add 9 0", "next 1", "shuffle", "restore", "next 1"])
    r["shuffle on and off while an Up next track plays keeps the queue's place"] = o[4]["pos"] == 3 and o[5]["cur"] == 4
    o = run(exe, ["add 1 0", "add 2 0", "add 3 0", "rm 1", "mv 1 0", "add 8 1"])
    r["remove and move; a moved list takes new play next entries at its head"] = o[3]["up"] == [1, 3] and o[4]["up"] == [3, 1] and o[5]["up"] == [8, 3, 1]
    o = run(exe, [f"add {i % 12} 0" for i in range(257)] + ["add 1 1"])
    r["256 entries, then refused"] = o[255]["ret"] == 1 and o[256]["ret"] == 0 and o[257]["ret"] == 0 and len(o[257]["up"]) == 256
    # the screen
    o = run(exe, ["enter", "key down 0", "key a 0", "key x 0", "key a 0"])
    r["X on an album opens the menu; Play next adds its tracks"] = o[3]["rows"] == ["PLAY NEXT", "ADD TO QUEUE"] and o[3]["head"] == "album 0" and o[4]["up"] == [0, 1, 2, 3] and o[4]["head"] == "ADDED 4 TRACKS"
    o = run(exe, ["enter", "key down 0", "key a 0", "key a 0", "key down 0", "key x 0", "key down 0", "key down 0", "key a 0", "key x 1"])
    r["a track's menu also has Favorite; Select+X toggles it without the menu"] = o[5]["rows"] == ["PLAY NEXT", "ADD TO QUEUE", "FAVORITE"] and o[8]["head"] == "FAVORITE" and o[8]["rows"][1].endswith(" *") and \
        o[9]["head"] == "REMOVED FROM FAVORITES" and not o[9]["rows"][1].endswith(" *")
    o = run(exe, ["start 0 0", "add 5 0", "add 6 0", "add 7 0", "enter", "key l 0", "key down 1", "key x 0", "key a 0"])
    r["the queue tab lists Up next and what follows"] = o[5]["head"] == "UP NEXT" and o[5]["rows"] == ["track 5", "track 6", "track 7", "THEN: track 1"]
    r["Select+Down moves a row, X removes it, A plays it and drops the ones before"] = o[6]["up"] == [6, 5, 7] and o[7]["up"] == [6, 7] and o[8]["cur"] == 7 and o[8]["up"] == [] and o[8]["ret"] == 1
    o = run(exe, ["start 0 0", "add 5 0", "enter", "key l 0", "key x 1", "key b 0"])
    r["Select+X clears the list; B goes back to the library"] = o[3]["up"] == [5] and o[4]["up"] == [] and o[4]["rows"][0].startswith("NOTHING QUEUED") and o[5]["rows"][0] == "ARTISTS"
    o = run(exe, ["enter", "key x 0"])
    r["X on a Home row does nothing"] = o[1]["rows"][0] == "ARTISTS"
    return r


with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    base = results(build(d, 0))
    for name, ok in base.items(): check(name, ok)
    for bug, name in ((1, "play next goes to the end"), (2, "the queue moves while Up next plays"), (3, "a removal keeps the play-next count")):
        check(f"mutant {bug} ({name}) is caught", not all(results(build(d, bug)).values()))
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
