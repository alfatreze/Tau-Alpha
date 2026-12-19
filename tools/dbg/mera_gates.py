#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Automated Pocket gate suite for the Mera MP3 decoder over the JTAG debug port (B-1224): baseline, tempo, seek, album walk, 60-minute soak, final window.

The Pocket runs a Diagnostic Build with the ISSP debug port (docs/project/JTAG_DEBUG_ACCESS.md, tools/dbg/pocket_dbg.py). Buttons are the pad override (press), counters are read
through the store-snooping watch (4 words per capture, so the firmware counters are read in ROTATING groups: a counter is only seen while its group is armed; an event
counter that is never stored in the window shows "no store" (unchanged), and its absolute value is unknown until it is first stored). The port probe (under-runs, window
slots, busy) is continuous: every capture arm first reads it, so no under-run is lost between captures; the ledger sums the differences.

  mera_gates.py baseline|tempo|seek|album|soak|final --elf ELF [--dry-run]     run one gate (a gate is one or more system-console sessions; each session ~20 s to start)
  mera_gates.py tempo-restore --elf ELF                                        go back to 1.00x from wherever the menu assumption says (use after an aborted tempo gate)
  mera_gates.py maxprobe --elf ELF                                              which action raises MP DEC MAX (the longest atomic decode step)? Run on a FRESHLY BOOTED core: the maximum only rises, and
                                                                                a store is only seen when it rises, so on a core that has run for hours nothing can exceed the old value
  mera_gates.py resyncwalk --elf ELF [--tracks N]                               press next N times and read mp.resyncs / mp.errors a few seconds into each track (is a resync tied to a file, or to the tempo?)
  mera_gates.py report --from-log LOG [LOG...]                                 replay saved logs: per-gate verdicts, anomalies, per-track decode load (no Pocket needed)

