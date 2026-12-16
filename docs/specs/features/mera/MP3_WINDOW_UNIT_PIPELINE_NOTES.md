# MP3 window unit: the pipelined sequencer (2026-12-03, B-1200)

**Evidence: SIM-ONLY.** iverilog and Verilator lint on the host. No Quartus fit, no card, no Pocket. The fit plan is in section 7 and needs the owner's approval.
**Files:** `src/fpga/core/tau_mp3_poly.sv` (parameter `SEQ`), `src/fpga/core/tau_soc.v` (`POLY_SEQ`, status bit 2), `sim/tb_tau_mp3_poly_script.v`, `sim/test_mp3_poly_pipeline.py`, `sim/tb_tau_mp3_poly.v` and `tools/mp3_v2/window_abi_tb.v` (they now take `SEQ`), `tools/mp3_v2/window_abi_check.py`, `Makefile`. The ROM (`tau_mp3_poly_rom.svh`) did not change.
**Research first:** analogue-pocket-dev skill, KB-147 (DSP block: 27 x 27 at most per block, so a 32 x 32 product spans several blocks; 66 on the 5CEBA4), KB-144 (M10K read-during-write), KB-256 (one address per M10K port), KB-058 (RAM inference shapes). Past fits: the unit added 3 DSP blocks (11 to 14, `poly-b298`, B-292); the 0.7.5 release fit `save-s3-b1129` has DSP 23/66, RAM 281/308, worst setup +0.655 ns.

## 1. Result

| Sequencer | `SEQ` | Busy clocks per stereo slot (bench count) | Per 44.1 kHz frame (36 slots, 66.67 MHz) | DSP | M10K |
|---|---|---|---|---|---|
| original | 0 | **4,691** | 169 k clocks, 2.53 ms, 9.7 % | 3 (one 32 x 32) | 4 |
| pipelined, one multiplier (**default**) | 1 | **1,015** | 36.5 k clocks, 0.55 ms, 2.1 % | 3 (same multiplier) | 4 |
| pipelined, two multipliers | 2 | **535** | 19.3 k clocks, 0.29 ms, 1.1 % | 6 (expected) | 4 |

Mono usage (one channel pushed twice, ABI section 8) costs the same as stereo for every sequencer: 4,691 / 1,015 / 535 measured. A clear stays 1,024 clocks (unchanged). The counts are those of `sim/tb_tau_mp3_poly.v` (clocks from the edge after `go` until busy reads 0); `tools/mp3_v2/window_abi_tb.v` counts one more (4,692 / 1,016).

## 2. Where the original 4,691 clocks go

The work per stereo slot is **1,008 multiply-accumulates** (per channel: group 0 = 16, group 16 = 8, groups 2..16 = 15 x 32 = 480; 504) on **528 distinct RAM words** (per channel 16 + 8 + 15 x 16 = 264).

| Item (per stereo slot) | Clocks | Share |
|---|---|---|
| MACs: 1,008 x 3 states (operands, product, accumulate), never overlapped | 3,024 | 64.5 % |
| Fetch per macro: tap/coefficient ROM, two RAM reads with a latch state each (5 states x 272 macros; group 16 also reads an unused hi word) | 1,360 | 29.0 % |
| `S_NEXT` per macro (272) | 272 | 5.8 % |
| `S_STORE` per group (34) and `S_DONE` | 35 | 0.7 % |
| **Total** | **4,691** | |

Per channel: group 0 = 8 x 12 + 1 = 97, group 16 = 8 x 9 + 1 = 73, other groups 8 x 18 + 1 = 145 each; 97 + 73 + 15 x 145 = 2,345; 2 x 2,345 + 1 = 4,691.

**Bounds.** One multiplier cannot go below 1,008 clocks (one MAC per clock). Two multipliers with the one M10K read port are bound at 528 (one word per clock, each word feeding both accumulators). Below that needs a second read port and four multipliers (264 + depth), for little left to gain: at 535 the unit is 1.1 % of a frame.

## 3. Design (SEQ 1 and 2)

