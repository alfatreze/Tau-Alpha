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
