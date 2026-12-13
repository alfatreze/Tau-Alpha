#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""tools/dbg/pocket_dbg.py against the real RTL: the packing and decoding must agree with tau_dbg_port.sv and tau_dbg_watch.sv bit for bit."""
import subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/dbg"))
import pocket_dbg as d

fails = 0
def check(ok, what):
    global fails
    if not ok:
        fails += 1; print("FAIL", what)
    else:
        print("ok  ", what)

# pure packing
check(d.pad_bits(["A", "start"]) == 0x8010, "A + start = 0x8010")
check(d.pack_port_src(0x8010, True, False) == 0x18010, "port source packing")
check(d.pack_port_src(0, False, True) == 0x20000, "clear bit is bit 17")
src = d.pack_watch_src([0x20000100, None, 0x40])
check((src & ((1 << 30) - 1)) == 0x20000100 >> 2 and ((src >> 60) & ((1 << 30) - 1)) == 0x40 >> 2 and (src >> 120) == 0b101, "watch source packing")
try:
    d.pack_watch_src([0x41]); check(False, "unaligned watch address refused")
except ValueError:
    check(True, "unaligned watch address refused")
try:
    d.pack_watch_src([0] * 5); check(False, "more than 4 slots refused")
except ValueError:
    check(True, "more than 4 slots refused")

# against the RTL
with tempfile.TemporaryDirectory() as t:
    vvp = Path(t) / "l.vvp"
    subprocess.run(["iverilog", "-g2012", "-o", str(vvp), str(ROOT / "sim/tb_dbg_layout.sv"), str(ROOT / "src/fpga/core/tau_dbg_port.sv"), str(ROOT / "src/fpga/core/tau_dbg_watch.sv")], check=True)
    out = subprocess.run(["vvp", str(vvp)], capture_output=True, text=True, check=True).stdout
vals = {l.split()[0]: int(l.split()[1], 16) for l in out.splitlines() if l.split() and l.split()[0] in ("PORTSRC", "PORT", "WATCHSRC", "WATCH")}
check(vals["PORTSRC"] == d.pack_port_src(0x8010, True, False), "RTL source word equals the packed port source")
p = d.decode_port_probe(vals["PORT"])
check(p["keys"] == 0x8011 | 0x0010 and p["override"], f"keys as the CPU sees them (real 0x0011 OR override 0x8010 = 0x8011): {p['keys']:#06x}")
check(p["busy_cycles"] == 10, f"busy cycles 10: {p['busy_cycles']}")
check(p["slots"] == 8, f"slots since the clear 8: {p['slots']}")
check(p["underruns"] == 2, f"two under-run edges: {p['underruns']}")
check(p["cycles"] > 10, "cycle counter runs")
check(vals["WATCHSRC"] == d.pack_watch_src([0x20000100, None, 0x40]), "RTL watch source equals the packed watch source")
w = d.decode_watch_probe(vals["WATCH"])
check(w[0]["value"] == 0xCAFEF0EE and w[0]["vmask"] == 0xF and w[0]["count"] == 2, f"slot 0: word then byte store merged: {w[0]}")
check(w[2]["value"] == 0x00AB0000 and w[2]["vmask"] == 0x4 and w[2]["count"] == 1, f"slot 2: one byte-lane store: {w[2]}")
check(w[1] == {"value": 0, "vmask": 0, "count": 0} and w[3] == {"value": 0, "vmask": 0, "count": 0}, "disabled slots read zero")
check(d.mp_dec_avg_us(66_666_667, 100) is not None and abs(d.mp_dec_avg_us(66_666_667, 1) - 1e6) < 1, "busy-per-slot conversion")

# B-1205: the probe is wider than 64 bits and Tcl's `format %x` keeps only the low 64 (hardware: busy cycles read as their low 16 bits, slots 0, under-runs 0).
# Run the generated read lines through a real Tcl with a stub that returns the RTL's 129-bit probe and the 208-bit watch probe; they must round-trip.
import shutil
if shutil.which("tclsh"):
    def tcl_roundtrip(read_line, proc, value, base=0):
        o = subprocess.run(["tclsh"], input=f"proc {proc} {{}} {{return {value}}}\n{read_line}\n", capture_output=True, text=True, check=True).stdout
        return int(o.split()[1], base)
    check(vals["PORT"] >> 64 != 0, "the RTL port probe really is wider than 64 bits (test is meaningful)")
    check(tcl_roundtrip(d.PORT_READ_TCL, "dbg_read_port", vals["PORT"]) == vals["PORT"], "port probe survives the Tcl read line (129 bits)")
    check(tcl_roundtrip(d.WATCH_READ_TCL, "dbg_read_watch", vals["WATCH"]) == vals["WATCH"], "watch probe survives the Tcl read line (208 bits)")
    old = "puts [format {PORT %x} [dbg_read_port]]"
    check(tcl_roundtrip(old, "dbg_read_port", vals["PORT"], 16) != vals["PORT"], "mutant: the old format %x line loses the upper bits (the hardware defect)")
else:
    print("skip  tclsh not found: Tcl read-line round trip not run")

# the Tcl generator runs without hardware
import io, contextlib
b = io.StringIO()
with contextlib.redirect_stdout(b):
    d.main(["press", "a", "start", "--hold", "100", "--dry-run"])
check("dbg_write_port 98320" in b.getvalue() and "after 100" in b.getvalue(), "press --dry-run prints the Tcl")
print("PASSED" if fails == 0 else f"FAIL {fails}")
sys.exit(1 if fails else 0)