Logs: work/gates/<gate>_<n>.log (raw system-console output, line grammar below), work/gates/soak.csv (one row per rotation), work/gates/tracks.csv.
Line grammar (written by the Tcl this file generates): MARK ms text | PRESS ms name bits hold_req hold_actual | CLR ms capid | WATCH ms capid phase value |
PORT ms label value | LAND ... | GUARD ... | ABORT ... ; capid = <gate>.<n>.<GROUP>[_suffix].
"""
import argparse, csv, json, math, subprocess, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pocket_dbg as D
import stage_report as SR

ROOT = Path(__file__).resolve().parents[2]
OUT = ROOT / "work/gates"
CLK_HZ = 66_666_667
MASK32 = 0xFFFFFFFF
V_NOWPLAYING, V_SETTINGS = 0, 2
NP_OFFSETS = {"gen": 344, "id": 348, "pos": 352, "total": 356, "rate": 360, "tempo_q8": 388}      # np_info_t (fw2/transport/mp3play.h), np is static in mp3play.c (size 0x19c checked)
GOV_OFFSETS = {"mode": 24, "entered0": 28, "entered1": 32, "entered2": 36, "entered3": 40}     # gov_t (fw2/cores/governor_core.h), the symbol is mp_gov (size 0x2c checked)
VW_OFFSETS = {"w1": 4, "switches": 12}                                                         # vw_t (fw2/cores/view_core.h): word 1 = n | cur << 8 | prev << 16 | busy << 24
GROUPS = {
    "DEC":    ["mp.dec_blocks", "mp.dec_us", "mp.frames", "mp.dec_avg_us"],
    "ERR":    ["mp.stalls", "mp.acct_bad", "mp.errors", "mp.resyncs"],
    "POLY":   ["mp.poly_mismatch", "mp.poly_timeout", "mp.gov_mode", "mp.degrade"],
    "TRK":    ["mp.gapless_next", "mp.drain_next", "mp.seeks", "mp.seek_fail"],
    "POS":    ["mp.cur_gen", "np.pos", "np.total", "np.rate"],
    "MISC":   ["mp.tempo_idx", "mp.seek_ign", "mp.state", "mp.ended"],
    "TRKDEC": ["mp.dec_blocks", "mp.dec_us", "np.rate", "np.total"],
    "BND":    ["mp.gapless_next", "mp.drain_next", "mp.resyncs", "mp.errors"],
    "ACC":    ["mp.acct_bad", "mp.stalls", "mp.gapless_next", "mp.seeks"],        # accounting errors across a boundary
    "SEEK":   ["mp.seeks", "mp.seek_fail", "mp.seek_ign", "mp.errors"],
    "MAXP":   ["mp.dec_max_cyc", "gov.entered1", "gov.entered2", "gov.entered3"],     # longest decode step + times the governor entered SHED/AUDIO/PANIC (an upward recovery counts too)
    "RSY":    ["mp.resyncs", "mp.errors", "mp.cur_gen", "np.id"],                  # per-track decoder resyncs/errors right after a track start (they reset at a track start)
    "NAV":    ["vw.w1", "vw.switches", "mp.tempo_idx", "mp.rate_mode"],
}
for _i, _g in enumerate(SR.GROUPS):
    GROUPS[f"STG{_i}"] = ["mp.dec_blocks"] + ["mp." + f for f in _g]
ROTATION = ("DEC", "ERR", "POLY", "TRK", "POS", "MISC")
HARD = ("acct_bad", "errors", "resyncs", "poly_mismatch", "poly_timeout", "seek_fail", "gov_mode", "degrade")     # must not move from the baseline
SOFT = ("stalls", "seek_ign")                                                                              # reported, not a failure on their own
TRANSITION_MS = 20_000          # an under-run within this long after a button press (or inside a TRANS mark) is a transition under-run, not a steady-state one


# ---------------------------------------------------------------- addresses and Tcl

def resolve(name, elf, header):
    if name.startswith("np."):
        return D.symbol_addr(elf, "np") + NP_OFFSETS[name[3:]]
    if name.startswith("gov."):
        return D.symbol_addr(elf, "mp_gov") + GOV_OFFSETS[name[4:]]
    if name.startswith("vw."):
        return D.symbol_addr(elf, "vw") + VW_OFFSETS[name[3:]]
    return D.resolve_watch(name, elf, header)


TCL_LIB = r"""
proc slotv {w i} { expr {($w >> (52*$i)) & 0xFFFFFFFF} }
proc slotm {w i} { expr {($w >> (52*$i+32)) & 0xF} }
proc rd_port {label} { puts "PORT [clock milliseconds] $label [dbg_read_port]" }
proc warm {} { for {set i 0} {$i < 2} {incr i} { if {![catch {dbg_read_port} r]} { return }; after 1500 }; puts "ABORT no debug port answer: $r"; error "ABORT no debug port answer" }
proc mark {t} { puts "MARK [clock milliseconds] $t" }
proc cap_arm {capid src} {
  rd_port "$capid.pre"
  dbg_write_watch $src
  dbg_write_port 131072
  after 5
  dbg_write_port 0
  puts "CLR [clock milliseconds] $capid"
}
proc cap_read {capid ph} {
  puts "WATCH [clock milliseconds] $capid $ph [dbg_read_watch]"
  rd_port "$capid.$ph"
}
proc fast_press {name v hold} {
  set c [dbg_claim DBGP]
  issp_write_source_data $c [expr {$v | 65536}]
  set t0 [clock milliseconds]
  after $hold
  issp_write_source_data $c 0
  set t1 [clock milliseconds]
  close_service issp $c
  puts "PRESS $t0 $name $v $hold [expr {$t1 - $t0}]"
}
proc guard_view {capid expect} {
  set w [dbg_read_watch]
  set m [slotm $w 0]; set cur [expr {([slotv $w 0] >> 8) & 0xFF}]
  puts "GUARD [clock milliseconds] $capid cur $cur mask $m expect $expect"
  if {($m & 2) == 0 || $cur != $expect} { puts "ABORT view check failed: expected view $expect, saw $cur (mask $m)"; error "ABORT view check" }
}
proc seek_hold {adv} {
  set best 0; set cum 0
  for {set k 0} {$k < 16} {incr k} {
    set t [expr {400 + 250*$k}]
    if {$t >= 4000} break
    set inc [expr {$t < 2000 ? 5 : 10}]
    if {$cum + $inc > $adv} break
    incr cum $inc; set best [expr {$t + 125}]
  }
  return [list $best $cum]
}
proc land {capid src margin bits} {
  for {set it 0} {$it < 8} {incr it} {
    cap_arm "${capid}_l$it" $src
    after 1500
    set w [dbg_read_watch]
    set pos [slotv $w 1]; set tot [slotv $w 2]; set rate [slotv $w 3]
    puts "LAND [clock milliseconds] $capid $it pos $pos total $tot rate $rate"
    if {$rate == 0 || $tot == 0 || $tot < $pos} { return }
    set adv [expr {($tot - $pos) / $rate - $margin}]
    if {$adv < 5} { return }
    if {$adv > 110} { set adv 110 }
    lassign [seek_hold $adv] h cum
    fast_press seekland $bits $h
    after 1000
  }
}
"""


class Plan:
    """one system-console session: Tcl lines plus the bookkeeping to name captures"""

    def __init__(self, gate, elf, header, n0=0):
        self.gate, self.elf, self.header, self.n = gate, elf, header, n0
        self.lines, self.addr = [], {}
        self.est_s = 25.0

    def src(self, group):
        if group not in self.addr:
            self.addr[group] = D.pack_watch_src([resolve(f, self.elf, self.header) for f in GROUPS[group]])
        return self.addr[group]

    def capid(self, group):
        self.n += 1
        return f"{self.gate}.{self.n:03d}.{group}"

    def mark(self, t): self.lines.append(f"mark {{{t}}}")

    def sleep(self, ms): self.lines.append(f"after {int(ms)}"); self.est_s += ms / 1000

    def press(self, names, hold=150, gap=700):
        bits = D.pad_bits(names if isinstance(names, (list, tuple)) else [names])
        self.lines.append(f"fast_press {{{'+'.join(names) if isinstance(names, (list, tuple)) else names}}} {bits} {int(hold)}")
        self.sleep(gap); self.est_s += hold / 1000 + 0.5

    def probe(self, label): self.lines.append(f"rd_port {label}"); self.est_s += 0.4

    def arm(self, group):
        c = self.capid(group); self.lines.append(f"cap_arm {c} {self.src(group)}"); self.est_s += 1.5; return c

    def read(self, c, phase): self.lines.append(f"cap_read {c} {phase}"); self.est_s += 0.8

    def cap(self, group, lead=1.0, win=7.0):
        c = self.arm(group); self.sleep(lead * 1000); self.read(c, 1); self.sleep(win * 1000); self.read(c, 2); return c

    def guard(self, c, expect): self.lines.append(f"guard_view {c} {expect}"); self.est_s += 0.5

    def land(self, margin_s, direction="right"):
        c = self.capid("POS"); self.lines.append(f"land {c} {self.src('POS')} {margin_s} {D.pad_bits([direction])}"); self.est_s += 25

    def begin(self, text): self.lines.insert(0, f"mark {{gate:{self.gate}:begin {text}}}"); self.lines.insert(0, "warm")

    def end(self): self.lines.append(f"mark {{gate:{self.gate}:end}}")

    def tcl(self):
        return D.tcl_for([TCL_LIB] + self.lines)


# ---------------------------------------------------------------- menu navigation (Settings > Playback, fw2/cores/menupages_core.h)

class MenuState:
    """what the Settings menu will do next, tracked on the host (the screen is not readable): TIME STRETCH mode (0 normal, 1 pitch, 2 stretch) and the stretch speed index (0 1.10x .. 4 2.00x)"""

    def __init__(self, mode=0, sel=0): self.mode, self.sel = mode, sel


TARGETS = {"1.00": (0, None, 2), "1.25": (2, 1, 4), "1.75": (2, 3, 6)}      # target -> (mode, stretch sel, expected mp.tempo_idx)


def menu_keys(st, target):
    """the key presses (a list of button names, in order) from Now Playing to the target tempo and back to Now Playing; updates st"""
    mode, sel, _ = TARGETS[target]
    keys = [["start"], ["down"], ["down"], ["down"], ["a"]]                         # Settings Home: APPEARANCE, METERS, AUDIO, PLAYBACK (index 3), open it (rows: REPEAT, SHUFFLE, TIME STRETCH, SPEED, ...)
    if mode != st.mode:
        keys += [["down"], ["down"], ["a"]]                                         # TIME STRETCH row, open its list (cursor on the current mode)
        n = (mode - st.mode) % 3
        keys += [["down"]] * n + [["a"]]                                            # the list wraps; A picks
        st.mode = mode
        if mode == 2: keys += [["down"]]                                            # back on the page, cursor on TIME STRETCH: one down is SPEED
    elif mode == 2:
        keys += [["down"]] * 3                                                      # straight to SPEED
    if mode == 2:
        keys += [["a"]]                                                             # open the SPEED list (cursor on the current stretch speed)
        d = (sel - st.sel) % 5
        keys += [["down"]] * d + [["a"]]
        st.sel = sel
    keys += [["start"]]                                                             # Start closes Settings
    return keys


def tempo_plan(plan, st, target, settle_s=8):
    """nav to a tempo with the view guard and the tempo_idx check armed; returns nothing (the checks are in the log)"""
    keys = menu_keys(st, target)
    c = plan.arm("NAV")
    plan.press(keys[0], 120, 900)
    plan.guard(c, V_SETTINGS)
    for k in keys[1:-1]: plan.press(k, 120, 700)
    plan.press(keys[-1], 120, 900)
    plan.guard(c, V_NOWPLAYING)
    plan.read(c, 2)
    plan.sleep(settle_s * 1000)


# ---------------------------------------------------------------- the log

def parse_log(text, prefix=""):
    """events in file order: dict(kind, t, ...). `prefix` is put in front of every capture id, so the logs of several sessions (each numbers its captures from 1) can be replayed together"""
    ev = []
    for l in text.splitlines():
        p = l.split()
        if not p: continue
        try:
            k = p[0]
            if k == "MARK": ev.append({"kind": "MARK", "t": int(p[1]), "text": " ".join(p[2:])})
            elif k == "PRESS": ev.append({"kind": "PRESS", "t": int(p[1]), "name": p[2], "bits": int(p[3]), "hold": int(p[4]), "actual": int(p[5])})
            elif k == "CLR": ev.append({"kind": "CLR", "t": int(p[1]), "cap": prefix + p[2]})
            elif k == "WATCH": ev.append({"kind": "WATCH", "t": int(p[1]), "cap": prefix + p[2], "phase": p[3], "val": D.parse_probe(p[4])})
            elif k == "PORT": ev.append({"kind": "PORT", "t": int(p[1]), "label": prefix + p[2], "val": D.parse_probe(p[3])})
            elif k in ("LAND", "GUARD", "ABORT"): ev.append({"kind": k, "t": int(p[1]) if len(p) > 1 and p[1].isdigit() else 0, "text": " ".join(p[1:])})
        except (ValueError, IndexError):
            continue
    return ev


def attach_gates(ev):
    """gate name for every event: the latest 'gate:NAME:begin' mark before it (empty before any)"""
    cur = ""
    for e in ev:
        if e["kind"] == "MARK" and e["text"].startswith("gate:"): cur = e["text"].split(":")[1] if ":begin" in e["text"] else cur
        e["gate"] = cur
    return ev


def cap_group(capid): return capid.split(".")[2].split("_")[0]


def build_caps(ev):
    """{capid: {gate, group, t1, t2, w1, w2, p1, p2}} for every capture that has at least a phase-2 read; order of the dict = time order"""
    caps = {}
    for e in ev:
        if e["kind"] == "WATCH":
            c = caps.setdefault(e["cap"], {"cap": e["cap"], "gate": e["gate"], "group": cap_group(e["cap"])})
            c["w" + e["phase"]] = D.decode_watch_probe(e["val"]); c["t" + e["phase"]] = e["t"]
        elif e["kind"] == "PORT" and e["label"].rsplit(".", 1)[-1] in ("1", "2"):
            cid, ph = e["label"].rsplit(".", 1)
            c = caps.setdefault(cid, {"cap": cid, "gate": e["gate"], "group": cap_group(cid)})
            c["p" + ph] = D.decode_port_probe(e["val"])
    return {k: v for k, v in caps.items() if "w2" in v}


def field_results(cap):
    """per field of the capture's group: name, seen (a whole word stored since the arm), first/last value, stores since the arm (the 16-bit count), delta when seen in both reads"""
    out = []
    for i, f in enumerate(GROUPS[cap["group"]]):
        w2 = cap["w2"][i]; w1 = cap.get("w1", [None] * 4)[i]
        r = {"field": f, "seen": w2["vmask"] == 0xF, "v2": w2["value"], "stores": w2["count"], "v1": None, "delta": None}
        if w1 is not None and w1["vmask"] == 0xF: r["v1"] = w1["value"]
        if r["v1"] is not None and r["seen"]: r["delta"] = (r["v2"] - r["v1"]) & MASK32
        out.append(r)
    return out


