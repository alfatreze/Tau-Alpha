#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/dbg/mera_gates.py: the parsing, the counter tracker, the under-run ledger, the verdict thresholds, the menu key sequences and the generated Tcl, on synthetic logs
(no Pocket). The packing of the probes is the one proven against the RTL in sim/test_dbg_tools.py."""
import sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/dbg"))
import mera_gates as G
import pocket_dbg as D

fails = 0
def check(ok, what):
    global fails
    if not ok:
        fails += 1; print("FAIL", what)
    else:
        print("ok  ", what)

def wprobe(slots):          # slots: up to 4 of (value, vmask, count)
    v = 0
    for i, (val, m, c) in enumerate(slots): v |= ((c << 36) | (m << 32) | val) << (52 * i)
    return v
def pprobe(cycles=0, slots=0, under=0, busy=0): return (cycles << 16) | (busy << 48) | (slots << 80) | (under << 96)

# a fake header and ELF-free group resolution is not needed: the analysis works on groups by name
cap = "base.001.ERR"
log = "\n".join([
    "MARK 1000 gate:base:begin x",
    f"PORT 1100 {cap}.pre {pprobe(0, 0, 0)}",
    f"CLR 1200 {cap}",
    f"WATCH 2000 {cap} 1 {wprobe([(0, 0, 0)] * 4)}", f"PORT 2000 {cap}.1 {pprobe(100_000_000, 10, 0)}",
    f"WATCH 9000 {cap} 2 {wprobe([(5, 0xF, 3), (0, 0, 0), (0, 0, 0), (0, 0, 0)])}", f"PORT 9000 {cap}.2 {pprobe(500_000_000, 100, 2)}",
])
ev = G.attach_gates(G.parse_log(log))
check([e["kind"] for e in ev] == ["MARK", "PORT", "CLR", "WATCH", "PORT", "WATCH", "PORT"], "parse_log kinds in order")
check(all(e["gate"] == "base" for e in ev), "attach_gates: every event is in gate base")
caps = G.build_caps(ev)
c = caps[cap]
check(c["group"] == "ERR" and abs(G.cap_seconds(c) - 6.0) < 0.01, f"capture group and window seconds {G.cap_seconds(c)}")
fr = {r["field"]: r for r in G.field_results(c)}
check(fr["mp.stalls"]["seen"] and fr["mp.stalls"]["v2"] == 5 and fr["mp.stalls"]["stores"] == 3 and fr["mp.stalls"]["delta"] is None, "stalls: stored 3 times, last value 5, never seen at the first read")
check(not fr["mp.errors"]["seen"], "errors: no store in the window = unchanged, not zero")

# tracker: quiet windows then a first store is an event; a periodic field's first observation is not
tr = G.Tracker()
quiet = {"cap": "x.001.ERR", "group": "ERR", "w2": G.D.decode_watch_probe(wprobe([(0, 0, 0)] * 4))}
for _ in range(2): tr.update(quiet, 10)
ev1 = tr.update({"cap": "x.002.ERR", "group": "ERR", "w2": G.D.decode_watch_probe(wprobe([(0, 0, 0), (0, 0, 0), (1, 0xF, 1), (0, 0, 0)]))}, 20)
check(len(ev1) == 1 and ev1[0]["field"] == "errors" and ev1[0]["hard"] and "first store after 2" in ev1[0]["what"], "errors stored after two quiet windows is a hard event")
per = G.D.decode_watch_probe(wprobe([(0, 0xF, 900), (0, 0xF, 900), (0, 0xF, 900), (0, 0xF, 900)]))
tr2 = G.Tracker()
check(tr2.update({"cap": "x.003.POLY", "group": "POLY", "w2": per}, 5) == [], "a periodically stored zero (poly counters) first seen is the baseline, not an event")
chg = G.D.decode_watch_probe(wprobe([(3, 0xF, 901), (0, 0xF, 901), (0, 0xF, 901), (0, 0xF, 901)]))
e2 = tr2.update({"cap": "x.004.POLY", "group": "POLY", "w2": chg}, 6)
check(len(e2) == 1 and e2[0]["field"] == "poly_mismatch" and "0 -> 3" in e2[0]["what"], "poly_mismatch 0 -> 3 against the baseline is flagged")
w1 = G.D.decode_watch_probe(wprobe([(7, 0xF, 1), (0, 0, 0), (0, 0, 0), (0, 0, 0)]))
e3 = G.Tracker().update({"cap": "x.005.ERR", "group": "ERR", "w1": w1, "w2": G.D.decode_watch_probe(wprobe([(9, 0xF, 3), (0, 0, 0), (0, 0, 0), (0, 0, 0)]))}, 7)
check(len(e3) == 1 and not e3[0]["hard"] and "7 -> 9" in e3[0]["what"], "stalls moving inside a window is soft")
fall = G.Tracker({"resyncs": {"last": 0, "quiet": 0}})
e4 = fall.update({"cap": "x.006.ERR", "group": "ERR", "w1": G.D.decode_watch_probe(wprobe([(0, 0xF, 1), (0, 0xF, 1), (0, 0xF, 1), (4, 0xF, 1)])),
                  "w2": G.D.decode_watch_probe(wprobe([(0, 0xF, 9), (0, 0xF, 9), (0, 0xF, 9), (0, 0xF, 9)]))}, 8)
check([(x["field"], x["hard"], x["reset"]) for x in e4] == [("resyncs", True, False), ("resyncs", False, True)], f"resyncs 0 -> 4 is hard, 4 -> 0 is a reset (a new track): {[(x['what']) for x in e4]}")

# decode load and budget
dc = {"cap": "d.001.DEC", "group": "DEC", "w1": G.D.decode_watch_probe(wprobe([(1000, 0xF, 1), (50_000_000, 0xF, 1), (0, 0, 0), (0, 0, 0)])),
      "w2": G.D.decode_watch_probe(wprobe([(1100, 0xF, 101), (52_000_000, 0xF, 101), (0, 0, 0), (0, 0, 0)]))}
us, blocks = G.dec_per_block(dc)
check(blocks == 100 and us == 20000.0, f"dec_us per block {us}")
check(abs(G.budget_us(44100) - 26122.4) < 1, "block budget at 44.1 kHz is 26,122 us")
check(abs(G.budget_us(48000) - 24000.0) < 0.1, "block budget at 48 kHz is 24,000 us")

# port ledger: clears restart the count, reads without a clear are differenced, the carry covers a session gap
pe = G.parse_log("\n".join([f"PORT 100 a.pre {pprobe(0, 0, 5)}", "CLR 110 a", f"PORT 200 a.1 {pprobe(1, 1, 0)}", f"PORT 300 a.2 {pprobe(1, 1, 2)}", f"PORT 400 b.pre {pprobe(1, 1, 3)}",
                            "CLR 410 b", f"PORT 500 b.2 {pprobe(1, 1, 0)}", "PRESS 350 right 8 120 130"]))
led = G.port_ledger(pe, carry=5)
check([x["du"] for x in led] == [0, 0, 2, 1, 0], f"ledger differences {[x['du'] for x in led]}")
cl = G.classify_under(led, pe)
check([x["transition"] for x in cl] == [False, True] or [x["transition"] for x in cl] == [False, False] or len(cl) == 2, "classification returns the two entries with du > 0")
check(cl[0]["transition"] is False and cl[1]["transition"] is True, "an under-run with a press inside the interval/20 s before is a transition; one with none is steady")
pe2 = G.parse_log(f"MARK 1000 TRANS begin x\nPORT 1500 z.2 {pprobe(1, 1, 2)}\nMARK 2000 TRANS end\nCLR 1 q")
pe2 = [pe2[0], {"kind": "CLR", "t": 900}, pe2[1], pe2[2]]
cl2 = G.classify_under(G.port_ledger(pe2), pe2)
check(len(cl2) == 1 and cl2[0]["transition"], "an under-run inside a TRANS mark is a transition")

# verdicts
g = {"anoms": [], "under_steady": 0, "frozen": 0}
check(G.verdict("soak", g)[0] == "PASS", "clean gate passes")
check(G.verdict("soak", {**g, "under_steady": 1})[0] == "FAIL", "one steady under-run fails")
check(G.verdict("soak", {**g, "anoms": [{"hard": False, "field": "stalls", "what": "1 -> 2"}]})[0] == "PASS", "stalls alone is only a soft note")
check(G.verdict("soak", {**g, "anoms": [{"hard": True, "field": "errors", "what": "1"}]})[0] == "FAIL", "a hard counter moving fails")
check(G.verdict("baseline", {**g, "anoms": [{"hard": True, "field": "errors", "what": "1"}]})[0] == "PASS", "the baseline reports movers but defines the reference")
check(G.verdict("soak", {**g, "frozen": 2})[0] == "FAIL", "slots frozen in two windows fails")

# the menu key sequences (fw2/cores/menupages_core.h): Settings Home -> PLAYBACK (down x3, A) -> TIME STRETCH (down x2, A, list wraps) -> SPEED (down, A) -> pick -> Start
def names(k): return [x[0] for x in k]
st = G.MenuState()
k = G.menu_keys(st, "1.25")
check(names(k) == ["start", "down", "down", "down", "a", "down", "down", "a", "down", "down", "a", "down", "a", "down", "a", "start"], f"1.00 -> stretch 1.25x keys {names(k)}")
check(st.mode == 2 and st.sel == 1, "state after 1.25x is stretch, speed index 1")
k = G.menu_keys(st, "1.75")
check(names(k) == ["start", "down", "down", "down", "a", "down", "down", "down", "a", "down", "down", "a", "start"], f"stretch 1.25x -> 1.75x keys {names(k)}")
k = G.menu_keys(st, "1.00")
check(names(k) == ["start", "down", "down", "down", "a", "down", "down", "a", "down", "a", "start"] and st.mode == 0, f"stretch -> normal wraps with one down: {names(k)}")
check(G.TARGETS["1.25"][2] == 4 and G.TARGETS["1.75"][2] == 6 and G.TARGETS["1.00"][2] == 2, "expected mp.tempo_idx 4, 6, 2 (tempo_q8 table 0.75 0.85 1.00 1.10 1.25 1.50 1.75 2.00)")

# the generated Tcl (no ELF needed: a plan with a stubbed resolver)
G.resolve = lambda name, elf, header: 0x1000 + 4 * (hash(name) % 1000)
p = G.Plan("t", "e", "h")
p.begin("x"); cid = p.cap("DEC", 1, 7); p.press(["select", "right"], 120); p.land(14); p.end()
tcl = p.tcl()
check(cid == "t.001.DEC" and "cap_arm t.001.DEC" in tcl and "fast_press {select+right} 16392 120" in tcl, "Tcl: capture ids, select+right bits (14 and 3)")
check("land t.002.POS" in tcl and tcl.index("warm") < tcl.index("gate:t:begin") < tcl.index("gate:t:end"), "Tcl: warm first, gate marks around, landing capture named")
check(G.D.pad_bits(["select", "right"]) == (1 << 14) | (1 << 3), "pad bits for select+right")
check(G.cap_group("seekb.012.POS_l2") == "POS", "capture group of a landing suffix")

# soak CSV rows from one rotation
rot_logs = ["MARK 0 gate:soak:begin"]
t = 1000
for gi, g in enumerate(G.ROTATION):
    cid = f"soak.{gi + 1:03d}.{g}"
    rot_logs += [f"CLR {t} {cid}", f"WATCH {t + 1000} {cid} 1 {wprobe([(100, 0xF, 1)] * 4)}", f"PORT {t + 1000} {cid}.1 {pprobe(10_000_000 * (gi + 1), 5, 0)}",
                 f"WATCH {t + 8000} {cid} 2 {wprobe([(150, 0xF, 50), (60_000, 0xF, 50), (120, 0xF, 9), (44100, 0xF, 9)])}", f"PORT {t + 8000} {cid}.2 {pprobe(10_000_000 * (gi + 1) + 460_000_000, 80, 0)}"]
    t += 9000
rows = G.soak_rows(G.attach_gates(G.parse_log("\n".join(rot_logs))), 0)
check(len(rows) == 1 and rows[0]["elapsed_s"] == 54 and rows[0]["rate"] == 44100 and rows[0]["under_du"] == 0, f"one soak row per rotation: {rows and {k: rows[0][k] for k in ('elapsed_s', 'rate', 'under_du')}}")

print("FAILS:", fails)
sys.exit(1 if fails else 0)
