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


def track_plan(a, idx, entry):
    """the session of track `idx` (0-based) of the manifest: captures NPS, ERR at the start, TRKDEC decode share, (the seeks), ERR and SEEK after them, ACC over the landing and the boundary"""
    p = MG.new_plan(f"cov{idx:02d}", a)
    p.begin(f"coverage track {idx + 1}: {entry['path']}")
    p.cap("NPS", 1.0, 1.5)
    p.cap("ERR", 0.5, 1.5)
    p.cap("TRKDEC", 1.0, 5.0)
    for label, keys, hold in SEEKS:
        p.mark(f"seek action: {label}")
        p.press(keys, hold)
        p.sleep(1500)
    p.cap("ERR", 1.0, 3.0)
    p.cap("SEEK", 0.5, 1.5)
    p.mark("TRANS landing near the end and the boundary")
    p.land(14, "right")
    c = p.arm("ACC"); p.sleep(1000); p.read(c, 1); p.sleep(24000); p.read(c, 2)
    p.mark("TRANS end")
    p.end()
    return p


def _num(cap, field):
    f = MG.fval(cap, field)
    return f["v2"] if f and f["seen"] else None


def score_track(text, entry):
    """-> dict(status PASS|WARN|FAIL, why [str], rate, total_s, dec_pct, resyncs {start, seeks}, under)"""
    ev = MG.attach_gates(MG.parse_log(text))
    out = {"status": "PASS", "why": [], "rate": None, "total_s": None, "dec_pct": None, "resyncs": {}, "under": 0}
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
    out["rate"] = rate
    out["total_s"] = round(total / rate, 1) if rate and total else None
    if entry.get("rate") and rate and rate != entry["rate"]:
        out["why"].append(f"rate {rate} Hz on the Pocket, the plan expects {entry['rate']} Hz (out of step with the playlist, or the format is played at another rate)")
    if entry.get("length_s") and out["total_s"] and abs(out["total_s"] - entry["length_s"]) > LENGTH_TOL_S:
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
                     f"{r.get('start', '?')} / {r.get('seeks', '?')} | {'; '.join(s['why']) or e.get('note', '')} |")
    return "\n".join(lines) + "\n"


def run_walk(a, entries, first=0, last=None, dry=False):
    """-> (status, why, logs, table text). One session per track; a session that cannot run is a FAIL for that track and the walk goes on."""
    last = len(entries) - 1 if last is None else min(last, len(entries) - 1)
    rows, logs = [], []
    for i in range(first, last + 1):
        e = entries[i]
        p = track_plan(a, i, e)
        if dry:
            MG.execute(p, True)
            continue
        print(f"  coverage {i + 1}/{len(entries)}: {e['path']}", flush=True)
        try:
            text = MG.execute(p, False)
            s = score_track(text, e)
        except SystemExit as x:
            s = {"status": "FAIL", "why": [f"session failed: {x}"], "rate": None, "total_s": None, "dec_pct": None, "resyncs": {}, "under": 0}
        rows.append((i, e, s))
        logs.append(f"cov{i:02d}")
        print(f"    -> {s['status']} {'; '.join(s['why'])}", flush=True)
    if dry:
        return "SKIPPED", ["dry run"], [], ""
    status, why = summarise(rows)
    return status, why, logs, table(rows)
