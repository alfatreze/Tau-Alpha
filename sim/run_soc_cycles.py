#!/usr/bin/env python3
# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
"""B-1213: measure CPU cycle costs on the real VexRiscv + tau_soc in Icarus (host RTL simulation; nothing on a Pocket).

Builds sim/fw_cycles (bench.S + main.c), runs it on sim/tb_cycles_soc.v and derives per-operation costs from the rdcycle-bracketed kernels. The BRAM, the I$/D$ (4 KB each, 32-byte lines),
the Wishbone bridge with its registered ACK, the MMIO decode and the 0xC0000000 uncached alias are the shipped RTL (src/fpga/core/tau_soc.v, src/fpga/rtl/VexRiscv_Full.v).
usage: run_soc_cycles.py [--check] [--json OUT]    (--check: assert the derived numbers equal the ones recorded in EXPECT)"""
import json, os, re, subprocess, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
import toolchain
ROOT = Path(__file__).resolve().parent.parent
BUILD = Path(os.environ.get("RTL_BUILD_DIR", ROOT / "build" / "rtl"))
SRCS = ["sim/tb_cycles_soc.v", "{b}/tau_soc_sim.v", "src/fpga/rtl/VexRiscv_Full.v", "src/fpga/core/pcm_fifo.v", "src/fpga/core/tau_halcyon.sv", "src/fpga/core/tau_sdram_addr_decode.sv",
        "src/fpga/core/tau_sdram_wb_adapter.sv", "src/fpga/core/tau_cdc_sync1.sv", "src/fpga/core/tau_clut_wr.sv", "src/fpga/core/tau_cymo_resamp.sv", "src/fpga/core/tau_cymo_feed.sv",
        "src/fpga/core/tau_pcm_ring.sv", "src/fpga/core/tau_audio_stats.sv"]


def run(cmd, **kw):
    p = subprocess.run(cmd, cwd=ROOT, capture_output=True, text=True, **kw)
    if p.returncode: raise SystemExit(f"{cmd[0]} failed:\n{p.stderr[-3000:]}{p.stdout[-1000:]}")
    return p.stdout


def simulate():
    BUILD.mkdir(parents=True, exist_ok=True)
    gcc = str(Path(toolchain.riscv_bin()) / "riscv-none-elf-gcc"); objcopy = str(Path(toolchain.riscv_bin()) / "riscv-none-elf-objcopy")
    run([sys.executable, "sim/make_soc_sim.py", "src/fpga/core/tau_soc.v", str(BUILD / "tau_soc_sim.v")])
    elf, binf = BUILD / "fw_cycles.elf", BUILD / "fw_cycles.bin"
    run([gcc, "-march=rv32im_zicsr", "-mabi=ilp32", "-mno-relax", "-O2", "-ffreestanding", "-nostdlib", "-nostartfiles", "-Wl,--no-warn-rwx-segments", "-T", "sim/fw_cycles/link.ld",
         "sim/fw_ifetch/start.S", "sim/fw_cycles/bench.S", "sim/fw_cycles/main.c", "-o", str(elf)])
    run([objcopy, "-O", "binary", str(elf), str(binf)])
    vvp = BUILD / "tb_cycles_soc.vvp"
    run(["iverilog", "-g2012", "-Isrc/fpga/core", "-o", str(vvp)] + [s.format(b=BUILD) for s in SRCS])
    out = run(["vvp", str(vvp), f"+ROM={binf}"])
    (BUILD / "cycles_soc.log").write_text(out)
    if "PASSED: tb_cycles_soc" not in out: raise SystemExit("simulation did not finish:\n" + out[-2000:])
    return {m.group(1): (int(m.group(2)), int(m.group(3))) for m in re.finditer(r"CYC (k_\w+) (\d+) (\d+) (\d+) (\d+)", out)}


