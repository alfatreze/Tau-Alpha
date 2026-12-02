# MP3 decoder v2 ("Mera"), WP-20: size, cycle model, stack (2026-12-02)

Evidence: **HOST-ONLY MEASURED / MODEL** (the real `fw2/build.sh` link for rv32, `nm -S` of the linked ELFs, the project's RV32IM simulator `tools/mp3_v2_measure/rvprof.c` with its cache model, read-only runs over the owner's library: 59 files x 150 frames). Nothing ran on a Pocket; no SD-card write; no VM fit; no RTL change. Audit entry B-1198. Follows `MP3_V2_INTEGRATION_NOTES.md` (WP-19, B-1197).

## 1. The exact IMDCT paths (`long_sb`, `short_sb`) and the cold image
Tool: `tools/mp3v2/cycle_model.py paths` and `coldpaths` (new). `rvprof.c` gained the cold image's cost, off by default: `--cold-text LO HI` (an I$ miss there is a PSRAM line fill, 253 cycles, B-047's RTL measurement) and `--cold-data LO HI` (uncached data window, 32 cycles per load, KB-040); `tools/mp3v2/model_link.ld` links `.cold_text`/`.cold_data` as separate ranges.

| Library, 8,850 frames | calls per frame | instructions per frame |
|---|---|---|
| `long_fast` | 95.8 | 66,017 |
| `zero_sb` | 28.8 | 3,375 |
| `short_fast` | 2.2 | 1,372 |
| `long_sb` | 0.053 | 78 |
| `short_sb` | 0.003 | 4 |

Moving both to `.cold_text` (cache model, cold minus hot, per frame):

| Case | mean | p99 | max (share of a 44.1 kHz frame) |
|---|---|---|---|
| library as it is | -21,014 | +31,396 | +63,865 (3.7 %) |
| forced worst case (every nonzero subband through the exact paths, the cost of a loud master where every block scale s > 0) | +622,369 | +810,045 | **+816,819 (46.9 %)** |

**Decision: not moved.** They are rare on average, but the plan's rule 3.2 admits cold code only when its worst case costs under 5 % of the frame; the measured worst case is 46.9 %, which on a loud master would starve the audio FIFO. (`sim/test_mp3v2_cycle_model.py` holds the rule.) The 4,736 B are attacked in step 2 instead (size-optimised in hot RAM).
**Finding (layout):** the library mean got 21 k cycles per frame *cheaper* when the two functions left hot RAM. They are never called, so this is purely the hot code's I$ layout (conflicts between `long_fast`, `alias`, the DCT32 and the front end moved). The layout is worth about 21 k model cycles per frame (about 1.4 % of the CPU); step 3 measures it on the firmware's own layout.

