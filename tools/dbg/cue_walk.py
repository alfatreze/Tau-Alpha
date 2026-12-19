#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Cue album proof over JTAG (docs/specs/features/library/CUE_POCKET_TEST_PLAN.md, C4-C6): one session walks an album that is playing: the first track, Next to each following track,
Previous (a short Left) back to the first, then one long scrub. Every step reads the now-playing words (rate, length, position) and the error counters; the scorer compares them with what the test media
builder promises (`work/cue_test_media/expected.json`: the start of each cue track in samples).

What it proves: each cue track opens at its own start (position within a few seconds of 0) with its own length (the segment, not the whole image), Next and Previous move one track,
the counters stay clean across the boundaries (hard counters FAIL, resyncs WARN as in the coverage walk), and a long scrub lands in a valid track at a valid position.
What it cannot prove: that the audio is the right audio (the ear and the loopback do that), and the exact landing of a scrub (it is checked for validity, not for the second).

  python3 tools/dbg/cue_walk.py --elf work/diagnostics/player2/fw2.elf --album "CUE A External Image"      (the album is PAUSED on its first track: the session presses A itself)
"""
import argparse, json, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(Path(__file__).resolve().parent))
import mera_gates as MG
import coverage_walk as CW

LENGTH_TOL_S = 1.0                         # a cue track's length: the sheet's own times, to the frame (MP3 26 ms, FLAC exact); one second is generous
START_MAX_S = 6.0                          # a track opened by Next, read 2-4 s later, is within this of its start
RATE = 44100                               # the test media is 44.1 kHz
SCRUB_HOLD_MS = 2500


def lengths_from_expected(exp):
    """-> [seconds or None] of each cue track, from the builder's start list (samples): the next start minus this one; the last track (unless `total`, the image length, is given) and the last
    track of each file of a multi-file sheet have no end in the list and are None (their length is not checked, their start is)"""
    s, tot = exp["starts"], exp.get("total")
    out = []
    for i in range(len(s)):
        end = s[i + 1] if i + 1 < len(s) and s[i + 1] > s[i] else (tot if i + 1 == len(s) else None)
        out.append(round((end - s[i]) / RATE, 2) if end is not None else None)
    return out


def album_plan(a, n):
    """the session for an album of n tracks that is paused on its first track"""
    p = MG.new_plan("cuewalk", a)
    p.begin(f"cue album walk, {n} tracks")
    p.mark("play: the album waits paused on its first track (a session needs about 30 s to start, a cue track of 30 s would be over)")
    p.press(["a"]); p.sleep(1200)
    p.mark("restart the first track")
    p.press(["left"], 4600); p.sleep(1500)
    p.cap("NPS", 0.5, 1.0); p.cap("ERR", 0.5, 1.0)
    for k in range(1, n):
        p.mark(f"Next to track {k + 1}")
        p.press(["right"], 120, 400); p.sleep(1500); p.cap("NPS", 0.5, 1.0)
    for k in range(n - 1, 0, -1):
        p.mark(f"Previous to track {k}")
        p.sleep(1500); p.press(["left"], 120, 400); p.sleep(1500); p.cap("NPS", 0.5, 1.0)       # a short Left is always Previous (MPA_PREV); B restarts
    p.mark("long scrub forward from track 1")
    p.press(["right"], SCRUB_HOLD_MS); p.sleep(1500); p.cap("NPS", 0.5, 1.0)
    p.cap("ERR", 0.5, 1.0); p.cap("SEEK", 0.5, 1.5)
    p.end()
    return p


def _nps(cap):
    r, t, pos = CW._num(cap, "np.rate"), CW._num(cap, "np.total"), CW._num(cap, "np.pos")
    return (r, round(t / r, 2) if r and t else None, round(pos / r, 2) if r and pos is not None else None)


def score_album(text, lengths):
    """-> dict(status, why [str], rows [(step, expected_s, total_s, pos_s, ok, note)]); the order of the NPS captures is the order of album_plan"""
    n = len(lengths)
    base = CW.score_track(text, {})                       # hard counters and resyncs, no plan to compare with
    out = {"status": base["status"], "why": list(base["why"]), "rows": []}
    if base["status"] == "FAIL" and any(w.startswith(("no readings", "aborted", "no NPS")) for w in base["why"]):
        return out
    caps = MG.build_caps(MG.attach_gates(MG.parse_log(text)))
    nps = [_nps(c) for c in caps.values() if c["group"] == "NPS"]
    want = 1 + (n - 1) + (n - 1) + 1
    if len(nps) < want:
        out["status"] = "FAIL"; out["why"].append(f"only {len(nps)} of {want} now-playing readings")
        return out
    steps = [("start track 1", 0)] + [(f"Next to track {k + 1}", k) for k in range(1, n)] + [(f"Previous to track {k}", k - 1) for k in range(n - 1, 0, -1)]
    bad = []
    for (label, idx), (r, total, pos) in zip(steps, nps):
        ok, note = True, ""
        if r is None or total is None or pos is None:
            ok, note = False, "no reading"
        else:
            if lengths[idx] is not None and abs(total - lengths[idx]) > LENGTH_TOL_S:
                ok, note = False, f"length {total} s, the sheet says {lengths[idx]} s"
            if pos > START_MAX_S:
                ok = False; note = (note + "; " if note else "") + f"position {pos} s: did not open at its own start"
        out["rows"].append((label, lengths[idx], total, pos, ok, note))
        if not ok:
            bad.append(f"{label}: {note}")
    r, total, pos = nps[want - 1]
    ok = r is not None and total is not None and pos is not None and (any(l is None for l in lengths) or any(abs(total - l) <= LENGTH_TOL_S for l in lengths)) and pos < total
    out["rows"].append(("long scrub from track 1", None, total, pos, ok, "" if ok else "the scrub did not land in a valid track or position"))
    if not ok:
        bad.append("long scrub: landed outside every track of the sheet or past its end")
    if bad:
        out["status"] = "FAIL"; out["why"] = bad + out["why"]
    return out


def table(album, res):
    lines = [f"# Cue album walk: {album}", "", f"Result: **{res['status']}** {'; '.join(res['why'])}", "",
             "| Step | Sheet length s | Pocket length s | Position s | OK | Note |", "|---|---|---|---|---|---|"]
    for label, exp, total, pos, ok, note in res["rows"]:
        lines.append(f"| {label} | {exp if exp is not None else '-'} | {total if total is not None else '?'} | {pos if pos is not None else '?'} | {'yes' if ok else 'NO'} | {note} |")
    return "\n".join(lines) + "\n"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--elf", required=True); ap.add_argument("--album", required=True)
    ap.add_argument("--expected", default=str(ROOT / "work/cue_test_media/expected.json"))
    ap.add_argument("--header", default=str(ROOT / "fw2/transport/mp3play.h"))
    a = ap.parse_args()
    exp = json.loads(Path(a.expected).read_text())[a.album]
    lengths = lengths_from_expected(exp)
    args = type("A", (), {"elf": a.elf, "header": a.header})
    text = MG.execute(album_plan(args, len(lengths)), False)
    res = score_album(text, lengths)
    md = table(a.album, res)
    out = ROOT / "work/gates"; out.mkdir(parents=True, exist_ok=True)
    f = out / f"cue_{a.album.split()[1]}_{time.strftime('%Y%m%dT%H%M%SZ', time.gmtime())}.md"
    f.write_text(md)
    print(md); print("report:", f)
    return 0 if res["status"] != "FAIL" else 1


if __name__ == "__main__":
    sys.exit(main())