One operation issues every clock; the operations of consecutive groups and of both channels follow each other with no bubble. An operation is (tap, lane): lane 0 feeds `acc1` with `c1` for a lo word and `-c2` for a hi word, lane 1 feeds `acc2` with `c2` (lo) or `c1` (hi), exactly the four MACs of the original macro (Helix's `MADD64(sum, vHi, -c2)`). SEQ 1 issues the two lanes of a word as two operations (the word is simply read twice); SEQ 2 issues both lanes of a word at once on two multipliers. Group 0 uses lane 0 only, group 16 lane 0 and lo words only.

| Stage | Registered result | Path inside the stage (compare with the original) |
|---|---|---|
| I | issue counters `ich, igrp, iop` | 5-bit increment, the last-operation compare |
| 1 | `tap1 = poly_tap(row*16 + {hi,x})`, `k1, k2 = poly_coef(...)`, flags | the original `S_TAPS` path (ROM case statements on a 9-bit index); one tap lookup instead of two |
| 2 | `raddr = {ch, head - age, P}`, lane coefficient `ca2` (`-k2` or a mux) | the original `S_RAM_*` address and `S_MAC_A` negate paths |
| 3 | `rd <= ring[raddr]` (M10K output register) | the original read |
| 4 | multiplier inputs `a_r`, `b_r` (and `bb_r` for SEQ 2) | register to register |
| 5 | `prod <= a_r * b_r` (and `prodb`) | **identical** to the original `S_MAC_B` (inputs and product registered) |
| 6 | `acc1/acc2 <= (first ? 2^25 : acc) + prod` | the original 64-bit add plus a 2:1 select on one operand |
| 7 | `outbuf[row] <= clip16(acc1)`, `outbuf[-row] <= clip16(acc2)` on a group's last operation; after the very last one, `S_DONE` | the original `S_STORE` path |

**Why bit-exact.** Each output is `clip16(2^25 + sum of products)` in 64-bit two's complement. Modular addition is associative and commutative, so the different order of the products (SEQ 1 interleaves the lanes, SEQ 2 adds both lanes in parallel) gives the same 64 bits. The products, the rounding constant, the bits 51:20 cast, the `>>> 6` and the clip are the original's code (shared functions).

**Hazards checked.** The history is not written while busy (pushes are ignored while busy, as before), so the reads see a stable RAM and no read-during-write occurs (KB-144). Both heads are equal whenever a slot can start (each slot pushes both channels; a clear resets both), so the channel bit in the address is what separates the channels; the mutant that drops it (BUG 7) is caught. A store reads `acc1/acc2` on the clock after their last add, while the next group's first operation reloads them on the same edge (non-blocking: the store sees the finished sums). The result buffer is written group by group while busy, as before; the firmware reads it only after busy falls.

**Unchanged protocol.** Register map, push order, `go` accepted only when idle with 64 words, pushes and a second `go` ignored while busy, a 65th push ignored, `clear` honoured only when idle (a clear while busy is ignored, as before), clear busy 1,024 clocks and discards a partial push, `busy` rises on the same edge as before and falls on the clock after the last result is written, `slots_done` counts slots. `R_POLY_ST` (0x80000110) **bit 2 is new: 1 = pipelined sequencer** (`POLY_SEQ != 0`); it read 0 before, so old firmware is unaffected.

## 4. Resource use and Fmax risk (expected; a fit must confirm)

- **SEQ 1:** the same single 32 x 32 multiplier (3 DSP blocks), the same 4 M10K. The original state machine's datapath disappears (constant `SEQ`); about 200 more flip-flops for the pipeline registers (taps, two coefficients, two lane coefficients, flags) and the same ROM logic (one `poly_tap` instead of two, two `poly_coef` as before). Expect a few hundred ALMs more at most out of 15k.
- **SEQ 2:** one more 32 x 32 multiplier (expected +3 DSP: 23 to 26 of 66) and its 64-bit add.
- **Fmax:** no stage holds more logic than the original's worst stage; the multiplier path is identical. Two differences to watch: (a) the accumulator add now has a 2:1 select on one operand (one LUT level, normally absorbed in the ALM's arithmetic mode); (b) the multiplier and the RAM are now busy every clock instead of one in three, which changes power and switching but not static timing. There is no multicycle constraint on the unit (`core_constraints.sdc`), so nothing relied on the slow cadence. The CPU clock is 66.67 MHz (15 ns); the release fit's worst setup (+0.655 ns) is not in this unit's clock domain path set as far as the reports read here say, so the fit report must name the worst path of `u_poly` (section 7). **Risk: low for SEQ 1, low to moderate for SEQ 2** (a second DSP chain to place).

## 5. Equivalence evidence (all run, iverilog 12 on the host)