## 2. Size: attribution and reduction
Tool: `tools/mp3v2/size_attrib.py <player2-out>` (new): every byte of the decoder objects as the linker kept it (`nm -S` of `fw2.elf` joined with each object's symbols). Before (WP-19, DIAG=0): **hot 41,432 B, cold 2,512 B** (incl. the unit driver `poly_hw.o`, 836 B). Largest: `mp3v2_fb_decode` 5,340, `mp3v2_huff_tab` 4,106, `long_sb` 3,604, `mp3v2_dct32_core` 2,896, `long_fast` 2,756, `mp3v2_decode_frame` 2,712, `short_fast` 2,496, `fb_mag_esc` 1,364, `short_sb` 1,132, `mp3v2_fa_read_side_info` 1,016, `front_granule` 1,004, `mp3v2_imdct_channel` 964, `mp3v2_fa_read_scalefactors` 952, `mp3v2_fc_finish` 936, `mp3v2_post18` 864.

Each candidate was measured alone (size with fw2's flags; instructions per stereo frame on 12 library files x 150 frames). Rejected (cost per frame too high for the bytes): -Os on `mp3v2_fb_decode` (-864 B, +1.6 k mean / +7.3 k max instructions), `short_fast` (-184 B, +7.2 k max), `mp3v2_fa_read_scalefactors` (-112 B, +1.1 k), `mp3v2_imdct_channel` (-64 B, +0.6 k), `mp3v2_fa_plan_granule` (-92 B, +0.5 k). Kept (`MP3V2_SMALL` = `optimize("Os", "no-tree-loop-distribute-patterns")`, rv32 builds only, `spectrum.h`): `long_sb`, `short_sb`, `finish`, `alias` and `mp3v2_fc_butterfly` (these two are *faster* at -Os: -0.9 k together), `fb_mag_esc`, `front_granule`, `back_end`, `mp3v2_fa_read_side_info`, `mp3v2_hdr_parse`, `mp3v2_fa_main_data_check`, `mp3v2_fa_bands`, `mp3v2_fc_finish`, `mp3v2_decode_frame`. `front_only` (the end-of-stream pre-pass, once per track) moved to the cold image. The two header struct copies became a field copy (`copy_hdr`), since -Os would otherwise call `memcpy` and the decoder calls no libc (M-101).

| | before | after |
|---|---|---|
| decoder hot / cold (DIAG=0) | 41,432 / 2,512 B | **38,440 / 2,920 B** (-2,992 hot) |
| heap gap DIAG=0 / DIAG=1 | 18,992 / 16,016 B | **21,920 / 18,960 B** (+2,928 / +2,944) |
| stereo instructions per frame (library, 59 x 150): mean / p99 / max | 268.6 k / 323.9 k / 383.2 k | 268.2 k / 324.3 k / 386.4 k |
| back end p99 / max | 192.2 k / 195.0 k | 190.3 k / 193.4 k |
| mono mean | 157.9 k | 157.8 k |

The golden hashes are unchanged (`sim/test_mp3v2_decode.py` M-1006, 27 streams). Not done: the tables duplicated by the generated `tables.h` statics (`mp3v2_sfb_short` 117 B in fronts A and B, `mp3v2_expfrac_q30` 16 B in fronts B and C) and moving the mixed-block table (`mp3v2_sfb_mixed`, 369 B, never used by the library) to `.cold_data`. Both need a change to the generator `tools/extract_mp3v2_tables.py` (about 0.5 KB in all).

## 3. The dec_pct cycle model (WP-20 gate) and the I$ layout
Tool: `tools/mp3v2/cycle_model.py report` (new). It runs the whole decoder (`decode_rv32.c`, unit stubbed as in WP-17, built with `MP3V2_COLD_SECTION`, linked by `tools/mp3v2/model_link.ld`) on `rvprof` with the review's instruction-cycle model, the 4 KiB direct-mapped I$ and D$ (12-cycle miss) and the cold image's PSRAM cost (253-cycle line fill, 32-cycle uncached load).

**Calibration (not new):** the review's MEASURED factors against B-591: Pocket cycles = cache-model cycles x 1.15, or cacheless-model cycles x 1.3 (+/-10 %). dec_pct = Pocket cycles / (66.67 MHz x 1152 / rate) x 100, so 1 % = 17.4 k cycles at 44.1 kHz.

**Transfer check:** Helix as Player 2 ships it (`measure.py`, mode p2, the shipped stub), run in the same simulator on the same files, models at 24.6 % on 02 MacCunn (the plan says "about 24 %") and 26.9 % on Battle (B-591's track; the Pocket profile build measured 27-30 %). The calibration holds within its band, so the model can be used. A third estimate, the ratio method, scales the plan's 24 % by the Mera/Helix ratio of cache-model cycles on the same file; the factor cancels out.

**Finding: the hot loops aliased in the I$.** In the first run Mera had about 5,000 I$ misses per stereo frame (Helix 2,150), so it modelled *slower* than Helix despite running fewer instructions. Two pairs shared I$ sets: `mp3v2_imdct_channel` and `long_fast` (about 1,500 misses each per frame), and `mp3v2_dct32_core` and `tau_poly_hw_start`/`_finish`. The firmware ELF has the same overlaps: WP-19's check summed the sizes (<= 4 KiB) but did not check the addresses.

**Fix:** `MP3V2_HOT(key)` (`spectrum.h`) puts each hot-loop function in `.text.mp3v2_hot.<key>`. `fw2/platform/link.ld` (and the model link) place those sections first, sorted by key:
- DCT32 slot loop: d1 `tau_poly_hw_finish_left`, d2 `mp3v2_dct32`, d3 `mp3v2_dct32_core`, d4 `finish_slot`, d5 `mp3v2_unit_granule`, d6 `tau_poly_hw_start`, d7 `tau_poly_hw_finish` (stereo span 4,048 B, mono 3,992 B).
- IMDCT subband loop: i1 `long_fast`, i2 `mp3v2_imdct_channel`, i3 `zero_sb`, i4 `short_fast` (long-block loop 3,836 B, short-block loop 3,576 B).

The rule matches nothing in the Helix build, and the `MP3V2=0` image is still equal to `ec0f403b`'s (pinned check, DIAG=0 and 1). No code changed, so the instruction counts and the goldens stay the same.

| Model (library 59 x 150, OK MPEG-1 frames) | before layout | **after** | gate |
|---|---|---|---|
| stereo cycles/frame, cache model: mean / p99 / max | 404.3 k / 486.4 k / 575.6 k | **361.5 k / 437.4 k / 524.6 k** | 240 k (plan) |
| stereo I$ / D$ misses per frame | 5,010 / 2,274 | **1,449** / 2,274 | 1,500 / 1,800 |
| **stereo dec_pct, cache x1.15: mean / p99 / max** | 26.8 / 32.2 / 38.0 % | **23.9 / 29.0 / 34.6 %** | **<= 20 %: MISSED** |
| stereo dec_pct, cacheless x1.3: mean / p99 | 23.8 / 28.9 % | 23.8 / 28.9 % | |
| mono cycles/frame mean; dec_pct mean / p99 / max | 246.0 k; 16.2 / 18.0 / 18.3 % | **217.2 k; 14.3 / 16.1 / 16.4 %** | <= 20 %: **met** |
| mono I$ / D$ misses | 3,643 / 1,298 | 1,242 / 1,298 | 3,000 / 3,000: met |

Per review file (cache model x1.15, Mera vs Helix on the same frames): 02 MacCunn 128 k 23.0 vs 24.6 %, 05 MacCunn 320 k 48 kHz 26.9 vs 28.6 %, Tank! 21.6 vs 23.4 %, Battle 25.2 vs 26.8 %, Speech mono 14.3 vs 16.1 %. The ratio method gives 21.4-22.6 %.

**Mera is 6-11 % cheaper than Helix per frame, not the 30 % the 20 % gate needs.** To reach 20 % at the mean, stereo needs about 302 k model cycles (-60 k, -16 %). The main gap is the instruction count: 268 k mean against the plan's aim of 165-185 k. The next largest item is the D$: 2,274 misses cost 27 k cycles, mostly in `mp3v2_fb_decode` with the 4 KB Huffman table, the DCT32 and `long_fast`.

Not modelled: the unit's latency (the stub never reports busy; Helix's run has the same stub), cache pollution between frames by the main loop, the ISR and the UI (folded into the x1.15), and PSRAM contention.

## 4. Stack bound (M-104) and the I$-alias test
`tools/mp3v2/stack_bound.py` (new) compiles the decoder with fw2/build.sh's flags for MP3V2=1 plus `-fstack-usage` (every frame is "static"), links it as the firmware does, and takes the call graph from the linked code. It finds no indirect call and no recursion. The libgcc 64-bit shifts are leaf functions that keep no stack frame (checked).

| Root | bound | worst path | gate 1,536 B |
|---|---|---|---|
| `mp3v2_decode_frame` | **2,096 B** | decode_frame 160 -> front_only 240 -> front_granule 144 -> **mp3v2_fb_decode 1,504** -> fb_mag_esc 48 | **MISSED by 560 B** |
| `mp3v2_init` / `mp3v2_reset` | 480 / 464 B | -> mp3v2_unit_selftest 432 -> tau_poly_hw_finish 16 | met |

Without the end-of-stream pre-pass, the frame call needs 1,856 B, still over the gate. The cause is front B's per-band scale array `fb_bq_t sc[39]` (1,248 B) on the stack, which also breaks the plan's own rule "no stack arrays above 256 B". Fix options (not done; they touch front B's internals and would save about 1.2 KB): compute each band's scale when the band starts, or put the array in the state's `sub` scratch if it fits next to the front-end scratch. For comparison, Helix's measured peak was 1,672 B.

`sim/test_mp3v2_stack.py` (new) records the bound as a ratchet and prints GATE MISSED. Its red cases: a variable-length array is reported; a 2 KB array in `back_end` moves the worst path through `back_end`; recursion is reported.

The I$-alias test is in `sim/test_p2_mp3v2_build.py`. For each of the four hot loops, no two functions may hold different code lines in the same I$ set of the firmware ELF (DIAG=0 and 1). Red case: the same build without the link rule fails the test on all four loops (for example `mp3v2_imdct_channel` and `long_fast` share 31 sets).