def derive(r):
    c = {k: v[0] for k, v in r.items()}
    n = lambda k: r[k][1]
    base = c["k_empty"]
    per = lambda k, ref=0: (c[k] - base) / n(k) - ref          # cycles per op after removing the two rdcycle reads
    d = {}
    alu = per("k_alu"); d["alu"] = alu
    d["loop_iter (addi+bnez taken)"] = (c["k_loop"] - base) / 256
    d["load hit (lw+addi pair, minus addi)"] = per("k_ld_hit") - alu
    d["load-use extra (lw;add dep vs indep)"] = per("k_ld_use") - per("k_ld_nouse")
    d["D$ miss penalty / load (stride 32)"] = per("k_ld_miss") - per("k_ld_hit")
    d["I$ miss penalty / 32 B line"] = ((c["k_i_miss"] - base) / n("k_i_miss") - (c["k_i_hit"] - base) / n("k_i_hit")) * 8
    d["store b2b, cached, sequential"] = per("k_st_b2b")
    d["store b2b, same address"] = per("k_st_same") if "k_st_same" in c else None
    d["store+alu pair"] = per("k_st_alu")
    d["store+load pair (same word)"] = per("k_st_ld")
    d["store; load next word same line (pair)"] = per("k_st_ld_line")
    d["store; uncached lw other word (pair)"] = per("k_st_ucld") - 2 / 256
    d["store; load other line (pair)"] = per("k_st_ld_diff")
    d["store; alu; load same word (triple)"] = per("k_st_alu_ld")
    d["store; 2 alu; load same word (4)"] = per("k_st_alu2_ld")
    d["store non-allocating miss (+addi)"] = per("k_st_miss") - alu
    d["byte store b2b"] = per("k_stb_b2b")
    d["MMIO load (R_CYCLES)"] = per("k_mmio_ld")
    d["MMIO load + dependent add"] = per("k_mmio_ld_use") - alu
    d["MMIO store b2b (R_DBG_MARK)"] = per("k_mmio_st")
    d["MMIO store+alu pair"] = per("k_mmio_st_alu")
    d["MMIO store, 2 alu between"] = per("k_mmio_st_alu2") - 2 * alu
    d["MMIO store then load (pair)"] = per("k_mmio_stld")
    d["uncached lbu (per load, addi removed)"] = per("k_uc_lb") - alu
    d["uncached lhu"] = per("k_uc_lh") - alu
    d["uncached lw"] = per("k_uc_lw") - alu
    d["uncached lw + dependent add"] = per("k_uc_lw_use") - 2 * alu
    d["uncached lw with 1 alu between"] = per("k_uc_lw_alu") - 2 * alu
    d["uncached sw (addi removed)"] = per("k_uc_sw") - alu
    d["uncached sw same address b2b"] = per("k_uc_sw_same")
    d["mul dependent chain"] = per("k_mul_dep")
    d["mul independent"] = per("k_mul_indep")
    d["mul + independent add (pair)"] = per("k_mul_pair0")
    d["mul + dependent add next (pair)"] = per("k_mul_pair1")
    d["mul, indep add, dependent add (triple)"] = per("k_mul_pair2")
    d["mulh + dependent add (pair)"] = per("k_mulh_pair1")
    if "k_rdcycle" in c:                                     # B-1219: the counter CSRs of the Mera stage counters (fw2/decode/mp3v2/mera_stages.h)
        d["rdcycle (csrr cycle)"] = per("k_rdcycle")
        d["rdinstret (csrr instret)"] = per("k_rdinstret")
        d["stage lap (rdcycle, lw, sub, add, sw, mv)"] = per("k_stage_lap")
        d["minstret delta over 256 addi (instructions, not cycles)"] = c["k_instret_check"]
    return d


# the values the 2026-12-07 run measured (integers: the kernels are exact once the caches are warm), with +-0.05 for the rdcycle overhead; --check asserts them so an RTL change that moves a bus cost is seen
EXPECT = {"alu": 1, "load hit (lw+addi pair, minus addi)": 1, "load-use extra (lw;add dep vs indep)": 2, "D$ miss penalty / load (stride 32)": 20, "I$ miss penalty / 32 B line": 20,
          "store b2b, cached, sequential": 2, "store+alu pair": 2, "store+load pair (same word)": 7, "store; load other line (pair)": 2, "store non-allocating miss (+addi)": 1,
          "MMIO load (R_CYCLES)": 4, "MMIO load + dependent add": 6, "MMIO store b2b (R_DBG_MARK)": 2, "MMIO store, 2 alu between": 1, "uncached lbu (per load, addi removed)": 4,
          "uncached lhu": 4, "uncached lw": 4, "uncached lw + dependent add": 6, "uncached sw (addi removed)": 1, "mul dependent chain": 3, "mul independent": 1,
          "mul + dependent add next (pair)": 4, "loop_iter (addi+bnez taken)": 3,
          "rdcycle (csrr cycle)": 3, "rdinstret (csrr instret)": 3, "stage lap (rdcycle, lw, sub, add, sw, mv)": 9,      # B-1219: both counters read and count; minstret counts the
          "minstret delta over 256 addi (instructions, not cycles)": 257}                                               # 256 addi plus the first rdinstret


def main():
    raw = simulate(); d = derive(raw)
    for k, v in d.items(): print(f"{k:45s} {v:8.2f}")
    if "--json" in sys.argv: Path(sys.argv[sys.argv.index("--json") + 1]).write_text(json.dumps({"raw": raw, "derived": d}, indent=1))
    if "--check" in sys.argv:
        bad = [f"{k}: {d[k]:.2f} (expected {v})" for k, v in EXPECT.items() if abs(d[k] - v) > 0.05]
        if bad: raise SystemExit("moved: " + "; ".join(bad))
        print("PASSED: run_soc_cycles")


if __name__ == "__main__":
    main()
