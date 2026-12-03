#!/usr/bin/env python3
"""Mera WP-20 follow-up: the window unit's BUSY time in the cycle model (tools/mp3_v2_measure/rvprof.c --unit-*, tools/mp3v2/cycle_model.py; HOST MODEL ONLY).

The unit (src/fpga/core/tau_mp3_poly.sv) is busy 4,691 clocks per slot after a go (two channels x (97 + 73 + 15 x 145) + 1; ABI doc section 7) and 1,025 after a clear,
on the SoC clock, which is also the CPU's clock (tau_soc.v: u_poly and the VexRiscv both take .clk(clk)). rvprof models it on the stub's RAM registers (the same register
layout in Mera's backend_rv32_regs.h and Helix's poly_stub.c): a store of go (CTL bit 1) or clear (bit 0) makes the unit busy for N model cycles; a load of ST while it is
busy stalls the CPU until it is done (the firmware's busy-wait, without its spin instructions). N = 4,691 / F, F the model-to-Pocket factor of the run (the model's cycles
are multiplied by F afterwards, the unit's clocks are real clocks).
Checks: (1) no option = a unit that never reports busy = the old numbers exactly; (2) the busy model leaves instructions and caches alone and adds exactly the reported
wait; (3) Mera waits; (4) mono waits more per slot than stereo (one DCT32 per slot instead of two to hide the unit); (5) the firmware never pushes while busy;
(6) the RTL figure; (7) on the library (if present): Helix's calibration still inside its band with the busy model."""
import re, subprocess, sys, tempfile
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/mp3v2"))
import cycle_model as CM, decode_check as D
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)), flush=True)
    if not ok: fails += 1


def rv(elf, data, extra):
    with tempfile.TemporaryDirectory() as td:
        inp = Path(td) / "in"; inp.write_bytes(data)
        r = subprocess.run([str(CM.rvprof_bin()), str(elf), str(inp), str(Path(td) / "p"), "--cache", *extra], capture_output=True, text=True)
    m = re.search(r"\[instr (\d+) cycles\(model\) (\d+) .*imiss (\d+) dmiss (\d+)", r.stderr)
    u = re.search(r"\[unit gos (\d+) clears (\d+) wait (\d+) clear_wait (\d+) idle (\d+) busy_pushes (\d+)\]", r.stderr)
    return dict(rc=r.returncode, err=r.stderr[-300:], instr=int(m.group(1)) if m else -1, cyc=int(m.group(2)) if m else -1, im=int(m.group(3)) if m else -1,
                dm=int(m.group(4)) if m else -1, unit=tuple(map(int, u.groups())) if u else None)


# (6) the RTL figure the model uses, re-derived from the sequencer, and the clock relation
sv = (ROOT / "src/fpga/core/tau_mp3_poly.sv").read_text()
per_macro = lambda nmac: 5 + 3 * nmac + 1                   # TAPS, RAM_LO, LATCH_LO, RAM_HI, LATCH_HI; 3 states per MAC (A, B, C); NEXT
per_ch = (8 * per_macro(2) + 1) + (8 * per_macro(1) + 1) + 15 * (8 * per_macro(4) + 1)   # group 0, group 16, 15 groups; +1 = STORE
check("RTL sequencer: busy per slot = 2 x %d + 1 (S_DONE) = %d = cycle_model.UNIT_BUSY_CLK" % (per_ch, 2 * per_ch + 1), 2 * per_ch + 1 == getattr(CM, "UNIT_BUSY_CLK", None),
      getattr(CM, "UNIT_BUSY_CLK", None))
check("RTL: the MAC counts per group are those of the derivation (nmac_m1 = 1 / 0 / 3)", "nmac_m1 = g0 ? 4'd1 : (g16 ? 4'd0 : 4'd3)" in sv)
soc = (ROOT / "src/fpga/core/tau_soc.v").read_text()
check("tau_soc.v: the unit runs on the CPU's clock (u_poly .clk(clk), VexRiscv .clk (clk))",
      re.search(r"tau_mp3_poly\s*(?:#\(.*?\)\s*)?u_poly \(\s*\.clk\(clk\)", soc) is not None and re.search(r"VexRiscv cpu \([^;]*?\.clk\s*\(clk\)", soc, re.S) is not None)
check("busy in model cycles = 4,691 / factor (cache 1.15 -> %s, cacheless 1.3 -> %s)" % (CM.unit_busy(CM.F_CACHE) if hasattr(CM, "unit_busy") else "?",
      CM.unit_busy(CM.F_NOCACHE) if hasattr(CM, "unit_busy") else "?"), hasattr(CM, "unit_busy") and CM.unit_busy(CM.F_CACHE) == 4079 and CM.unit_busy(CM.F_NOCACHE) == 3608)