def cap_seconds(cap):
    if "p1" in cap and "p2" in cap: return ((cap["p2"]["cycles"] - cap["p1"]["cycles"]) & MASK32) / CLK_HZ
    return None


def fval(cap, name):
    for r in field_results(cap):
        if r["field"] == name: return r
    return None


def dec_per_block(cap):
    """(us per block, blocks) of a DEC/TRKDEC capture, or None"""
    r = {x["field"]: x for x in field_results(cap)}
    b, u = r.get("mp.dec_blocks"), r.get("mp.dec_us")
    if not b or not u or b["delta"] is None or u["delta"] is None or b["delta"] == 0: return None
    return u["delta"] / b["delta"], b["delta"]


def budget_us(rate): return 1_000_000.0 * 1152 / rate if rate else None


def track_rate(cap):
    r = fval(cap, "np.rate")
    return r["v2"] if r and r["seen"] else None


def port_ledger(ev, carry=None):
    """under-runs between successive port reads: [{t, t_prev, du, under, slots, label}]. Every clear restarts the cumulative count; reads without a clear in between are differenced."""
    last, tprev, out = carry, None, []
    for e in ev:
        if e["kind"] == "CLR": last = 0
        elif e["kind"] == "PORT":
            d = D.decode_port_probe(e["val"])
            du = 0 if last is None else (d["underruns"] - last if d["underruns"] >= last else d["underruns"])
            out.append({"t": e["t"], "t_prev": tprev if tprev is not None else e["t"], "du": du, "under": d["underruns"], "slots": d["slots"], "label": e["label"], "gate": e.get("gate", "")})
            last, tprev = d["underruns"], e["t"]
        if e["kind"] == "CLR": tprev = e["t"] if tprev is None else tprev
    return out


