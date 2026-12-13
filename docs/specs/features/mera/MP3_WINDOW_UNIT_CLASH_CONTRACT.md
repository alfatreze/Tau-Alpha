# MP3 window unit: contract for a drop-in reimplementation (Clash plan step 1)

Status: frozen for `docs/specs/features/mera/MP3_WINDOW_UNIT_CLASH_PLAN.md` steps 2-4. Source of truth: `src/fpga/core/tau_mp3_poly.sv` (cited as `sv:N`) at `SEQ` 1, `BUG` 0; the oracle is `sim/test_mp3_poly_pipeline.py` (`py:N`) with `sim/tb_tau_mp3_poly_script.v` and the golden vectors of `make test-rtl-mp3-poly`. Evidence: `host` (iverilog) only. Nothing here is Pocket-measured.

## 1. Ports (`sv:37-47`)
| Port | Dir | Width | Meaning |
|---|---|---|---|
| `clk` | in | 1 | rising edge, the SoC clock |
| `rst` | in | 1 | **synchronous, active high** (`sv:169-170`) |
| `clear` | in | 1 | pulse: forget both histories |
| `push_we`, `push_data` | in | 1, 32 | push one FDCT32 output word |
| `go` | in | 1 | pulse: compute the pending slot |
| `busy` | out | 1 | registered (`busy_r`, `sv:83`) |
| `out_idx_we`, `out_idx` | in | 1, 5 | latch PCM word `out_idx` into `rd_data` |
| `rd_data` | out | 32 | registered `{R[15:0], L[15:0]}` (`sv:76`) |
| `slots_done` | out | 16 | registered, slots completed since reset, wraps |

SoC use (`tau_soc.v:1249-1251`, `1509-1511`, `1634-1638`): named port connections; parameter `SEQ` is passed (`#(.SEQ(POLY_SEQ))`). `0x100` bit 0 = clear, bit 1 = go (same write, one-clock pulses); `0x104` push; `0x108` index; `0x10C` reads `rd_data`; `0x110` = `{slots_done, 13'd0, SEQ!=0, busy, 1}`. A replacement without a `SEQ` parameter needs a one-line wrapper or a SoC edit (decide at step 5).

## 2. Protocol (register-visible)
* **Push** is accepted iff `push_we && !busy && pc != 64` (`sv:61`). Words 0..31 are channel 0, 32..63 channel 1 (`pch = pc[5]`, `sv:56`). Word 0 of each channel advances that channel's head (`hnext`) and writes slot `hnext`; words 1..31 write slot `head` (`sv:58-60`, `176-179`). Ring address `{ch, slot[3:0], p[4:0]}` (`sv:65`).
* **65th push** (and later) ignored: `pc` stays 64 (`sv:61`; `py:107`).
* **Push while busy** ignored (`sv:61`; `py:103`, `py:115`, also during a clear).
* **Go** accepted only in idle with `pc == 64` (`sv:222`); with fewer words it is ignored and busy never rises (`py:110`). Go while busy ignored (`py:104`).
* **Clear** accepted only in idle (`sv:220`); it has priority over a go in the same clock. It sets `head0 = head1 = pc = 0` (discarding a partial push, `py:113-116`), raises busy and zeroes all 1,024 ring words, one per clock (`sv:66`, `287-290`). Clear while busy (computing or clearing) is ignored (`sv:231-233`; `py:102`, mutant `BUG=8`). The PCM result buffer is **not** cleared (`py:61`).
* **Done**: one clock after the last result is written, `busy` falls, `pc = 0`, `slots_done += 1` (`sv:291`).
* **Read**: `rd_data <= {outbuf1[out_idx], outbuf0[out_idx]}` on `out_idx_we`, else held (`sv:76`); usable at any time, including while busy (old results until overwritten).
* **Mono**: firmware pushes one channel's 32 words twice; no special case in the unit (`sv:19`; `py:93-94`).

## 3. Busy clock counts (bench count = clocks from the clock after the go's extra clock until `busy == 0`, `tb_tau_mp3_poly_script.v:34-38`)
* Stereo and mono slot: **1,015** (`py:25`; 1,008 issues = 2 x (16 + 8 + 15 x 32), `sv:23-24`, plus 7 pipeline/handshake clocks). Must be exactly equal; the copy of the bench also requires every `W` count to equal the SV's.
* Clear: **1,024** (`py:176`, measured 1,024).

## 4. Pipeline (`sv:130-218`, one issue per clock in `S_RUN`)
Issue order: channel 0 then 1; groups `igrp` 0 (sample 0, 16 ops), 1 (sample 16, 8 ops), 2..16 (samples `g-1` and `33-g`, 32 ops = `{hi, x[2:0], lane}`) (`sv:133`, `136-150`, `235-241`).
1. Stage 1: registered tap ROM `tap1 = poly_tap(row*16 + hi*8 + x)` and coefficient ROM `k1`, `k2` (two reads), flags `{fin,last,first,lane,pair,ch,row}` (`sv:182-188`).
2. Stage 2: `raddr = {ch, head - age, p}` (only when valid); lane coefficient `ca2 = lane ? (hi ? k1 : k2) : (hi ? -k2 : k1)` (`sv:189-192`).
3. Stage 3: M10K read `rd <= ring[raddr]`, read-old on a same-clock write (`sv:71`).
4. Stage 4: multiplier input registers `a_r = rd`, `b_r = ca3` (`sv:197`).
5. Stage 5: `prod = a_r * b_r`, signed 32 x 32 -> 64, own register (`sv:199`).
6. Stage 6: lane 0 into `acc1`, lane 1 into `acc2`; a lane's first op reloads `RND` (`sv:201-206`).
7. Stage 7: on a group's last op, `clip16(acc1)` to `outbuf[ch][row]` and, for pair groups, `clip16(acc2)` to `outbuf[ch][-row mod 32]`; the final group of channel 1 ends the run (`sv:212-216`).
Reset: control state, issue counters and valid bits only (`sv:170-174`); datapath, ring and result buffers are not reset.

## 5. Bit-exactness rules
* 64-bit two's-complement accumulate, wrap allowed; `RND = 1 << 25 = 33,554,432` (`sv:95`).
* `-c2` is the 32-bit two's-complement negate (`sv:161`).
* `clip16(s)`: `t = s[51:20]` as signed 32, `u = t >>> 6`, saturate to [-32768, 32767] (`sv:110-120`).
* Coefficients and taps only from `tau_mp3_poly_rom.svh` (generated; indices >= 264 read 0).
* Proof obligation: the pipeline script bench (142 slots: random, saturating, impulses, mono, back-to-back, every protocol corner) and the 170-slot Helix golden vectors pass unchanged; the `BUG` mutants test the bench, not the DUT, and need not be re-run on a replacement.