elf = CM.mera_elf()
base = CM.unit_base(elf) if hasattr(CM, "unit_base") else None
check("Mera ELF: the stub's register array is found (mera_rv32_regs)", base is not None, base)
streams = {n: (D.CORPUS / n).read_bytes() for n in ("random_m1_44k_joint.l3", "random_m1_44k_mono.l3")}
for name, data in streams.items():
    old = rv(elf, data, [])
    zero = rv(elf, data, ["--unit-base", hex(base or 0), "--unit-busy", "0", "--unit-clear", "0"])
    busy = rv(elf, data, ["--unit-base", hex(base or 0), "--unit-busy", str(CM.unit_busy(CM.F_CACHE)) if hasattr(CM, "unit_busy") else "4079",
                          "--unit-clear", str(CM.unit_busy(CM.F_CACHE, CM.UNIT_CLEAR_CLK)) if hasattr(CM, "unit_busy") else "891"])
    check("%s: rvprof accepts the unit options" % name, zero["rc"] == 0 and busy["rc"] == 0 and busy["unit"] is not None, (zero["err"], busy["err"]))
    if busy["unit"] is None: continue
    # (1) a unit that never reports busy reproduces the old numbers
    check("%s: busy 0 = the old model exactly (cycles %d, instr %d)" % (name, old["cyc"], old["instr"]),
          (zero["cyc"], zero["instr"], zero["im"], zero["dm"]) == (old["cyc"], old["instr"], old["im"], old["dm"]) and zero["unit"][2] == 0)
    gos, clears, wait, cwait, idle, bp = busy["unit"]
    # (2) the stall changes nothing but time
    check("%s: same instructions and cache misses; cycles = old + wait + clear wait (%d + %d + %d)" % (name, old["cyc"], wait, cwait),
          (busy["instr"], busy["im"], busy["dm"]) == (old["instr"], old["im"], old["dm"]) and busy["cyc"] == old["cyc"] + wait + cwait, (busy["cyc"], old["cyc"], wait, cwait))
    # (3) Mera waits for the unit (the red case of the review's inference)
    check("%s: Mera waits for the unit (wait %d cycles over %d slots, %.0f per slot)" % (name, wait, gos, wait / max(gos, 1)), wait > 0 and gos > 0)
    # (5) protocol: nothing pushed while busy (the unit would drop it)
    check("%s: no push while busy" % name, bp == 0, bp)
    streams[name] = (gos, wait)
if all(isinstance(v, tuple) for v in streams.values()):
    (gs, ws), (gm, wm) = streams["random_m1_44k_joint.l3"], streams["random_m1_44k_mono.l3"]
    check("mono waits more per slot than stereo (%.0f vs %.0f)" % (wm / gm, ws / gs), wm / gm > ws / gs)

# Helix: the same register layout, so the same model
import measure as MS
hel = MS.build(D.OUT / "helix_model", 100, "p2", "shipped")
hb = CM.unit_base(hel) if hasattr(CM, "unit_base") else None
check("Helix ELF: the stub's register array is found (poly_regs)", hb is not None, hb)
if hb is not None:
    data = (D.CORPUS / "random_m1_44k_joint.l3").read_bytes()
    old, busy = rv(hel, data, []), rv(hel, data, ["--unit-base", hex(hb), "--unit-busy", str(CM.unit_busy(CM.F_CACHE)), "--unit-clear", str(CM.unit_busy(CM.F_CACHE, CM.UNIT_CLEAR_CLK))])
    if busy["unit"]:
        gos, clears, wait, cwait, idle, bp = busy["unit"]
        check("Helix: cycles = old + wait exactly, no push while busy (wait %.0f per slot over %d slots)" % (wait / max(gos, 1), gos),
              busy["cyc"] == old["cyc"] + wait + cwait and busy["instr"] == old["instr"] and bp == 0, (busy, old))
    else:
        check("Helix: rvprof reports the unit", False, busy["err"])

if not D.LIB.is_dir():
    print("library absent: the library checks are skipped")
elif hasattr(CM, "unit_base"):
    rev = [(l, f) for l, f in CM.review_files() if f and ("02 MacCunn" in l or "Battle" in l)]
    H = CM.helix([f for _, f in rev], 100, busy=True)
    for label, f in rev:
        h = H[str(f)]; hp = CM.pct(h["cyc"], h["rate"], 1152, CM.F_CACHE)
        check("calibration with the busy model: Helix '%s' modelled %.1f %% inside 24-30 %% (+-10 %%)" % (label, hp), 24 * 0.9 <= hp <= 30 * 1.1, hp)

print("FAILED %d" % fails if fails else "all ok")
sys.exit(1 if fails else 0)
