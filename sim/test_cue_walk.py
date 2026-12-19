#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/dbg/cue_walk.py without a Pocket: the track lengths from the test-media list, the session plan and the scorer on synthetic logs.

A clean walk passes; a wrong length, a track that did not open at its start, a scrub that lands nowhere, a hard counter and a log with no readings each fail; resyncs only warn.
The scorer is also run against mutants of itself for the length check and the start check."""
import re, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/dbg")); sys.path.insert(0, str(ROOT / "tools"))
import cue_walk as CWK
import mera_gates as MG

fails = 0
def check(ok, what):
    global fails
    if not ok: fails += 1
    print(("ok   " if ok else "FAIL ") + what)

RATE = 44100
def slot(v, seen=True, count=1): return ((count & 0xFFFF) << 36) | ((0xF if seen else 0) << 32) | (v & 0xFFFFFFFF)
def probe(vals): return sum(slot(v) << (52 * i) for i, v in enumerate(vals))
def port(cycles, slots=0, busy=0, under=0): return (under << 96) | (slots << 80) | (busy << 48) | (cycles << 16)
def caps(gate, n, group, v1, v2, t, secs=1.0, under=0, slots=(100, 400)):
    cid = f"{gate}.{n:03d}.{group}"
    cyc = int(secs * 66_666_667)
    return [f"CLR {t} {cid}", f"PORT {t} {cid}.pre 0", f"WATCH {t + 1000} {cid} 1 {probe(v1)}", f"PORT {t + 1000} {cid}.1 {port(0, slots[0])}",
            f"WATCH {t + 1000 + int(secs * 1000)} {cid} 2 {probe(v2)}", f"PORT {t + 1000 + int(secs * 1000)} {cid}.2 {port(cyc, slots[1], busy=cyc // 5, under=under)}"]

EXP = {"starts": [0, 1323000, 2822400, 4057200]}              # CUE I: 30 s, 34 s, 28 s, last unknown
LEN = CWK.lengths_from_expected(EXP)
check(LEN == [30.0, 34.0, 28.0, None], f"track lengths come from the start list, the last is unknown ({LEN})")
check(CWK.lengths_from_expected({"starts": [0, 1323000], "total": 2646000}) == [30.0, 30.0], "with an image length the last track has a length")
check(CWK.lengths_from_expected({"starts": [0, 100000, 0, 200000]}) == [round(100000 / RATE, 2), None, round(200000 / RATE, 2), None], "a multi-file sheet: the last track of each file is unknown")

def walk_log(lengths=LEN, pos_s=3, scrub=(RATE, 12, 2), errors=0, acct=0, resyncs=0, rate=RATE, override=None, readings=True):
    """the order of cue_walk.album_plan: NPS, ERR, n-1 NPS (Next), n-1 NPS (Previous), NPS (scrub), ERR, SEEK"""
    n = len(lengths)
    t = 3_000_000
    out = [f"MARK {t} gate:cuewalk:begin x"]
    seq = [0] + list(range(1, n)) + list(range(n - 2, -1, -1))
    k = 1
    def nps(idx):
        nonlocal k, t
        L = lengths[idx] if lengths[idx] is not None else 20
        tot, pos = (int(L * rate) if readings else 0), (int(pos_s * rate) if readings else 0)
        r = rate if readings else 0
        out.extend(caps("cuewalk", k, "NPS", [5, pos, tot, r], [5, pos + rate, tot, r], t)); k += 1; t += 5000
    nps(seq[0])
    out.extend(caps("cuewalk", k, "ERR", [0, 0, 0, 0], [0, acct, errors, resyncs], t)); k += 1; t += 5000
    for idx in seq[1:]:
        nps(idx)
    sr, st, sp = scrub
    out.extend(caps("cuewalk", k, "NPS", [5, sp * sr, st * sr, sr], [5, sp * sr + sr, st * sr, sr], t)); k += 1; t += 5000
    out.extend(caps("cuewalk", k, "ERR", [0, 0, 0, 0], [0, acct, errors, resyncs], t)); k += 1; t += 5000
    out.extend(caps("cuewalk", k, "SEEK", [0, 0, 0, 0], [3, 0, 0, 0], t))
    out.append(f"MARK {t + 9000} gate:cuewalk:end")
    return "\n".join(out) + "\n"

r = CWK.score_album(walk_log(scrub=(RATE, 34, 2)), LEN)
check(r["status"] == "PASS" and len(r["rows"]) == 8, f"a clean walk of four tracks passes with 8 steps ({r['status']} {r['why']})")
r = CWK.score_album(walk_log(lengths=[30.0, 35.5, 28.0, None], scrub=(RATE, 34, 2)), LEN)
check(r["status"] == "FAIL" and any("sheet says" in w for w in r["why"]), "a track of the wrong length fails")
r = CWK.score_album(walk_log(pos_s=20, scrub=(RATE, 34, 2)), LEN)
check(r["status"] == "FAIL" and any("own start" in w for w in r["why"]), "a track that did not open at its start fails")
FULL = [30.0, 34.0, 28.0, 25.0]
r = CWK.score_album(walk_log(lengths=FULL, scrub=(RATE, 99, 2)), FULL)
check(r["status"] == "FAIL" and any("scrub" in w for w in r["why"]), "a scrub that lands in no track of a fully known sheet fails")
r = CWK.score_album(walk_log(scrub=(RATE, 34, 40)), LEN)
check(r["status"] == "FAIL", "a scrub past the end of its track fails")
r = CWK.score_album(walk_log(scrub=(RATE, 34, 2), errors=3), LEN)
check(r["status"] == "FAIL", "a hard counter that moves fails")
r = CWK.score_album(walk_log(scrub=(RATE, 34, 2), resyncs=4), LEN)
check(r["status"] == "WARN", f"resyncs only warn ({r['status']} {r['why']})")
r = CWK.score_album(walk_log(readings=False), LEN)
check(r["status"] == "FAIL" and any("no readings" in w for w in r["why"]), "a log with no player readings fails")
r = CWK.score_album("MARK 1 gate:cuewalk:begin x\n", LEN)
check(r["status"] == "FAIL", "a log with no captures fails")

class A: elf = str(ROOT / "work/diagnostics/player2/fw2.elf"); header = str(ROOT / "fw2/transport/mp3play.h")
if Path(A.elf).exists():
    txt = "\n".join(CWK.album_plan(A, 4).lines)
    check(txt.count("cap_arm") == 11, f"the plan arms 11 captures for 4 tracks ({txt.count('cap_arm')})")
    check(txt.count("fast_press") == 1 + 1 + 3 + 3 + 1, "the plan presses play, restart, 3 Next, 3 Previous (one Left each) and the scrub")
else:
    print("note: no Diagnostic ELF here, the plan was not exercised")

SRC = (ROOT / "tools/dbg/cue_walk.py").read_text()
MUT = [("length check removed", "if lengths[idx] is not None and abs(total - lengths[idx]) > LENGTH_TOL_S:", "if False:"),
       ("start check removed", "if pos > START_MAX_S:", "if False:")]
for name, old, new in MUT:
    assert SRC.count(old) == 1, name
    ns = {"__name__": "mutant", "__file__": str(ROOT / "tools/dbg/cue_walk.py")}
    exec(compile(SRC.replace(old, new), "cue_walk_mutant", "exec"), ns)
    bad = ns["score_album"](walk_log(lengths=[30.0, 35.5, 28.0, None], scrub=(RATE, 34, 2)), LEN)["status"] == "PASS" if "length" in name else (
        ns["score_album"](walk_log(pos_s=20, scrub=(RATE, 34, 2)), LEN)["status"] == "PASS")
    check(bad, f"mutant caught: {name}")

print("FAILED" if fails else "PASSED")
sys.exit(1 if fails else 0)
