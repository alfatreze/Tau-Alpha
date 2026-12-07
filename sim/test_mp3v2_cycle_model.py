#!/usr/bin/env python3
"""Mera WP-20: the cycle model and the cold-path measurement (tools/mp3v2/cycle_model.py; HOST MODEL ONLY).

  * rvprof's cold image: an I$ miss in --cold-text costs --cold-imiss cycles and a load in --cold-data costs --cold-load cycles in all; without the options the model
    is unchanged (the WP-05 numbers stay reproducible). Exact: total cycles with the options minus without = fills x (253 - 12) + cold loads x (32 - 1 - D$ effect 0).
  * the exact IMDCT paths (long_sb, short_sb) are rare on the library (< 1 call per frame on average) and their worst case in the cold image would be far above the
    plan's 3.2 rule (worst-case cold cost < 5 % of the frame): so they stay in hot RAM (decision recorded in docs/features/MP3_V2_WP20_NOTES.md).
Library runs skip silently when the owner's library is absent."""
import re, subprocess, sys
from pathlib import Path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools/mp3v2"))
import cycle_model as CM, decode_check as D
fails = 0
def check(name, ok, extra=""):
    global fails
    print(("ok   " if ok else "FAIL ") + name + ("" if ok else "  " + str(extra)), flush=True)
    if not ok: fails += 1


def rvprof_totals(elf, data, extra):
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        inp = Path(td) / "in"; inp.write_bytes(data)
        r = subprocess.run([str(CM.rvprof_bin()), str(elf), str(inp), str(Path(td) / "p"), "--cache", *extra], capture_output=True, text=True)
    m = re.search(r"cycles\(model\) (\d+) .*imiss (\d+) dmiss (\d+)", r.stderr); c = re.search(r"cold fills (\d+) cold loads (\d+)", r.stderr)
    return r.returncode, int(m.group(1)), int(m.group(2)), int(m.group(3)), (int(c.group(1)), int(c.group(2))) if c else None


elf = CM.mera_elf()
_, marks = CM.symbols(elf)
check("model link: a cold text range and a cold data range exist", marks["_cold_text_hi"] > marks["_cold_text_lo"] and marks["_cold_data_hi"] > marks["_cold_data_lo"], marks)
stream = sorted(D.CORPUS.glob("*.l3"))[0].read_bytes()
rc0, cyc0, im0, dm0, c0 = rvprof_totals(elf, stream, [])
cold = ["--cold-text", hex(marks["_cold_text_lo"]), hex(marks["_cold_text_hi"]), "--cold-data", hex(marks["_cold_data_lo"]), hex(marks["_cold_data_hi"])]
rc1, cyc1, im1, dm1, c1 = rvprof_totals(elf, stream, cold)
check("rvprof accepts the cold options and reports cold fills and loads", rc1 == 0 and c1 is not None, (rc1, c1))
check("without the options nothing is reported as cold (old model unchanged)", c0 is None)
# B-1213 bus options: their defaults change nothing; the measured values add exactly what they should (load-use +1 per load-use pair at least, uncached loads leave the D$)
rcn, cycn, imn, dmn, _ = rvprof_totals(elf, stream, ["--loaduse", "1", "--store-after-store", "0", "--st-ld-same", "0", "--st-ld-bus", "0", "--uc-ld", "1", "--mmio-ld", "1", "--mmio-st", "1"])
check("B-1213 bus options at their defaults leave the totals identical", (rcn, cycn, imn, dmn) == (rc0, cyc0, im0, dm0), (cycn, cyc0))
_, cycb, _, _, _ = rvprof_totals(elf, stream, CM.bus_args(elf))
check("B-1213 measured bus costs make the model slower, never faster", cycb > cyc0, (cycb, cyc0))
_, cycu, _, dmu, _ = rvprof_totals(elf, stream, ["--uc", hex(CM.FILEBUF_LO), hex(CM.FILEBUF_HI), "--uc-ld", "1"])
check("B-1213 an uncached range at 1 cycle per load removes the stream's D$ misses and adds nothing else", dmu <= dm0 and cycu <= cyc0, (dmu, dm0, cycu, cyc0))
if c1:
    fills, loads = c1
    check("init and the unit self-test run from the cold image (fills > 0, loads > 0)", fills > 0 and loads > 0, c1)
    # cold loads leave the D$ alone, so the hot D$ misses may differ: account exactly for them
    want = cyc0 + fills * (CM.COLD_IMISS - CM.IMISS) + loads * (CM.COLD_LOAD - 1) + (dm1 - dm0) * CM.DMISS
    check("cycles with cold = without + fills x (253 - 12) + loads x 31 + the D$ difference x 12", cyc1 == want, (cyc1, want, im0, im1, dm0, dm1))

