#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Mera per-stage timing over the JTAG watch (B-1219): reads the Diagnostic Build's mp.st_* stage counters (fw2/transport/mp3play.h, fw2/decode/mp3v2/mera_stages.h)
and prints microseconds per 1152-pair block per stage, the share of the whole mp3d_step, instructions per block and CPI.

The watch holds 4 words, so the nine counters are read in three captures of the same length, back to back inside ONE system-console session (a session alone takes
~20 s to start): each capture watches mp.dec_blocks and three counters, waits 3 s for every field to be stored once, reads, waits SECONDS, reads again. The three
captures are three different stretches of the track: each row is that window's own per-block average, so play one steady track (no seek, no pause) throughout.

  stage_report.py --elf fw2.elf [SECONDS] [--dry-run]       run the three captures (default 30 s each; under 60 s: the port's cycle counter wraps at ~64 s)
  stage_report.py --elf fw2.elf --from-log OUT.txt          the table from a saved system-console output (lines "W1_g / P1_g / W2_g / P2_g <value>")

Scale: every st_* field counts units of 64 CPU cycles (0.96 us at 66.67 MHz), st_instr units of 64 retired instructions; the sums wrap after ~68 minutes of decoding,
so a window delta is never ambiguous. The ELF must be a DIAG=1 build (pocket_dbg.resolve_watch refuses a st_* field mp does not have).
Rows: step = every mp3d_step (decode_avg's dec_us counts block steps only); outside = step - the frame call (refill, ring copy, sync, confirmation, trim); front A =
the frame call - the five stages below (header, side info, main data, scale factors, bands, reservoir); front B = Huffman + requantisation; front C = stereo + reorder;
antialias; IMDCT (without the antialias); DCT32 + unit glue (18 slots: DCT32, push, start, finish, PCM read)."""
import argparse, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent))
import pocket_dbg as D

CLK_HZ = 66_666_667
UNIT = 64
GROUPS = (("st_step", "st_instr", "st_outside"), ("st_fa", "st_fb", "st_fc"), ("st_alias", "st_imdct", "st_dct"))
ROWS = (("outside the decoder", "st_outside"), ("front A (header, side info, scale factors)", "st_fa"), ("front B (Huffman + requantise)", "st_fb"),
        ("front C (stereo, reorder)", "st_fc"), ("antialias", "st_alias"), ("IMDCT", "st_imdct"), ("DCT32 + unit glue", "st_dct"))


def tcl_lines(addr_groups, seconds):
    out = []
    for g, addrs in enumerate(addr_groups):
        out += [f"dbg_write_watch {D.pack_watch_src(addrs)}", f"dbg_write_port {D.pack_port_src(0, False, True)}", "after 5", f"dbg_write_port {D.pack_port_src(0, False, False)}",
                "after 3000", f"puts \"W1_{g} [dbg_read_watch]\"", f"puts \"P1_{g} [dbg_read_port]\"",
                f"after {int(seconds * 1000)}", f"puts \"W2_{g} [dbg_read_watch]\"", f"puts \"P2_{g} [dbg_read_port]\""]
    return out


def parse_output(text):
    """{label: int} for the W1_g / P1_g / W2_g / P2_g lines"""
    got = {}
    for l in text.splitlines():
        p = l.split()
        if len(p) == 2 and p[0][:3] in ("W1_", "W2_", "P1_", "P2_"):
            got[p[0]] = D.parse_probe(p[1])
    return got


def deltas(got, groups=GROUPS):
    """per group: {'blocks', 'seconds', field: delta, 'warn': [...]}; raises if a capture is missing"""
    res = []
    for g, fields in enumerate(groups):
        for k in ("W1", "W2", "P1", "P2"):
            if f"{k}_{g}" not in got: raise SystemExit(f"capture {g}: no {k}_{g} line in the output")
        w1, w2 = D.decode_watch_probe(got[f"W1_{g}"]), D.decode_watch_probe(got[f"W2_{g}"])
        p1, p2 = D.decode_port_probe(got[f"P1_{g}"]), D.decode_port_probe(got[f"P2_{g}"])
        r = {"seconds": ((p2["cycles"] - p1["cycles"]) & 0xFFFFFFFF) / CLK_HZ, "warn": []}
        for i, f in enumerate(("dec_blocks",) + tuple(fields)):
            if w1[i]["vmask"] != 0xF or w2[i]["vmask"] != 0xF: r["warn"].append(f"mp.{f}: not stored as a whole word in the window (bytes seen {w1[i]['vmask']:04b} / {w2[i]['vmask']:04b}): is it playing an MP3 on a DIAG=1 build?")
            r["blocks" if f == "dec_blocks" else f] = (w2[i]["value"] - w1[i]["value"]) & 0xFFFFFFFF
        res.append(r)
    return res


def table(res, clk=CLK_HZ):
    """the report lines from deltas(): us per block per stage, % of the step, instructions per block, CPI"""
    per = {}
    for r in res:
        for k, v in r.items():
            if k.startswith("st_"): per[k] = (v / r["blocks"] if r["blocks"] else float("nan"), r["blocks"])
    us = lambda k: per[k][0] * UNIT / clk * 1e6
    step = us("st_step")
    lines = [f"windows: " + ", ".join(f"{r['seconds']:.1f} s / {r['blocks']} blocks" for r in res), f"{'stage':44s} {'us/block':>9s} {'% of step':>9s}"]
    tot = 0.0
    for name, k in ROWS:
        tot += us(k)
        lines.append(f"{name:44s} {us(k):9.0f} {100 * us(k) / step:8.1f} %")
    lines.append(f"{'sum of the stages (three windows)':44s} {tot:9.0f} {100 * tot / step:8.1f} %")
    lines.append(f"{'whole mp3d_step (st_step)':44s} {step:9.0f} {100.0:8.1f} %")
    ins = per["st_instr"][0] * UNIT
    lines.append(f"instructions per block {ins:,.0f}; CPI {per['st_step'][0] / per['st_instr'][0]:.2f} (cycles / instructions of the same window)")
    for r in res: lines += ["warning: " + w for w in r["warn"]]
    return lines


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("seconds", type=float, nargs="?", default=30.0)
    ap.add_argument("--elf", required=True)
    ap.add_argument("--header", default=str(Path(__file__).resolve().parents[2] / "fw2/transport/mp3play.h"))
    ap.add_argument("--from-log", help="a saved system-console output instead of a run")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    if not 0 < a.seconds < 60: raise SystemExit("SECONDS must be under 60: the port's cycle counter wraps at ~64 s")
    if a.from_log:
        text = Path(a.from_log).read_text()
    else:
        groups = [[D.resolve_watch("mp." + f, a.elf, a.header) for f in ("dec_blocks",) + g] for g in GROUPS]
        print(f"three captures of {a.seconds:.0f} s (about {3 * (a.seconds + 3) + 20:.0f} s in all): keep one track playing", flush=True)
        text = D.run_tcl(D.tcl_for(tcl_lines(groups, a.seconds)), a.dry_run)
        if not text: return 0
    for l in table(deltas(parse_output(text))): print(l)
    return 0


if __name__ == "__main__":
    sys.exit(main())
