#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""The coverage test (docs/specs/features/build-release/COVERAGE_TEST.md) without a Pocket: the generated media, the plan and the walk's scoring.

1. tools/make_coverage_media.py writes every format it promises and the library builder reads each as the intended codec, rate, channels and bit depth.
2. tools/coverage_plan.py builds a playlist and a manifest from an index (deterministic, no duplicate paths, real tracks picked by category).
3. tools/dbg/coverage_walk.py: the session plan has the six captures, the three seeks and the landing; the scorer passes a clean track and fails or warns on every
   rule it claims (hard counters, rate and length against the plan, an aborted session, a steady under-run, resyncs as WARN); the report summarises.
The scorer is run against a mutant of itself for the two rules that matter most."""
import json, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/dbg")); sys.path.insert(0, str(ROOT / "tools"))
import coverage_walk as CW
import coverage_plan as CP
import make_coverage_media as MM
import tau_library as L
import mera_gates as MG

fails = 0
def check(ok, what):
    global fails
    if not ok: fails += 1
    print(("ok   " if ok else "FAIL ") + what)


# ---------------------------------------------------------------- 1 the generated media
have_tools = all(subprocess.run(["which", t], capture_output=True).returncode == 0 for t in ("ffmpeg", "lame"))
tmp = tempfile.mkdtemp()
index = None
if have_tools:
    man = MM.build(tmp, 3)
    check(len(man) == 17 and len({m["path"] for m in man}) == 17, "the album has 17 tracks with distinct names")
    check({m["rate"] for m in man if m["codec"] == 1} >= {8000, 11025, 16000, 22050, 24000, 32000, 44100, 48000}, "MP3 is generated at every rate from 8 to 48 kHz")
    ent, pls, warns = L.scan(Path(tmp) / "Assets/tau/common")
    index = L.build_index(ent, pls, warns)
    ix = L.parse(index)
    by = {L.track_path(ix, i).split("/")[-1]: ix.details[i] for i in range(len(ix.tracks))}
    ok = not warns
    for m in man:
        d = by.get(Path(m["path"]).name)
        if not d or d["codec"] != m["codec"] or d["rate"] != m["rate"] or d["ch"] != m["ch"] or (m["codec"] == 2 and d["bits"] != m["bits"]):
            ok = False; print("   mismatch:", m["path"], d)
    check(ok, "the library builder reads each file as the codec, rate, channels and bit depth meant (no warnings)")
    kinds = {(m["codec"], m["bits"]) for m in man}
    check((2, 24) in kinds and (2, 16) in kinds and (1, 0) in kinds, "FLAC 16 and 24 bit and MP3 are all there")
    check(any(m["rate"] == 48000 for m in man if m["codec"] == 2) and any(m["rate"] == 48000 for m in man if m["codec"] == 1), "48 kHz in FLAC and in MP3")
    man2 = MM.build(tempfile.mkdtemp(), 3)
    check(man == man2, "the manifest is deterministic")
else:
    print("skip: ffmpeg and lame are needed for the media checks")
    man = [{"path": "TAU Coverage/x.flac", "codec": 2, "rate": 44100, "ch": 2, "bits": 16, "length_s": 70, "kind": "plain", "note": "x"}]

# ---------------------------------------------------------------- 2 the plan
if index:
    ix = L.parse(index)
    ents = CP.playlist_plan(ix, man)
    check(ents[:len(man)] == man, "the generated album comes first, in order")
    out = Path(tempfile.mkdtemp())
    CP.write_playlist(ents + ents[:2], out / CP.PLAYLIST_NAME)
    lines = (out / CP.PLAYLIST_NAME).read_text().splitlines()
    check(len(lines) == len(set(lines)) and lines[0] == man[0]["path"], "the playlist has no duplicate path and starts with the first track")
    check(CP.pick_real(ix) == CP.pick_real(ix), "the real-track picks are deterministic")
    e = CP.entry(ix, 0, "n")
    check({"path", "codec", "rate", "ch", "bits", "length_s", "kind", "note"} <= set(e), "an entry carries what the walk compares")

# ---------------------------------------------------------------- 3 the walk
class A:                                   # what a plan needs: the ELF and the header
    elf = str(ROOT / "work/diagnostics/player2/fw2.elf"); header = str(ROOT / "fw2/transport/mp3play.h")

RATE = 44100
def slot(v, seen=True, count=1): return ((count & 0xFFFF) << 36) | ((0xF if seen else 0) << 32) | (v & 0xFFFFFFFF)
def probe(vals): return sum(slot(v) << (52 * i) for i, v in enumerate(vals))
def port(cycles, slots=0, busy=0, under=0): return (under << 96) | (slots << 80) | (busy << 48) | (cycles << 16)

def caps(gate, n, group, v1, v2, t, secs=2.0, under=0, slots=(100, 400)):
    cid = f"{gate}.{n:03d}.{group}"
    cyc = int(secs * 66_666_667)
    return [f"CLR {t} {cid}", f"PORT {t} {cid}.pre 0", f"WATCH {t + 1000} {cid} 1 {probe(v1)}", f"PORT {t + 1000} {cid}.1 {port(0, slots[0])}",
            f"WATCH {t + 1000 + int(secs * 1000)} {cid} 2 {probe(v2)}", f"PORT {t + 1000 + int(secs * 1000)} {cid}.2 {port(cyc, slots[1], busy=cyc // 5, under=under)}"]

def track_log(rate=RATE, total_s=70, errors=(0, 0), resyncs=(0, 0), acct=0, seek_fail=0, under=0, abort=False, gate="cov00", end=None):
    """NPS, ERR (start), TRKDEC, ERR and SEEK (after the seeks), ACC: the order of coverage_walk.track_plan; ERR = stalls, acct_bad, errors, resyncs; SEEK = seeks, seek_fail, seek_ign, errors"""
    t0 = 2_000_000
    out = [f"MARK {t0} gate:{gate}:begin x"]
    out += caps(gate, 1, "NPS", [5, 1000, total_s * rate, rate], [5, 1000 + rate, total_s * rate, rate], t0 + 10)
    out += caps(gate, 2, "ERR", [0, 0, 0, resyncs[0]], [0, 0, errors[0], resyncs[0]], t0 + 6000)
    out += caps(gate, 3, "TRKDEC", [2000, 2000 * 5000, rate, total_s * rate], [2400, 2400 * 5000, rate, total_s * rate], t0 + 12000, secs=5.0, under=under)
    out += caps(gate, 4, "ERR", [0, 0, 0, resyncs[0]], [0, acct, errors[1], resyncs[1]], t0 + 30000)
    out += caps(gate, 5, "SEEK", [0, 0, 0, 0], [3, seek_fail, 0, 0], t0 + 40000)
    out += caps(gate, 6, "ACC", [0, 0, 0, 0], [acct, 0, 1, 3], t0 + 50000)
    if end:                                 # (rate, length_s) of the track playing when the session ended
        out += caps(gate, 7, "NPS", [5, 1000, end[1] * end[0], end[0]], [5, 1000 + end[0], end[1] * end[0], end[0]], t0 + 62000)
    if abort:
        out.append(f"ABORT {t0 + 60000} no debug port answer")
    out.append(f"MARK {t0 + 70000} gate:{gate}:end")
    return "\n".join(out) + "\n"

ENT = {"path": "TAU Coverage/01.flac", "codec": 2, "rate": RATE, "ch": 2, "bits": 16, "length_s": 70, "kind": "plain", "note": "x"}

if Path(A.elf).exists():                    # the plan resolves firmware symbols through the ELF (nm): only where a Diagnostic build exists
    p = CW.track_plan(A, 3, dict(ENT, length_s=300))
    txt = "\n".join(p.lines)
    check(txt.count("cap_arm") == 7 and txt.count("land") >= 1 and txt.count("fast_press") + txt.count("press") >= 3, "the session arms seven captures (the last reads the track after the boundary), presses three seeks and lands near the end")
    check("cov03" in txt, "the session is named after its track")
else:
    print("note: no Diagnostic ELF built here, the session plan was not exercised")

s = CW.score_track(track_log(), ENT)
check(s["status"] == "PASS" and s["rate"] == RATE and s["total_s"] == 70.0, f"a clean track passes and reports its rate and length ({s['status']} {s['why']})")
s = CW.score_track(track_log(rate=48000), ENT)
check(s["status"] == "FAIL" and any("expects" in w for w in s["why"]), "a rate the plan does not expect fails")
s = CW.score_track(track_log(total_s=100), ENT)
check(s["status"] == "FAIL" and any("length" in w for w in s["why"]), "a length the plan does not expect fails")
s = CW.score_track(track_log(total_s=100), dict(ENT, length_s=0))
check(s["status"] == "PASS", "an unknown planned length (0) is not compared")
s = CW.score_track(track_log(errors=(0, 3)), ENT)
check(s["status"] == "FAIL" and any("errors" in w for w in s["why"]), "decoder errors after the seeks fail the track")
s = CW.score_track(track_log(seek_fail=1), ENT)
check(s["status"] == "FAIL" and any("seek_fail" in w or "seek" in w for w in s["why"]), "a failed seek fails the track")
s = CW.score_track(track_log(resyncs=(0, 4)), ENT)
check(s["status"] == "WARN" and s["resyncs"] == {"start": 0, "seeks": 4}, f"resyncs after the seeks are a WARN with when they happened ({s['status']} {s['why']} {s['resyncs']})")
s = CW.score_track(track_log(abort=True), ENT)
check(s["status"] == "FAIL" and any("aborted" in w for w in s["why"]), "an aborted session fails")
s = CW.score_track(track_log(under=4), ENT)
check(s["status"] == "FAIL" and any("under-run" in w for w in s["why"]), "a steady-state under-run fails")
s = CW.score_track("", ENT)
check(s["status"] == "FAIL", "an empty log fails (no NPS capture)")

rows = [(0, ENT, CW.score_track(track_log(), ENT)), (1, dict(ENT, path="b.mp3"), CW.score_track(track_log(errors=(0, 2)), ENT)),
        (2, dict(ENT, path="c.mp3"), CW.score_track(track_log(resyncs=(0, 1)), ENT))]
st, why = CW.summarise(rows)
check(st == "FAIL" and "3 tracks: 1 PASS, 1 WARN (resyncs), 1 FAIL" in why[0] and any("b.mp3" in w for w in why[1:]), "the summary counts PASS, WARN and FAIL and names the failing track")
check(CW.summarise(rows[:1] + rows[2:])[0] == "PASS", "WARN alone does not fail the gate")
tb = CW.table(rows)
check(tb.count("\n") == 5 and "b.mp3" in tb, "the report table has a row per track")

# a session whose watch reads zero measured nothing: never a PASS
zero = track_log(rate=0, total_s=0)
sz = CW.score_track(zero, ENT)
check(sz["status"] == "FAIL" and any("no readings" in w for w in sz["why"]), f"a log with zero player readings is a FAIL, not a PASS ({sz['status']} {sz['why']})")

# the walk stops after two sessions in a row with no player readings
if Path(A.elf).exists():
    ents5 = [dict(ENT, path=f"t{i}.flac") for i in range(5)]
    calls2 = []
    orig2 = CW.MG.execute
    CW.MG.execute = lambda p, dry: (calls2.append(1), track_log(rate=0, total_s=0))[1]
    try:
        st, why, logs, tab = CW.run_walk(A, ents5)
    finally:
        CW.MG.execute = orig2
    check(len(calls2) == CW.LOST_STOP and st == "FAIL" and any("stopped after" in w and "walk playlist" in w for w in why), f"the walk stops after {CW.LOST_STOP} sessions without readings ({len(calls2)} ran, {why[-1][:60]})")

# alignment: the walk began late in the previous track, so a session lands in a later planned track
E48 = dict(ENT, path="b.flac", rate=48000); E32 = dict(ENT, path="c.flac", rate=32000)
ents3 = [ENT, E48, E32]
j, sc = CW.align(ents3, 0, track_log(rate=RATE))
check(j == 0 and sc["status"] == "PASS" and not sc.get("note"), "a session in the planned track is scored against it")
j, sc = CW.align(ents3, 0, track_log(rate=48000))
check(j == 1 and sc["status"] == "PASS" and "re-synced" in sc["note"] and "1-1" in sc["note"], f"a session one track ahead is matched to it with a note ({j} {sc.get('note')})")
j, sc = CW.align(ents3, 0, track_log(rate=32000))
check(j == 2 and "1-2" in sc["note"], "a session two tracks ahead is matched too")
j, sc = CW.align(ents3, 0, track_log(rate=22050))
check(j == 0 and sc["status"] == "FAIL" and "out of step" in sc["note"], "a session that fits none of the next few stays a FAIL with the advice to restart the playlist")
j, sc = CW.align(ents3, 1, track_log(rate=RATE))
check(j == 1 and sc["status"] == "FAIL" and "out of step" in sc["note"], "alignment only looks forward, never back")

# the end state, fits and the Next step
check(CW.end_state(track_log()) == (None, None), "a log without the closing capture has no end state")
check(CW.end_state(track_log(end=(48000, 70))) == (48000, 70.0), "the closing capture gives the rate and length of the track after the boundary")
check(CW.fits(ENT, RATE, 70.0) and not CW.fits(ENT, 48000, 70.0) and not CW.fits(ENT, RATE, 90.0), "fits compares rate and length")
check(not CW.fits(dict(ENT, rate=None, length_s=0), RATE, 70.0), "an entry of unknown format fits nothing")
j, sc = CW.align([ENT, dict(ENT, rate=None, length_s=0), E48], 0, track_log(rate=48000))
check(j == 2, "alignment skips an unknown-format entry in the forward search")
calls = []
class FakePlan:
    lines = []; est_s = 0
    def begin(self, t): pass
    def press(self, *a): calls.append(a)
    def sleep(self, ms): pass
    def end(self): pass
orig = (CW.MG.new_plan, CW.MG.execute)
CW.MG.new_plan = lambda name, a: FakePlan(); CW.MG.execute = lambda p, dry: ""
try:
    note = CW.step_to_next(A, [ENT, E48], 0, track_log(end=(RATE, 70)))
    check(note and "stepped with Next" in note and calls == [(["right"], 120, 400)], "still in the same track after the boundary: one Next press")
    calls.clear()
    check(CW.step_to_next(A, [ENT, E48], 0, track_log(end=(48000, 70))) is None and not calls, "already in the next track: no press")
    check(CW.step_to_next(A, [ENT, E48], 0, track_log()) is None and not calls, "no end state (old log): no press")
    check(CW.step_to_next(A, [ENT, dict(ENT, rate=None, length_s=0)], 0, track_log(end=(RATE, 70))) is not None, "next entry of unknown format and still in the same track: press Next")
finally:
    CW.MG.new_plan, CW.MG.execute = orig

# a track of 40 s or less gets the micro session: no seeks, much shorter
if Path(A.elf).exists():
    mic = CW.track_plan(A, 0, dict(ENT, length_s=30)); sh = CW.track_plan(A, 0, dict(ENT, length_s=70))
    check(not any(l.startswith("fast_press") for l in mic.lines) and mic.est_s < sh.est_s - 20, f"a 30 s track gets a session without seeks ({mic.est_s:.0f} s against {sh.est_s:.0f} s)")
    check(sum(1 for l in mic.lines if l.startswith("cap_arm")) == 5, "the micro session arms NPS, ERR, TRKDEC, ACC and the closing NPS")
    sc = CW.score_track(track_log(), dict(ENT, length_s=70))
    check(sc["status"] == "PASS", "the scorer still reads a log of the full shape")

# a short track gets the compact session (one seek, a shorter plan); a long one the full session
if Path(A.elf).exists():
    short = CW.track_plan(A, 0, dict(ENT, length_s=70)); full = CW.track_plan(A, 0, dict(ENT, length_s=300))
    check(sum(1 for l in short.lines if l.startswith("fast_press")) == 1 and sum(1 for l in full.lines if l.startswith("fast_press")) == 3, "a 70 s track gets one seek, a 300 s track three")
    check(short.est_s < full.est_s - 15, f"the compact session is shorter than the full one ({short.est_s:.0f} s against {full.est_s:.0f} s estimated; the estimates run about 40 % over the real time)")
    check(sum(1 for l in short.lines if l.startswith("cap_arm")) == sum(1 for l in full.lines if l.startswith("cap_arm")), "both plans arm the same captures (the scorer reads either)")

# the first session restarts the track it is in; the others do not
if Path(A.elf).exists():
    t0 = "\n".join(CW.track_plan(A, 0, ENT, restart=True).lines); t1 = "\n".join(CW.track_plan(A, 1, ENT).lines)
    check(t0.count("fast_press") == t1.count("fast_press") + 1, "the first session has one more press (the long left hold) than the others")

# the manifest loader refuses a file that is not a manifest
bad = Path(tempfile.mkdtemp()) / "m.json"; bad.write_text("[]")
try: CW.load_manifest(bad); check(False, "an empty manifest is refused")
except SystemExit: check(True, "an empty manifest is refused")

# ---------------------------------------------------------------- mutants of the scorer
SRC = (ROOT / "tools/dbg/coverage_walk.py").read_text()
def mutant(a, b):
    assert a in SRC, a
    ns = {"__name__": "coverage_walk_mut", "__file__": str(ROOT / "tools/dbg/coverage_walk.py")}
    exec(compile(SRC.replace(a, b), "coverage_walk_mut", "exec"), ns)
    return ns
m = mutant('if entry.get("rate") and rate and rate != entry["rate"]:', 'if False:')
check(m["score_track"](track_log(rate=48000), ENT)["status"] == "PASS", "mutant caught: the rate rule removed (a wrong format would pass)")
m = mutant('if an["hard"] and f in NON_RESYNC_HARD:', 'if False:')
check(m["score_track"](track_log(errors=(0, 3)), ENT)["status"] == "PASS", "mutant caught: the hard-counter rule removed (decoder errors would pass)")

print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