def classify_under(ledger, ev):
    """split ledger entries with du > 0 into transition (a press within TRANSITION_MS before the entry's interval end, or inside a TRANS mark) and steady"""
    presses = [e["t"] for e in ev if e["kind"] == "PRESS"]
    trans, open_t = [], None
    for e in ev:
        if e["kind"] == "MARK" and e["text"].startswith("TRANS begin"): open_t = e["t"]
        if e["kind"] == "MARK" and e["text"].startswith("TRANS end") and open_t is not None: trans.append((open_t, e["t"])); open_t = None
    if open_t is not None: trans.append((open_t, 1 << 60))
    res = []
    for x in ledger:
        if x["du"] <= 0: continue
        by_press = any(x["t_prev"] - TRANSITION_MS <= p <= x["t"] for p in presses)
        by_mark = any(a <= x["t"] and x["t_prev"] <= b for a, b in trans)
        res.append({**x, "transition": by_press or by_mark})
    return res


class Tracker:
    """last known value of every must-stay-zero counter, across windows and gates: a store is only seen when the firmware writes the word, so a counter that never moves is
    never seen (quiet), and its first store afterwards is an event"""

    def __init__(self, st=None): self.st = st or {}

    def update(self, cap, gate_t):
        """events for the must-stay-zero counters of one capture. A rise is an event (hard for HARD names); a fall is a reset (a new track clears the per-track counters: soft, with the value it fell from)"""
        out = []
        for r in field_results(cap):
            name = r["field"].split(".", 1)[1]
            if name not in HARD + SOFT: continue
            e = self.st.setdefault(name, {"last": None, "quiet": 0})
            if not r["seen"]:
                e["quiet"] += 1; continue
            steps = []                                                  # (from, to, where)
            if r["v1"] is not None:
                if e["last"] is not None and r["v1"] != e["last"]: steps.append((e["last"], r["v1"], "before the window"))
                elif e["last"] is None and e["quiet"] > 0 and r["v1"]: steps.append((0, r["v1"], f"first store after {e['quiet']} quiet window(s)"))
                if r["v2"] != r["v1"]: steps.append((r["v1"], r["v2"], "inside the window"))
            elif e["last"] is not None and r["v2"] != e["last"]: steps.append((e["last"], r["v2"], "since the last window"))
            elif e["last"] is None and e["quiet"] > 0: steps.append((0, r["v2"], f"first store after {e['quiet']} quiet window(s)"))
            e["last"] = r["v2"]
            for a, b, where in steps:
                rise = b > a
                out.append({"t": gate_t, "field": name, "hard": rise and name in HARD, "reset": not rise, "what": f"{a} -> {b} {where}" + ("" if rise else " (reset: a new track clears it)"), "stores": r["stores"], "cap": cap["cap"]})
        return out


def analyse(ev, tracker=None, ledger_carry=None):
    """per-gate summary dict from parsed (attached) events"""
    caps = build_caps(ev)
    tracker = tracker or Tracker()
    gates = {}
    ledger = port_ledger(ev, ledger_carry)
    under = classify_under(ledger, ev)
    by = lambda g: gates.setdefault(g, {"caps": 0, "anoms": [], "dec": [], "under_steady": 0, "under_trans": 0, "under_list": [], "t0": None, "t1": None, "frozen": 0, "rate": None, "tracks": []})
    for e in ev:
        if e["gate"]:
            g = by(e["gate"]); g["t0"] = e["t"] if g["t0"] is None and e["t"] else g["t0"]; g["t1"] = e["t"] or g["t1"]
    rate = 44100
    for cid, c in caps.items():
        g = by(c["gate"]); g["caps"] += 1
        r = track_rate(c)
        if r: rate = r
        for a in tracker.update(c, c["t2"]): g["anoms"].append(a)
        d = dec_per_block(c)
        if d and c["group"] in ("DEC", "TRKDEC"):
            secs = cap_seconds(c)
            g["dec"].append({"cap": cid, "us": d[0], "blocks": d[1], "rate": rate, "pct": 100.0 * d[0] / budget_us(rate), "t": c["t2"], "bps": d[1] / secs if secs else None,
                             "load": 100.0 * d[0] * d[1] / (secs * 1e6) if secs else None})            # load: the share of wall time spent in decode blocks (blocks per second x us per block)
        if c["group"] == "TRKDEC":
            tot = fval(c, "np.total")
            g["tracks"].append({"cap": cid, "us": d[0] if d else None, "pct": 100.0 * d[0] / budget_us(rate) if d else None, "rate": rate, "length_s": (tot["v2"] / rate if tot and tot["seen"] else None)})
        if c["group"] in ("DEC", "TRKDEC") and "p1" in c and "p2" in c and c["p2"]["slots"] == c["p1"]["slots"]: g["frozen"] += 1
    for u in under:
        g = by(u["gate"] or "?")
        g["under_trans" if u["transition"] else "under_steady"] += u["du"]
        g["under_list"].append({"t": u["t"], "du": u["du"], "transition": u["transition"], "label": u["label"]})
    return gates, tracker, ledger