1. `make test-rtl-mp3-poly`: the 170 golden-model slots (Helix's real FDCT32 + PolyphaseStereo, with clipped samples), every word, for SEQ 1 (default), SEQ 0 and SEQ 2: all PASSED; clocks 1,015 / 4,691 / 535.
2. `make test-rtl-mp3-poly-mutation`: BUG 1-4 on SEQ 0, BUG 1-7 on SEQ 1 and SEQ 2: every mutant killed.
3. `make test-rtl-mp3-poly-pipeline` (`sim/test_mp3_poly_pipeline.py`, new): one script of 142 accepted slots (118 stereo, 24 mono; 4,544 PCM words, 2,807 of them saturated) run on SEQ 0, 1 and 2 and on the Python protocol + integer model (`UnitPy` of the ABI check, itself proven equal to the C golden model): random 32-bit words, small and loud words, all `0x7FFFFFFF`, all `0x80000000`, alternating extremes, all-zero slots, single impulses at the channel and half boundaries, mono, back-to-back slots, a clear while busy, pushes and a second go while busy, a 65th push, go with 40 words, a partial push discarded by a clear, pushes during a clear. All three transcripts equal the model and each other; busy clocks constant per sequencer for stereo and mono; mutants BUG 1-8 (8 = clear honoured while busy) all caught on SEQ 1 and 2, BUG 1-4 on SEQ 0.
4. `sim/test_mp3_v2_window_abi.py`: the RTL check now asserts the default (SEQ 1) clocks and additionally runs SEQ 0 against the integer model with its 4,691 clocks; all other checks unchanged.
5. `make rtl-lint` line for the unit (Verilator `-Wall`): no new warning class (unused bits only).

## 6. Pipeline impact (firmware read; nothing changed)

- **Helix on Player 2** (`fw2/decode/poly_hw.c`): `tau_poly_hw_start` pushes 64 words and writes go; `tau_poly_hw_finish` polls `R_POLY_ST` bit 1 up to 400,000 times (clear: 200,000). The bounds are upper limits only; nothing assumes a minimum busy time or counts polls as time. Faster is safe. `subband.c` (tau.patch) overlaps the next slot's FDCT32 with the unit; with 1,015 clocks the unit is likely done before FDCT32 is, so the finish poll returns on its first read.
- **Mera** (`fw2/decode/mp3v2/unit_glue.c`, on the unmerged branch `merge-verify-wp1920`): same API and the same overlap (`mp3v2_dct32` of slot t runs while the unit computes slot t-1); no minimum-time assumption. Its cycle model (`tools/mp3v2/cycle_model.py` there) stubs the unit as never busy; the `--busy` variant the brief mentions (4,691 clocks per slot) should take 1,015 (SEQ 1) or 535 (SEQ 2) once this is merged and fitted.
- **Old player** (`fw2/decode/mp3_poly_hw.h`, `legacy-harpmudd`): same polling pattern; its comment "about 4,400 clocks" is history (not edited).
- **Capability:** firmware can tell the sequencer from `R_POLY_ST` bit 2; no firmware needs it today. `platform.c` reads only bit 0.

## 7. Quartus fit plan (owner approval needed; not launched)

- Branch: this commit. Launch (stages the current tree of `src/fpga`): `python3 tools/vm_fit.py launch poly-seq1-b1200 --append tools/release_075_qsf_append.txt --seed 1 --seed 2` (the 0.7.5 release bundle, which has `TAU_POLY=1`, so the only netlist change against `save-s3-b1129` is this unit). Expect about **1h40-1h45** per the shipped family (2h06 when the VM was shared); state the finish time at launch (rule 3).
- At about 5 minutes: confirm Analysis & Synthesis passed (KB-256 lesson) and that the `ring` array is still inferred as M10K (RAM blocks unchanged at 281).
- In the reports (`python3 tools/vm_fit.py status poly-seq1-b1200`): all corners positive; worst setup on the CPU clock domain and the worst path that starts or ends in `u_soc|g_poly.u_poly` (expect the multiplier or the accumulator); DSP count 23 (SEQ 1; 26 with SEQ 2); RAM blocks 281; ALMs within a few hundred of the release fit; fast-corner hold.
- Optional second fit with `POLY_SEQ = 2` (edit the `tau_soc` default or add a macro) only if the owner wants the 535-clock version; compare DSP and slack.
- Then a Pocket test (owner): an MP3 playlist incl. mono and loud tracks, the Diagnostic Build's `MP POLY` counters (slots, timeouts 0, silent 0), `R_POLY_ST` bit 2 = 1, and the decode load figure against the previous build.