if not D.LIB.is_dir():
    print("library absent: the library checks are skipped")
else:
    files = D.library_files()[:6] + [f for f in D.library_files() if "tone A" in f.name]
    r = CM.paths(files, 60, elf)
    pf = r["per_frame"]
    ex = pf.get("long_sb", {}).get("calls", 0) + pf.get("short_sb", {}).get("calls", 0)
    check("exact IMDCT paths are rare on the library (< 1 call per frame)", ex < 1.0, ex)
    check("the fast paths carry the work (long_fast calls per frame > 20)", pf.get("long_fast", {}).get("calls", 0) > 20, pf)
    c = CM.coldpaths(files[:3], 40)
    worst = c["forced"]["delta_max"] / (CM.CLK * 1152 / 44100)
    check("forced worst case in the cold image is above the plan's 3.2 rule (5 %% of a frame): measured %.1f %%" % (100 * worst), worst > 0.05, worst)
    # the decision follows from the rule: long_sb and short_sb are not in .cold_text in the firmware source
    src = (ROOT / "fw2/decode/mp3v2/imdct.c").read_text()
    check("long_sb and short_sb stay in hot RAM (no cold attribute in imdct.c)", not re.search(r"(cold|COLD)[^\n]*(long_sb|short_sb)\(", src))

    # ---- the dec_pct model (step 3): calibration transfers (Helix modelled near the plan's 24 %), Mera's I$ misses within the plan's 3.3 gate, dec_pct reported
    rev = [(l, f) for l, f in CM.review_files() if f and ("02 MacCunn" in l or "Battle" in l)]
    H = CM.helix([f for _, f in rev], 100)
    for label, f in rev:
        h = H[str(f)]; hp = CM.pct(h["cyc"], h["rate"], 1152, CM.F_CACHE)
        # plan 2.1/section 1: Helix about 24 % modelled (stereo), 27-30 % measured on a Pocket in B-591's profile build (Battle); the model's own band is +-10 %
        check("calibration: Helix '%s' modelled %.1f %% inside the plan's 24-30 %% (+-10 %%)" % (label, hp), 24 * 0.9 <= hp <= 30 * 1.1, hp)
        rc = CM.run_mera(elf, f, 100, True)
        ok = [k for (t, k, s, c, p) in rc["rows"][1:] if s == 0 and p == 1152]
        im = rc["tot"]["imiss"] / len(rc["rows"])
        check("Mera '%s': I$ misses %.0f per frame <= 1,500 (plan 3.3 gate; 4,873 before the hot-section layout)" % (label, im), im <= 1500, im)
        mp = CM.pct(sum(ok) / len(ok), rc["rate"], 1152, CM.F_CACHE)
        check("Mera '%s' modelled below Helix (%.1f %% vs %.1f %%)" % (label, mp, hp), mp < hp, (mp, hp))
        print("     %s dec_pct (model x1.15): Mera %.1f %%, Helix %.1f %%, gate 20 %%: %s" % (label, mp, hp, "met" if mp <= CM.GATE_PCT else "GATE MISSED (owner item)"))

print("FAILED %d" % fails if fails else "all ok")
sys.exit(1 if fails else 0)
