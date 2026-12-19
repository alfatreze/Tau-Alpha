#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Coverage walk (release suite gate R12): play a whole playlist of every format the player supports and score every track.

The Pocket plays the coverage playlist (tools/coverage_plan.py: the generated TAU Coverage album plus real tracks of the card's library) from its first
track. One session per track, driven over the JTAG debug port exactly like the other gates: identify the track (np.rate, np.total against the plan), read
the counters at the start, measure the decode share, seek inside the track (+5 s, -5 s, +15 s), read the counters again, land 14 s before the end and watch
the natural boundary into the next track (the next session starts in it). No menu is touched, so a walk cannot leave a setting changed.

A track FAILS on a hard counter that moves (errors, acct_bad, seek_fail, poly, governor, degrade), a steady-state under-run, or when the Pocket reports a rate
or length the plan does not expect (the walk is out of step with the playlist). Decoder resyncs are reported as WARN with when they happened (at the start, after
the seeks, at the landing): on a clean file they are a finding, not yet a defect (B-1368 R02). A walk of the 26-track playlist takes about 45 minutes.

  release_suite.py run --elf ELF --gates R12 --coverage work/coverage_plan/coverage_manifest.json [--coverage-from N] [--coverage-to N]

The pure parts (plan, scoring, report) are host-tested in sim/test_coverage_walk.py.
"""
import json, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import mera_gates as MG

MG.GROUPS.setdefault("NPS", ["np.id", "np.pos", "np.total", "np.rate"])          # the now-playing words (release_suite registers the same group)
NON_RESYNC_HARD = ("acct_bad", "errors", "seek_fail", "poly_mismatch", "poly_timeout", "gov_mode", "degrade")
LENGTH_TOL_S = 3.0
SEEKS = [("seek +5 s", ["right"], 500), ("seek -5 s", ["left"], 500), ("seek +15 s", ["right"], 1100)]


def load_manifest(path):
    m = json.loads(Path(path).read_text())
    if not m or any("path" not in e or "codec" not in e for e in m):
        raise SystemExit(f"{path}: not a coverage manifest (a list of entries with path and codec)")
    return m


MICRO_S = 40                               # a track of at most this long gets the micro session (no seeks): the compact one would outlast it
SHORT_S = 120                              # a track of at most this long gets the compact session: the full one takes about 115 s and would run over its boundary


def track_plan(a, idx, entry, restart=False):
    """the session of track `idx` (0-based) of the manifest: captures NPS, ERR at the start, TRKDEC decode share, (the seeks), ERR and SEEK after them, ACC over the landing and the boundary.
    A track of at most SHORT_S seconds gets one seek and shorter windows (about 55 s in all, 98 s estimated), so the session ends just inside the next track; a longer one gets three seeks (about 85 s, 120 s estimated)."""
    short = 0 < entry.get("length_s", 0) <= SHORT_S
    micro = 0 < entry.get("length_s", 0) <= MICRO_S
    p = MG.new_plan(f"cov{idx:02d}", a)
    p.begin(f"coverage track {idx + 1}: {entry['path']}")
    if restart:
        p.mark("restart the track (long left hold to its start)")
        p.press(["left"], 4600)
        p.sleep(1500)
    if micro:                              # no seeks: NPS, ERR, TRKDEC, then ACC across the boundary and the closing NPS
        p.cap("NPS", 0.5, 1.0)
        p.cap("ERR", 0.5, 1.0)
        p.cap("TRKDEC", 0.5, 2.0)
        p.mark("TRANS the boundary")
        c = p.arm("ACC"); p.sleep(500); p.read(c, 1); p.sleep(12000); p.read(c, 2)
        p.mark("TRANS end")
        p.cap("NPS", 0.5, 1.0)
        p.end()
        return p
    p.cap("NPS", 0.5 if short else 1.0, 1.0 if short else 1.5)
    p.cap("ERR", 0.5, 1.0 if short else 1.5)
    p.cap("TRKDEC", 0.5 if short else 1.0, 3.0 if short else 5.0)
    for label, keys, hold in (SEEKS[:1] if short else SEEKS):
        p.mark(f"seek action: {label}")
        p.press(keys, hold)
        p.sleep(1000 if short else 1500)
    p.cap("ERR", 0.5 if short else 1.0, 1.0 if short else 3.0)
    p.cap("SEEK", 0.5, 1.0 if short else 1.5)
    p.mark("TRANS landing near the end and the boundary")
    p.land(14, "right")
    c = p.arm("ACC"); p.sleep(1000); p.read(c, 1); p.sleep(16000 if short else 24000); p.read(c, 2)
    p.mark("TRANS end")
    p.cap("NPS", 0.5, 1.0)                 # what plays now: the track after the boundary (the runner steps with Next when it is still this one)
    p.end()
    return p


def end_state(text):
    """-> (rate, length_s) of the track playing when the session ended (its last NPS capture), or (None, None)"""
    caps = MG.build_caps(MG.attach_gates(MG.parse_log(text)))
    nps = [c for c in caps.values() if c["group"] == "NPS"]
    if len(nps) < 2:
        return None, None
    rate, total = _num(nps[-1], "np.rate"), _num(nps[-1], "np.total")
    return rate, (round(total / rate, 1) if rate and total else None)


def fits(entry, rate, length):
    """True when a track of `rate` Hz and `length` s is the manifest entry. An entry without a known rate and length fits nothing (it cannot be told apart)."""
    if not (entry.get("rate") and entry.get("length_s") and rate and length):
        return False
    return rate == entry["rate"] and abs(length - entry["length_s"]) <= LENGTH_TOL_S


def _num(cap, field):
    f = MG.fval(cap, field)
    return f["v2"] if f and f["seen"] else None


def score_track(text, entry):
    """-> dict(status PASS|WARN|FAIL, why [str], rate, total_s, dec_pct, resyncs {start, seeks}, under)"""
    ev = MG.attach_gates(MG.parse_log(text))
    out = {"status": "PASS", "why": [], "rate": None, "total_s": None, "dec_pct": None, "resyncs": {}, "under": 0, "out_of_step": False}
    aborts = MG.abort_checks(ev)
    if aborts:
        out.update(status="FAIL", why=["aborted: " + "; ".join(aborts)])
        return out
    caps = MG.build_caps(ev)
    nps = [c for c in caps.values() if c["group"] == "NPS"]
    errs = [c for c in caps.values() if c["group"] == "ERR"]
    if not nps:
        out.update(status="FAIL", why=["no NPS capture: the debug port did not answer"])
        return out
    rate, total = _num(nps[0], "np.rate"), _num(nps[0], "np.total")
    if not rate or not total:
        out.update(status="FAIL", why=["no readings: the player's variables read zero (the Pocket stopped or the debug port lost it), so nothing was measured"])
        return out
    out["rate"] = rate
    out["total_s"] = round(total / rate, 1) if rate and total else None
    if entry.get("rate") and rate and rate != entry["rate"]:
        out["out_of_step"] = True
        out["why"].append(f"rate {rate} Hz on the Pocket, the plan expects {entry['rate']} Hz (out of step with the playlist, or the format is played at another rate)")
    if entry.get("length_s") and out["total_s"] and abs(out["total_s"] - entry["length_s"]) > LENGTH_TOL_S:
        out["out_of_step"] = True
        out["why"].append(f"length {out['total_s']} s on the Pocket, the plan expects {entry['length_s']} s")
    gates, _, _ = MG.analyse(ev)
    warn = []
    for n, g in gates.items():
        if not n:
            continue
        for an in g["anoms"]:
            f = an["field"].split(".")[-1]
            if an["hard"] and f in NON_RESYNC_HARD:
                out["why"].append(f"{f} moved ({an['what']})")
            elif an["hard"] and f == "resyncs":
                warn.append(f"resyncs ({an['what']})")
        out["under"] = g["under_steady"]
        if g["under_steady"]:
            out["why"].append(f"{g['under_steady']} steady-state under-run(s)")
        if g["frozen"] >= 2:
            out["why"].append("window slots frozen in 2+ windows (the Pocket may have stopped)")
        pcts = [d["pct"] for d in g["dec"]]
        out["dec_pct"] = round(max(pcts), 1) if pcts else None
    if errs:
        out["resyncs"] = {"start": _num(errs[0], "mp.resyncs"), "seeks": _num(errs[-1], "mp.resyncs")}
    if out["why"]:
        out["status"] = "FAIL"
    elif warn:
        out["status"] = "WARN"
        out["why"] = warn
    return out


LOST_STOP = 2                              # sessions in a row without player readings after which the walk stops (every further one would only repeat it)
AHEAD = 3                                  # how many planned tracks ahead a session may have landed in (a track skipped, or the walk began late in the previous one)


def align(entries, cursor, text):
    """-> (index, score): the manifest entry the session really played. It is scored against the planned `cursor` first; when the Pocket's rate or length does not fit,
    the next AHEAD entries are tried and the first that fits wins (note added); when none fits the session stays a FAIL against the planned entry."""
    s = score_track(text, entries[cursor])
    if not s["out_of_step"]:
        return cursor, s
    for j in range(cursor + 1, min(cursor + 1 + AHEAD, len(entries))):
        if not (entries[j].get("rate") and entries[j].get("length_s")):
            continue                       # an entry of unknown format would fit any track
        t = score_track(text, entries[j])
        if not t["out_of_step"]:
            t["note"] = f"re-synced: the Pocket was in planned track {j + 1}, track(s) {cursor + 1}-{j} were not walked"
            return j, t
    s["note"] = "no planned track of the next few fits: the walk is out of step (start the playlist at its first track)"
    return cursor, s


def summarise(rows):
    """rows: [(index, entry, score)] -> (gate status, why list for the report)"""
    n = {s: sum(1 for r in rows if r[2]["status"] == s) for s in ("PASS", "WARN", "FAIL")}
    why = [f"{len(rows)} tracks: {n['PASS']} PASS, {n['WARN']} WARN (resyncs), {n['FAIL']} FAIL"]
    for i, e, s in rows:
        if s["status"] == "FAIL":
            why.append(f"#{i + 1} {Path(e['path']).name}: " + ", ".join(s["why"]))
    return ("FAIL" if n["FAIL"] else "PASS"), why


def table(rows):
    lines = ["| # | Track | Result | Rate | Length s | Decode % of budget | Resyncs start / after seeks | Notes |", "|---|---|---|---|---|---|---|---|"]
    for i, e, s in rows:
        r = s["resyncs"] or {}
        lines.append(f"| {i + 1} | {e['path']} | {s['status']} | {s['rate'] or '?'} | {s['total_s'] or '?'} | {s['dec_pct'] if s['dec_pct'] is not None else '?'} | "
                     f"{r.get('start', '?')} / {r.get('seeks', '?')} | {'; '.join(s['why'] + ([s['note']] if s.get('note') else [])) or e.get('note', '')} |")
    return "\n".join(lines) + "\n"


def step_to_next(a, entries, j, text):
    """After the session of entry `j`: when the Pocket is still in that track (the boundary was not crossed) press Next once, so the next session starts in entry j+1.
    -> a note for the table, or None when nothing was needed."""
    rate, length = end_state(text)
    if fits(entries[j + 1], rate, length) or not fits(entries[j], rate, length):
        return None
    p = MG.new_plan(f"step{j:02d}", a)
    p.begin("still in the same track: Next")
    p.press(["right"], 120, 400)
    p.sleep(1500)
    p.end()
    try:
        MG.execute(p, False)
    except SystemExit:
        return "stayed in the track after the boundary; Next failed"
    return "stayed in the track after the boundary; stepped with Next"


def run_walk(a, entries, first=0, last=None, dry=False):
    """-> (status, why, logs, table text). One session per planned track, from `first`; the first session restarts the track it is in (the owner may have started the
    playlist a while before), and a session is matched to the planned track the Pocket really played (align). A session that cannot run is a FAIL and the walk goes on."""
    last = len(entries) - 1 if last is None else min(last, len(entries) - 1)
    rows, logs, cursor, n, lost, stopped = [], [], first, 0, 0, None
    while cursor <= last:
        e = entries[cursor]
        p = track_plan(a, cursor, e, restart=(n == 0))
        if dry:
            MG.execute(p, True)
            cursor += 1; n += 1
            continue
        print(f"  coverage {cursor + 1}/{len(entries)}: {e['path']}", flush=True)
        try:
            text = MG.execute(p, False)
            j, s = align(entries, cursor, text)
        except SystemExit as x:
            j, s = cursor, {"status": "FAIL", "why": [f"session failed: {x}"], "rate": None, "total_s": None, "dec_pct": None, "resyncs": {}, "under": 0}
        rows.append((j, entries[j], s))
        logs.append(f"cov{cursor:02d}")
        if j + 1 <= last:
            nxt = step_to_next(a, entries, j, text)
            if nxt:
                s["note"] = (s.get("note", "") + "; " if s.get("note") else "") + nxt
        print(f"    -> {s['status']} {'; '.join(s['why'] + ([s['note']] if s.get('note') else []))}", flush=True)
        cursor = j + 1; n += 1
        lost = lost + 1 if s["why"] and s["why"][0].startswith("no readings") else 0
        if lost >= LOST_STOP:
            stopped = (f"stopped after {lost} sessions with no player readings: the player stopped or the debug port lost it (is the walk playlist in the queue? "
                       "an album queue ends and the player stops)")
            break
    if dry:
        return "SKIPPED", ["dry run"], [], ""
    walked = {i for i, _, _ in rows}
    status, why = summarise(rows)
    skipped = [i for i in range(first, last + 1) if i not in walked]
    if stopped:
        why.append(stopped)
        status = "FAIL"
    elif skipped:
        why.append("not walked: " + ", ".join(f"#{i + 1}" for i in skipped))
    return status, why, logs, table(rows)