def verdict(name, g):
    hard = [a for a in g["anoms"] if a["hard"]]
    why = []
    if hard: why.append("hard counter moved: " + ", ".join(f"{a['field']} ({a['what']})" for a in hard))
    if g["under_steady"]: why.append(f"{g['under_steady']} steady-state under-run(s)")
    if g["frozen"] >= 2: why.append("window slots frozen in 2+ windows")
    if name == "baseline": why = [w for w in why if not w.startswith("hard")]            # the baseline defines the reference: movers in it are reported, not failed
    return ("FAIL", why) if why else ("PASS", [])


def fmt_ts(ms): return time.strftime("%H:%M:%S", time.localtime(ms / 1000)) if ms else "?"


def print_report(gates, only=None):
    for name, g in gates.items():
        if not name or (only and name not in only): continue
        v, why = verdict(name, g)
        print(f"== {name}: {v}  {fmt_ts(g['t0'])}-{fmt_ts(g['t1'])}  captures {g['caps']}  under-runs steady {g['under_steady']} / transition {g['under_trans']}")
        for w in why: print("   why:", w)
        if g["dec"]:
            us = [d["us"] for d in g["dec"]]; pc = [d["pct"] for d in g["dec"]]
            ld = [d["load"] for d in g["dec"] if d["load"] is not None]
            if ld: print(f"   decode share of wall time: min {min(ld):.1f} avg {sum(ld) / len(ld):.1f} max {max(ld):.1f} %; blocks/s {sum(d['bps'] for d in g['dec']) / len(g['dec']):.1f}")
            print(f"   dec_us per block: min {min(us):.0f} avg {sum(us) / len(us):.0f} max {max(us):.0f} us = {min(pc):.1f} / {sum(pc) / len(pc):.1f} / {max(pc):.1f} % of the block budget ({len(us)} windows)")
        for a in g["anoms"]: print(f"   {'HARD' if a['hard'] else 'reset' if a.get('reset') else 'soft'} {fmt_ts(a['t'])} {a['field']}: {a['what']} (stores {a['stores']}, {a['cap']})")
        for u in g["under_list"]: print(f"   under-run {fmt_ts(u['t'])} +{u['du']} ({'transition' if u['transition'] else 'STEADY'}, {u['label']})")
        if g["tracks"]:
            ok = [t for t in g["tracks"] if t["us"] is not None]
            if ok:
                w = max(ok, key=lambda t: t["us"])
                print(f"   tracks measured {len(ok)}; worst {w['cap']}: {w['us']:.0f} us/block = {w['pct']:.1f} % of budget (rate {w['rate']}, length {w['length_s'] and round(w['length_s'])} s)")


def stage_table(caps):
    """the stage_report table from STG0..2 captures of the same gate (last three)"""
    stg = [c for c in caps.values() if c["group"].startswith("STG")][-3:]
    if len(stg) < 3: return []
    res = []
    for c in stg:
        r = {"seconds": cap_seconds(c) or 0.0, "warn": []}
        for x in field_results(c):
            if x["field"] == "mp.dec_blocks": r["blocks"] = x["delta"] or 0
            elif x["delta"] is not None: r[x["field"][3:]] = x["delta"]
        res.append(r)
    try: return SR.table(res)
    except (KeyError, ZeroDivisionError): return []


# ---------------------------------------------------------------- running sessions

def run_session(plan, log_name, dry, timeout_s=None):
    tcl = plan.tcl()
    if dry:
        print(f"# session {log_name}: estimated {plan.est_s:.0f} s")
        print(tcl); return ""
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{log_name}.tcl").write_text(tcl)
    t0 = time.time()
    print(f"[{time.strftime('%H:%M:%S')}] session {log_name}: expect ~{plan.est_s:.0f} s, done around {time.strftime('%H:%M:%S', time.localtime(t0 + plan.est_s))}", flush=True)
    with open(OUT / f"{log_name}.log", "w") as lf:
        p = subprocess.Popen(D.VM + [f"export PATH={D.SC_PATH}:$PATH; cat > /tmp/dbg_run.tcl; system-console --script=/tmp/dbg_run.tcl"], stdin=subprocess.PIPE, stdout=lf, stderr=subprocess.STDOUT, text=True)
        try:
            p.communicate(tcl, timeout=timeout_s or plan.est_s * 1.8 + 90)
        except subprocess.TimeoutExpired:
            p.kill(); print("session timed out and was killed", flush=True)
    return (OUT / f"{log_name}.log").read_text()


def session_ok(text, gate):
    return f"gate:{gate}:end" in text and "ABORT" not in text


def next_log_name(gate):
    OUT.mkdir(parents=True, exist_ok=True)
    n = 1
    while (OUT / f"{gate}_{n}.log").exists(): n += 1
    return f"{gate}_{n}"


