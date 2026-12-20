#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""Crossfeed block (src/fpga/core/tau_crossfeed.sv, 0.9 goal 9.1): sim/tb_crossfeed.v plays stimulus through the RTL and every output pair must equal the integer
reference tools/lab/cymo_crossfeed_model.py `crossfeed_int` (saturated to 16 bits) exactly, for the three presets and the off mode, on noise, a stereo sine mix, a mono
segment (the output must equal the input), a hard anti-phase square wave (saturation) and a left-only impulse. The constants in the RTL must equal the model's. Mutants
(tau_crossfeed BUG 1..7) must each change the output."""
import math, random, re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools" / "lab"))
import cymo_crossfeed_model as m
BUILD = ROOT / "build" / "rtl"
SV = ROOT / "src/fpga/core/tau_crossfeed.sv"
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)))
    if not ok: fails += 1
def clamp(v): return max(-32768, min(32767, v))
def stimulus():
    rng = random.Random(2026)
    L, R = [], []
    for _ in range(600): L.append(rng.randint(-32768, 32767)); R.append(rng.randint(-32768, 32767))                 # full-band noise
    for n in range(600):                                                                                           # a stereo sine mix
        L.append(int(12000 * math.sin(2 * math.pi * 180 * n / 48000) + 6000 * math.sin(2 * math.pi * 3000 * n / 48000)))
        R.append(int(9000 * math.sin(2 * math.pi * 240 * n / 48000 + 1.0) + 7000 * math.sin(2 * math.pi * 3500 * n / 48000)))
    mono = [int(15000 * math.sin(2 * math.pi * 440 * n / 48000)) for n in range(300)]; L += mono; R += mono         # mono: output must equal input
    for n in range(300): v = 32767 if (n // 20) % 2 == 0 else -32768; L.append(v); R.append(-1 - v if v == 32767 else 32767)   # anti-phase square (saturates)
    L += [30000] + [0] * 99; R += [0] * 100                                                                         # a left-only impulse
    return L, R
def run(mode, L, R, bug=0):
    modes = mode if isinstance(mode, list) else [mode] * len(L)
    BUILD.mkdir(parents=True, exist_ok=True)
    stim, out = BUILD / "xfeed_stim.txt", BUILD / "xfeed_out.txt"
    stim.write_text("".join("%04x %04x %d\n" % (l & 0xFFFF, r & 0xFFFF, mo) for l, r, mo in zip(L, R, modes)))
    vvp = BUILD / ("tb_crossfeed_b%d.vvp" % bug)
    cmd = ["iverilog", "-g2012", "-Ptb_crossfeed.BUG=%d" % bug, "-o", str(vvp), str(ROOT / "sim/tb_crossfeed.v"), str(SV)]
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode: raise RuntimeError(r.stdout + r.stderr)
    r = subprocess.run(["vvp", str(vvp), f"+STIM={stim}", f"+OUT={out}"], capture_output=True, text=True)
    if "PASSED" not in r.stdout: raise RuntimeError(r.stdout[-300:])
    return [tuple(int(t) for t in line.split()) for line in out.read_text().splitlines()]
L, R = stimulus()
src = SV.read_text()
g, a = m._lp_coefs(); gq, aq = int(round(g * (1 << 30))), int(round(a * (1 << 30)))
check("RTL low-pass constants equal the model's (GQ, AQ)", f"{gq}" in src and f"{-aq}" in src and aq < 0, (gq, aq))
check("RTL gain constants equal the model's (light, medium, strong)", all(str(int(round(b * (1 << 15)))) in src for b in m.PRESETS.values()))
check("RTL delay D equals the model's", re.search(r"parameter integer D\s*=\s*%d\b" % m.D, src) is not None)
base = {}
for mode, name in ((1, "light"), (2, "medium"), (3, "strong")):
    b = m.PRESETS[name]
    el, er = m.crossfeed_int(L, R, b=b)
    exp = [(clamp(x), clamp(y)) for x, y in zip(el, er)]
    act = run(mode, L, R)
    base[mode] = act
    bad = [(i, exp[i], act[i]) for i in range(len(exp)) if exp[i] != act[i]]
    check(f"{name}: all {len(exp)} output pairs equal the integer model", len(act) == len(exp) and not bad, bad[:3])
act = base[2]
lo, hi = 1200, 1500
check("a mono segment passes unchanged once the low-pass has settled (medium)", all(act[i] == (L[i], R[i]) for i in range(1350, 1500)))
check("the anti-phase square saturates to the 16-bit limits", any(abs(x) == 32768 or x == 32767 for x, _ in act[1500:1800]))
off = run(0, L, R)
check("mode 0 passes every sample through unchanged", off == list(zip(L, R)))
check("the three presets give different outputs on noise", base[1][:600] != base[2][:600] and base[2][:600] != base[3][:600])
# mode switching: 300 noise samples in mode 2, 50 in mode 0, 300 more in mode 2. The state is cleared while off, so the last segment must equal a fresh model run.
SEG = 300
sw_l = L[:SEG] + L[SEG:SEG + 50] + L[SEG + 50:2 * SEG + 50]; sw_r = R[:SEG] + R[SEG:SEG + 50] + R[SEG + 50:2 * SEG + 50]
sw_modes = [2] * SEG + [0] * 50 + [2] * SEG
e1 = m.crossfeed_int(sw_l[:SEG], sw_r[:SEG], b=m.PRESETS["medium"]); e3 = m.crossfeed_int(sw_l[SEG + 50:], sw_r[SEG + 50:], b=m.PRESETS["medium"])
exp_sw = [(clamp(x), clamp(y)) for x, y in zip(*e1)] + list(zip(sw_l[SEG:SEG + 50], sw_r[SEG:SEG + 50])) + [(clamp(x), clamp(y)) for x, y in zip(*e3)]
act_sw = run(sw_modes, sw_l, sw_r)
check("switching to mode 0 and back clears the state (the last segment equals a fresh model run)", act_sw == exp_sw, [(i, exp_sw[i], act_sw[i]) for i in range(len(exp_sw)) if exp_sw[i] != act_sw[i]][:2])
for bug, what in ((1, "no rounding in the low-pass"), (2, "delay D-1"), (3, "R gets +c"), (4, "gain always medium"), (5, "no saturation"), (6, "low-pass input memory not updated"), (7, "mode 0 keeps the state")):
    if bug == 7: caught = run(sw_modes, sw_l, sw_r, bug) != exp_sw
    elif bug == 4: caught = run(3, L, R, bug) != base[3]
    else: caught = run(2, L, R, bug) != base[2]
    check(f"mutant BUG {bug} ({what}) is caught", caught)
print("PASSED" if not fails else f"FAILED ({fails})")
sys.exit(1 if fails else 0)
