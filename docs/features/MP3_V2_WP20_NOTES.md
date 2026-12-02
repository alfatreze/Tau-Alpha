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