def execute(plan, dry, retry=2):
    """run a session, retrying only when nothing at all was done (the first system-console call after a gap can fail before anything runs)"""
    name = next_log_name(plan.gate)
    for k in range(retry + 1):
        text = run_session(plan, name if k == 0 else f"{name}_r{k}", dry)
        if dry or session_ok(text, plan.gate): return text
        if ("ABORT" in text and "no debug port answer" not in text) or "PRESS" in text: break      # something already happened: never repeat presses blindly (a first call that cannot reach the port is retried as a new session)
        print("session produced nothing usable, retrying", flush=True)
    print(text[-1500:])
    raise SystemExit(f"session {name} failed (see {OUT}/{name}.log); stopping without further button presses")


# ---------------------------------------------------------------- the gates

def new_plan(gate, a, n0=0): return Plan(gate, a.elf, a.header, n0)


def gate_window(a, gate, win=10.0):
    p = new_plan(gate, a); p.begin("2-minute clean window")
    for g in ROTATION: p.cap(g, 1.0, win)
    for g in ("STG0", "STG1", "STG2"): p.cap(g, 1.0, win)
    p.end(); return p


def gate_tempo(a, target):
    st = MenuState(*(json.loads((OUT / "menu.json").read_text()) if (OUT / "menu.json").exists() else (0, 0)))
    p = new_plan("tempo" + target.replace(".", ""), a); p.begin(f"tempo {target}x")
    tempo_plan(p, st, target)
    for _ in range(3):
        for g in ("DEC", "ERR", "POLY", "MISC"): p.cap(g, 1.0, 11.0)
    p.end()
    return p, st


def gate_restore(a):
    st = MenuState(*(json.loads((OUT / "menu.json").read_text()) if (OUT / "menu.json").exists() else (0, 0)))
    p = new_plan("tempo100", a); p.begin("back to 1.00x")
    tempo_plan(p, st, "1.00", settle_s=8)
    p.cap("DEC", 1.0, 8.0); p.cap("MISC", 1.0, 5.0)
    p.end(); return p, st


def gate_maxprobe(a):
    """steady play, then a short seek, a long seek, a next-track and a previous-track press, each with a MAXP capture: a window in which dec_max_cyc was stored shows the new maximum (the rise is attributed to that action)"""
    p = new_plan("maxprobe", a); p.begin("what raises MP DEC MAX and the governor counters (fresh boot expected)")
    p.mark("steady play"); p.cap("MAXP", 1.0, 20.0)
    for label, keys, hold in (("seek +5", ["right"], 500), ("seek ~+50", ["right"], 2500), ("seek ~-50", ["left"], 2500)):
        p.mark(f"action: {label}"); c = p.arm("MAXP"); p.press(keys, hold, 2500); p.read(c, 1); p.sleep(6000); p.read(c, 2)
    for label, key in (("next track", "right"), ("previous track", "left")):
        p.mark(f"action: {label}"); c = p.arm("MAXP"); p.press([key], 120, 600); p.read(c, 1); p.sleep(8000); p.read(c, 2)
    p.mark("steady play again"); p.cap("MAXP", 1.0, 20.0)
    p.end(); return p


def maxprobe_summary(text):
    """one line per capture window: which fields were stored (a rise or an entry) and the values; marks give the action"""
    ev = attach_gates(parse_log(text)); caps = build_caps(ev); mark = ""; lines = []
    for e in ev:
        if e["kind"] == "MARK" and not e["text"].startswith("gate:"): mark = e["text"]
        elif e["kind"] == "WATCH" and e["phase"] == "2" and e["cap"] in caps:
            parts = []
            for r in field_results(caps[e["cap"]]):
                parts.append(f"{r['field'].split('.')[1]}=" + (f"{r['v2']}" + (f" (+{r['delta']})" if r["delta"] else "") + f" [{r['stores']} stores]" if r["seen"] else "no store"))
            lines.append(f"{mark:28s} " + "; ".join(parts))
    return lines


def gate_resync_chunk(a, n, k0):
    p = new_plan("resyncwalk", a); p.begin(f"resyncs per track, tracks {k0}..{k0 + n - 1}")
    for k in range(n):
        p.mark(f"track +{k0 + k}"); p.press(["right"], 120, 400); c = p.arm("RSY"); p.sleep(3500); p.read(c, 1); p.sleep(3000); p.read(c, 2)
    p.end(); return p


def resync_lines(text):
    lines = []
    for l in maxprobe_summary(text): lines.append(l)
    return lines


def state_from_tempo_idx(idx, st):
    """the menu state the Pocket is really in, from the firmware's mp.tempo_idx (readable, unlike the screen): 2 is normal 1.00x (mode 0); 3..7 is the stretch speed index + 3 (mode 2).
    Any other value (pitch mode, unknown) keeps the remembered state `st`. -> a new MenuState"""
    if idx == 2:
        return MenuState(0, st.sel)
    if idx is not None and 3 <= idx <= 7:
        return MenuState(2, idx - 3)
    return MenuState(st.mode, st.sel)


def read_tempo_idx(a):
    """one short session: the value of mp.tempo_idx on the Pocket now, or None when it cannot be read"""
    p = new_plan("tempo_probe", a); p.begin("read the tempo index"); p.cap("MISC", 0.5, 1.0); p.end()
    text = execute(p, False)
    for c in build_caps(attach_gates(parse_log(text))).values():
        if c["group"] == "MISC":
            r = {x["field"]: x for x in field_results(c)}.get("mp.tempo_idx")
            return r["v2"] if r and r["seen"] else None
    return None


def sync_menu(a):
    """re-learn the menu state from the Pocket before a tempo gate: a remembered state that went stale (a run stopped half-way, the owner changed the tempo) no longer sends R04 to the wrong row"""
    st = MenuState(*(json.loads((OUT / "menu.json").read_text()) if (OUT / "menu.json").exists() else (0, 0)))
    new = state_from_tempo_idx(read_tempo_idx(a), st)
    save_menu(new)
    return st, new


