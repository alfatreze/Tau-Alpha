#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Play statistics (docs/specs/features/playback/PLAY_STATISTICS_SPEC.md): the player's own code (fw2/transport/ustate.c, fw2/cores/stats_core.h) is driven by a scripted player and the file it
writes is read by the independent reader tools/user_state.py. Mutants of the counting rule must be caught."""
import struct, subprocess, sys, tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "sim")); sys.path.insert(0, str(ROOT / "tools"))
import mutate, toolchain, user_state as U

fails = 0
DAY = 20000


def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ((" " + str(extra)[:300]) if (extra and not ok) else ""))
    if not ok: fails += 1


def build(d, bug):
    exe = d / f"h{bug}"
    r = subprocess.run(mutate.argv(["cc", "-std=gnu11", "-O1", "-Wall", "-Wno-unused-function", "-Wno-unknown-pragmas", "-fsanitize=address,undefined", "-fno-sanitize-recover=undefined",
                                    "-o", str(exe), str(ROOT / "sim/p2_stats_harness.c")], bug), env=toolchain.host_env(), capture_output=True, text=True)
    if r.returncode: print(r.stderr[-1500:]); sys.exit(1)
    return exe


def run(exe, d, cmds):
    """-> (printed lines, parsed file, {track: (plays, day)}, listened seconds)"""
    f = d / "u.bin"
    o = subprocess.run([str(exe)], input="\n".join(cmds + [f"dump {f}"]) + "\n", capture_output=True, text=True)
    if o.returncode: return [o.stderr[-300:]], None, {}, -1
    p = U.parse(f.read_bytes())
    stat = p["sections"].get(b"STAT")
    if not stat: return o.stdout.splitlines(), p, {}, 0
    plays = {t: (stat[4 + 3 * t], struct.unpack_from("<H", stat, 5 + 3 * t)[0]) for t in range(U.TRACKS) if stat[4 + 3 * t]}
    return o.stdout.splitlines(), p, plays, struct.unpack_from("<I", stat)[0]


HEAD = ["lib 100 200", f"clock {DAY * 86400 + 60}"]


def results(exe, d):
    r = {}
    _o, p, plays, lis = run(exe, d, HEAD + ["play 7 29000"])
    r["a track left before 30 s is not counted and nothing is written"] = not plays and p["status"] == "none"
    _o, p, plays, lis = run(exe, d, HEAD + ["play 7 31000"])
    r["at 30 s it counts once, with today and the time heard"] = plays == {7: (1, DAY)} and 29 <= lis <= 31 and p["build"] == 0x1234
    _o, p, plays, lis = run(exe, d, HEAD + ["play 7 150000"])
    r["hearing on does not count it again"] = plays == {7: (1, DAY)} and p["seq"] == 1
    _o, _p, plays, _l = run(exe, d, ["lib 100 20", "play 3 9500"])
    r["a short track: not before half its length"] = not plays
    _o, _p, plays, _l = run(exe, d, ["lib 100 20", "play 3 11000"])
    r["a short track: counted at half; with no clock the day is 0"] = plays == {3: (1, 0)}
    _o, _p, plays, _l = run(exe, d, HEAD + ["play 7 10000", "seek 120", "go 10000"])
    r["seeking forward adds nothing"] = not plays
    _o, _p, plays, _l = run(exe, d, HEAD + ["play 7 20000", "pause 60000"])
    r["paused time is not listening"] = not plays
    _o, _p, plays, _l = run(exe, d, HEAD + ["play 7 20000", "pause 1000", "go 11000"])
    r["listening before and after a pause adds up"] = 7 in plays
    _o, _p, plays, _l = run(exe, d, HEAD + ["play 7 200000", "seek 0", "go 31000"])
    r["played again from the start (repeat one) counts again"] = plays.get(7, (0, 0))[0] == 2
    _o, _p, _plays, lis = run(exe, d, HEAD + ["play 7 100000", "pause 1000"])
    r["a pause writes the listened time so far"] = 98 <= lis <= 101
    o, _p, plays, lis = run(exe, d, HEAD + ["play 9 31000", "play 4 31000", "play 4 31000", "play 4 31000", "play 8 31000", "play 8 31000", "top 0", "totals"])
    r["plays accumulate; MOST PLAYED is by count"] = o[:1] == ["T 4 8 9"] and plays.get(4, (0, 0))[0] == 3 and len(o) > 1 and o[1].split()[1::2] == ["1", "3"]
    day2 = f"clock {(DAY + 1) * 86400}"
    o, _p, _plays, _l = run(exe, d, HEAD + ["play 4 31000", "play 4 31000", day2, "play 9 31000", "play 2 31000", "top 1"])
    r["RECENT is by the last day, then the count"] = o[0] == "T 2 9 4"
    o, _p, _plays, _l = run(exe, d, ["lib 100 200"] + [f"play {i} 31000" for i in range(60)] + ["top 0"])
    r["a list is at most 50 long, equal counts in library order"] = o[0] == "T " + " ".join(str(i) for i in range(50))
    return r


with tempfile.TemporaryDirectory() as td:
    d = Path(td)
    for name, ok in results(build(d, 0), d).items(): check(name, ok)
    for bug, name in ((1, "half a short track is not enough"), (2, "paused time counts"), (3, "a replay is never counted")):
        check(f"mutant {bug} ({name}) is caught", not all(results(build(d, bug), d).values()))
print("FAILED" if fails else "PASSED", fails)
sys.exit(1 if fails else 0)