def save_menu(st): (OUT / "menu.json").write_text(json.dumps([st.mode, st.sel]))


def gate_seek_a(a):
    p = new_plan("seek", a); p.begin("seeks inside the track")
    seq = [("seek +5 (hold 0.5 s)", ["right"], 500), ("seek +5 again", ["right"], 500), ("seek -5", ["left"], 500), ("seek ~+15", ["right"], 1100), ("seek ~-15", ["left"], 1100),
           ("seek ~+50", ["right"], 2500), ("seek ~-50", ["left"], 2500), ("select+right (+1 s)", ["select", "right"], 120), ("select+left (-1 s)", ["select", "left"], 120),
           ("long left hold (to the start)", ["left"], 4600)]
    for label, keys, hold in seq:
        p.mark(f"seek action: {label}")
        c = p.arm("SEEK"); p.press(keys, hold, 2500); p.read(c, 2); p.sleep(3000)
    p.end(); return p


def gate_seek_b(a, n0=0):
    p = new_plan("seekb", a, n0); p.begin("seek near the end then natural track boundaries (gapless_next / drain_next)")
    for k in range(2):
        p.mark("TRANS begin boundary")
        p.land(14, "right")
        c = p.arm("BND"); p.sleep(1000); p.read(c, 1); p.sleep(24000); p.read(c, 2)
        p.mark("TRANS end")
    p.cap("ERR", 1.0, 6.0); p.cap("POLY", 1.0, 6.0)
    p.end(); return p


def gate_acct(a, n0=0):
    p = new_plan("acct", a, n0); p.begin("acct_bad around landings near the end and natural boundaries")
    for k in range(3):
        p.mark("ACC begin boundary")
        p.land(14, "right")
        c = p.arm("ACC"); p.sleep(1000); p.read(c, 1); p.sleep(24000); p.read(c, 2)
        p.mark("ACC end boundary")
    p.cap("ERR", 1.0, 6.0)
    p.end(); return p


def gate_posw(a, n=30):
    p = new_plan("posw", a); p.begin("position/total over a whole track")
    for k in range(n):
        p.mark(f"POSW sample {k}")
        p.cap("POS", 1.0, 1.0); p.sleep(5000)
    p.end(); return p


def gate_album_chunk(a, n_tracks, first):
    p = new_plan("album", a, 0); p.begin(f"next across the album, {n_tracks} tracks")
    if first: p.cap("TRKDEC", 1.0, 6.0)
    for k in range(n_tracks):
        p.press(["right"], 120, 400)
        p.probe(f"next{k}")
        p.cap("TRKDEC", 1.5, 6.0)
    p.end(); return p


def gate_album_prev(a, n):
    p = new_plan("albump", a); p.begin(f"previous x{n}")
    for k in range(n):
        p.press(["left"], 120, 400); p.probe(f"prev{k}"); p.cap("TRKDEC", 1.5, 6.0)
    p.end(); return p


def gate_soak_chunk(a, rotations):
    p = new_plan("soak", a); p.begin(f"soak chunk of {rotations} rotations")
    for _ in range(rotations):
        for g in ROTATION: p.cap(g, 1.0, 7.0)
    p.end(); return p


def last_events(logfile):
    return attach_gates(parse_log(Path(logfile).read_text()))


def abort_checks(ev):
    return [e["text"] for e in ev if e["kind"] == "ABORT"]


def load_all_events():
    ev = []
    for f in sorted(OUT.glob("*.log"), key=lambda p: p.stat().st_mtime):
        if "_r" in f.stem.split("_", 1)[-1]: continue
        ev += attach_gates(parse_log(f.read_text(), f.stem + ":"))
    return ev


def tracker_path(): return OUT / "tracker.json"


def verify_nav(text, target):
    """the NAV capture of a tempo session: tempo_idx stored with the expected value"""
    ev = attach_gates(parse_log(text))
    caps = build_caps(ev)
    for c in caps.values():
        if c["group"] == "NAV":
            r = {x["field"]: x for x in field_results(c)}
            ti = r["mp.tempo_idx"]
            return ti["seen"] and ti["v2"] == TARGETS[target][2], ti
    return False, None


SOAK_COLS = ["elapsed_s", "t_local", "gen", "pos_s", "rate", "dec_us_per_block", "pct_budget", "blocks", "under_du", "slots_delta"] + \
            [f.split(".")[1] for g in ("ERR", "POLY", "TRK", "MISC") for f in GROUPS[g]] + [f.split(".")[1] + "_n" for g in ("ERR", "POLY", "TRK", "MISC") for f in GROUPS[g]]


def soak_rows(ev, t_start_ms):
    """one wide row per rotation (six consecutive captures of ROTATION)"""
    caps = list(build_caps(ev).values())
    ledger = {}
    for x in port_ledger(ev): ledger.setdefault(x["label"].rsplit(".", 1)[0] if x["label"].count(".") >= 2 else "", 0); ledger[x["label"].rsplit(".", 1)[0]] = ledger.get(x["label"].rsplit(".", 1)[0], 0) + x["du"]
    rows, i = [], 0
    while i + len(ROTATION) <= len(caps):
        rot = caps[i:i + len(ROTATION)]
        if tuple(c["group"] for c in rot) != ROTATION: i += 1; continue
        i += len(ROTATION)
        row = {"elapsed_s": round((rot[-1]["t2"] - t_start_ms) / 1000), "t_local": fmt_ts(rot[-1]["t2"])}
        under = 0
        for c in rot:
            under += sum(v for k, v in ledger.items() if k.startswith(c["cap"]))
            for r in field_results(c):
                n = r["field"].split(".", 1)[1]
                if n in SOAK_COLS: row[n] = r["v2"] if r["seen"] else ""
                if n + "_n" in SOAK_COLS: row[n + "_n"] = r["stores"]
        d = dec_per_block(rot[0]); rate = track_rate(rot[4]) or 44100
        pos = fval(rot[4], "np.pos")
        row.update({"gen": row.get("cur_gen", ""), "pos_s": round(pos["v2"] / rate) if pos and pos["seen"] else "", "rate": rate, "under_du": under,
                    "dec_us_per_block": round(d[0]) if d else "", "blocks": d[1] if d else "", "pct_budget": round(100 * d[0] / budget_us(rate), 1) if d else "",
                    "slots_delta": ((rot[0]["p2"]["slots"] - rot[0]["p1"]["slots"]) & 0xFFFF) if "p1" in rot[0] else ""})
        rows.append(row)
    return rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["baseline", "final", "tempo", "tempo-restore", "seek", "album", "soak", "maxprobe", "resyncwalk", "acct", "posw", "report", "sample"])
    ap.add_argument("--elf"); ap.add_argument("--header", default=str(ROOT / "fw2/transport/mp3play.h"))
    ap.add_argument("--target", default="1.25", help="tempo gate: 1.25 or 1.75")
    ap.add_argument("--from-log", nargs="+"); ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--minutes", type=float, default=60.0, help="soak length"); ap.add_argument("--chunk-rotations", type=int, default=9)
    ap.add_argument("--max-tracks", type=int, default=60); ap.add_argument("--tracks", type=int, default=24)
    a = ap.parse_args(argv)
    if a.cmd == "report":
        ev = []
        for f in a.from_log or []: ev += attach_gates(parse_log(Path(f).read_text(), Path(f).stem + ":"))
        gates, tr, _ = analyse(ev)
        print_report(gates)
        for l in stage_table(build_caps(ev)): print(l)
        return 0
    if not a.elf: raise SystemExit("--elf is required")
    OUT.mkdir(parents=True, exist_ok=True)
    if a.cmd in ("baseline", "final"):
        execute(gate_window(a, a.cmd), a.dry_run)
    elif a.cmd == "tempo":
        p, st = gate_tempo(a, a.target)
        text = execute(p, a.dry_run)
        if not a.dry_run:
            ok, ti = verify_nav(text, a.target); save_menu(st)
            print("tempo_idx check:", ok, ti)
    elif a.cmd == "tempo-restore":
        p, st = gate_restore(a); text = execute(p, a.dry_run)
        if not a.dry_run:
            ok, ti = verify_nav(text, "1.00"); save_menu(st); print("tempo_idx check:", ok, ti)
    elif a.cmd == "seek":
        execute(gate_seek_a(a), a.dry_run); execute(gate_seek_b(a), a.dry_run)
    elif a.cmd == "maxprobe":
        text = execute(gate_maxprobe(a), a.dry_run)
        if not a.dry_run:
            for l in maxprobe_summary(text): print(l)
    elif a.cmd == "posw":
        text = execute(gate_posw(a), a.dry_run)
        if not a.dry_run:
            for l in maxprobe_summary(text): print(l)
    elif a.cmd == "acct":
        execute(gate_acct(a), a.dry_run)
    elif a.cmd == "resyncwalk":
        k0 = 1
        while k0 <= a.tracks:
            n = min(8, a.tracks - k0 + 1)
            text = execute(gate_resync_chunk(a, n, k0), a.dry_run)
            if a.dry_run: break
            for l in resync_lines(text): print(l, flush=True)
            k0 += n
    elif a.cmd == "album":
        first, seen_sig, n = True, [], 0
        while n < a.max_tracks:
            text = execute(gate_album_chunk(a, 8, first), a.dry_run)
            if a.dry_run: break
            sigs = []
            for c in build_caps(attach_gates(parse_log(text))).values():
                t = fval(c, "np.total"); r = fval(c, "np.rate")
                sigs.append((t["v2"] if t and t["seen"] else None, r["v2"] if r and r["seen"] else None))
            seen_sig += sigs; n += 8; first = False
            if len(seen_sig) > 3 and seen_sig[0] in seen_sig[3:]: print("the album wrapped: whole album walked"); break
        execute(gate_album_prev(a, 3), a.dry_run)
    elif a.cmd == "soak":
        csvp = OUT / "soak.csv"
        done = 0; t_start = None
        if csvp.exists():
            rows = list(csv.DictReader(csvp.open()))
            if rows: done = int(rows[-1]["elapsed_s"])
        meta = OUT / "soak_start.json"
        if meta.exists(): t_start = json.loads(meta.read_text())["t_start_ms"]
        else:
            t_start = int(time.time() * 1000); meta.write_text(json.dumps({"t_start_ms": t_start}))
        while done < a.minutes * 60 and not a.dry_run:
            text = execute(gate_soak_chunk(a, a.chunk_rotations), False)
            ev = attach_gates(parse_log(text)); rows = soak_rows(ev, t_start)
            new = not csvp.exists()
            with csvp.open("a", newline="") as fh:
                w = csv.DictWriter(fh, fieldnames=SOAK_COLS); 
                if new: w.writeheader()
                for r in rows: w.writerow({k: r.get(k, "") for k in SOAK_COLS})
            done = rows[-1]["elapsed_s"] if rows else done
            print(f"soak: {done} s of {a.minutes * 60:.0f} s", flush=True)
            if sum(1 for c in build_caps(ev).values() if c["group"] == "DEC" and "p1" in c and c["p2"]["slots"] == c["p1"]["slots"]) >= 2:
                raise SystemExit("window slots frozen in two DEC windows: the Pocket may have stopped; stopping")
        if a.dry_run: execute(gate_soak_chunk(a, 1), True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
