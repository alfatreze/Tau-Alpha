# Talos engine v2: conformance plan (v0.2, goes with `TALOS_ENGINE_V2_CONTRACT.md` v0.2)

**Status:** plan, 2026-11-26, audit B-1178 (v0.1) and B-1182 (v0.2). Built so far: the oracle-side probe `sim/tb_talos_v2_contract_probe.v` (B-1178); the G1 model written from contract v0.1 by a separate author and its 1,013 vectors (`tools/talos_v2_model/`, B-1181); the classified differential harness (oracle side, B-1181: 0 UNAPPROVED). Rule identifiers (C-...) and tags are the contract's.
**Two sides.** The **oracle side** (the contract author and the coordinator) may run the old engine (`src/fpga/core/tau_talos.sv` as shipped, `sim/oracle/tau_talos1_oracle.sv`, Gallery's engine at `26d9b1c` in a separate tree) to cross-check goldens. The **author side** (the clean-room implementer) receives only the package of section 10. No vector is copied from old-RTL output into the package; old-RTL runs only confirm that the model and the oracle agree, class by class.

## Changes in v0.2
| # | Change | Source |
|---|---|---|
| 1 | G1 exists (v0.1 model); it is **rebuilt cold from contract v0.2** by an author who has not read v0.1's model or the oracle results, then the differential is re-run (section 3.3); the package waits for both | D-T25 (4) |
| 2 | 2.1 (b): the initial pattern repeats every 65,536 words (statement "every untouched word is distinct" withdrawn); vectors that must tell the buffers apart write marks | differential U3 |
| 3 | 2.1 (e): the CRC is defined (algorithm, byte order, range) | GAP-27 |
| 4 | 2.2 V-DSB: strides 512 and 1,023 (1,208 is not a 10-bit stride) | GAP-31, CON-3 |
| 5 | 2.2: new sets V-WIDE, V-OVL, V-REV, V-CAP; extended V-FILL (two requests), V-DBUF (marks, row first word, racing change), V-CHAR (both refit tables), V-SBLIT (burst edges), V-RECT/V-CHAR (2^19 row edge), V-RST (fill state kept) | contract v0.2 |
| 6 | 3: classes IMP-TEXT-DARK (c = 5 only), IMP-TEXT-LIGHT (Q2), IMP-FILL-NOLOSS (now a CHANGE), IMP-SBLIT-BURST (speed only), OPT-IN classes; TIMING and PARAM bookkeeping classes | contract v0.2, B-1181 |
| 7 | 5: M2 redefined; mutants M21..M32 for the new rules | CON-5, contract v0.2 |
| 8 | 7: the realistic path is the R4 bench (port-level version for the package); CPU-load runs compared on the same load | contract 7.1 |
| 9 | 10: allow-list and checklist: the oracle-side documents of B-1181/B-1182 are excluded; the package needs the cold re-run | D-T25 (4) |

---

## 1. Golden sources

| Golden | What it is | Used for | Side |
|---|---|---|---|
| G1 the model `tools/talos_v2_model/` | Python, written from the contract only. v0.1 version imported (B-1181); **v0.2 version: rebuilt cold from contract v0.2** (section 3.3) | every vector handed to the author; the per-word expected value in the differential | both (the model's source and vectors go to the author; `run_diff.py`, `oracle_experiments.py`, `summarize_diff.py`, `meter_tick_logs.js`, `tick_cost_estimate.py` are oracle side) |
| G2 `sdk/sdk/conformance/canvas.py` | the SDK's model of the pack host table | C-RECT-1, C-BAR-1, C-BLIT-1, C-BLIT-3, C-SBLIT-1/2, C-CBLIT-1, C-MAP-1 | both (public) |
| G3 `tools/meters/preview/tau_fb.js` | the lab twin (also the lab-only `Fb.blend` modes 1..4) | the same rules plus C-BLIT-4 | both (public) |
| G4 Gallery bench cases (`sim/tb_mp3_fb.v` at `26d9b1c`) | DSBLIT seven cases, CORNERS geometry and ordering | C-DSB-1, C-CORN-1: re-expressed as G1 vectors with the real parameters (GAP-18), cross-checked on Gallery's engine | oracle side reads; author gets G1 vectors |
| G5 Gallery 1.0.0 real-picture goldens (D-T22) | thumbnails through DSBLIT and CORNERS | C-DSB-1, C-CORN-1 on real pictures | both |
| G6 Gallery viewer frame (`sim/tb_tau_gfx_view.v`, base 4,096, viewer stride 1,208, 576,000 pixels; `DBL=1` runs) | whole-frame pixel compare | C-VIEW-1/2, C-DBL-1 | ported to the new tree (port-level) |
| G7 measured oracle outputs (probe, `tb_tau_gfx_move`, `tb_tau_gfx_t3`, `tb_helios_dbuf`, `tb_tau_gfx_fill`, `tb_tau_gfx_cblit`, `run_gfx.sh`, `run_gfx_cost.sh`, the differential) | facts about the shipped engine | confirm G1 on MATCH rules; costs (contract 7.1) | oracle side only |
| G8 data for the vectors (GAP-18) | the font images (the shipped Latin-1 atlas, the ROM atlas), the corner table Helios uses, `themes/*.json` palettes, the real CLUTs of the Waterfall pack | CHAR, RRECT, CBLIT vectors | both (data only) |
| G9 the weight tables and `tools/derive_text_weights.py` (corrected in v0.2: the fit uses C-CHAR-3's arithmetic; `sim/test_derive_text_weights.py` checks the tool against C-CHAR-3 on all 104,448 field cases) | data and method | C-CHAR-4, C-CHAR-7 | both |
| G10 Tau V / Tau Μ old-player drawing sequences | real streams for COPY, RRECT, RUN, CHAR scales | MATCH rules | oracle side extracts streams; author gets G1 vectors |

**Gaps to close before the hand-off:**
1. G1 rebuilt cold from v0.2 (section 3.3) and the differential re-run with 0 UNAPPROVED.
2. `canvas.py` and `tau_fb.js`: SBLIT output rows clamped to 127 and BAR `lit` clamped to `h` (D-T21, D-T23 Q6). Until then the replay of 2.3 skips SBLIT calls with more than 127 output rows and BAR calls with `lit > h` (count them; expected 0 in the shipped packs).
3. G5 captured; G10 streams extracted; G8 data assembled.
4. DSBLIT and CORNERS realistic-path ceilings measured on Gallery's engine (contract 7.1).
5. A port-level version of the realistic cost bench (no white-box reads of the old engine) for the package (contract 7.6).

---

## 2. Directed vectors

### 2.1 Vector format (what the author receives)
One JSON-lines file per vector set. A vector = (a) the build parameters; (b) the initial memory image as a list of (word address, words) regions plus a pattern for the rest: word `k` holds `(k * 0x9E37 + 0x1234) mod 2^16`. **The pattern repeats every 65,536 words**; buffer 1 starts at 1,048,576, a multiple of it, so untouched words of buffer 0 and buffer 1 are equal: a vector whose result depends on which buffer is read (fills, double-buffer cases) writes distinct marks into both buffers first; (c) the CLUT (all 256 entries), font and corner-table contents; (d) a sequence of CPU actions: sticky writes, `text_light`, `dbuf_cpu_buf`, flip requests, vertical-blank edges, fill requests, pushes (all `cmd_*` fields including `cmd_rev`), "wait for idle", "fence", "step", reset; (e) the expected memory as regions that must match word for word plus **a CRC of the whole memory: CRC-32 with the zlib/IEEE 802.3 definition (reflected polynomial `0xEDB88320`, initial value `0xFFFFFFFF`, final XOR `0xFFFFFFFF`, as Python `zlib.crc32`), over all 2^25 words in ascending address order, each word as two bytes low byte first (little-endian)**; (f) for status vectors, the expected register reads at given points. A fill whose words are compared follows a "wait for idle" (C-FILL-6). The bench requirement: every vector runs on the functional stub and on the realistic model, with the monitors of 2.4 armed.

### 2.2 Per command and per rule
| Set | Rules | Cases (each with the CPU buffer 0 and 1 where it applies) |
|---|---|---|
| V-RECT | C-RECT-1, C-RUN-1, C-MAP-1, C-GEN-1, C-GEN-3 | w, h in {0, 1, 2, 127, 128, 400, 511} x {0, 1, 2, 16, 359, 360, 511}; row starts, row ends (x + w = 512), stash rows, row 359/360 straddle, the last legal row before 2^19 and one past it (OOD) |
| V-BAR | C-BAR-1 | h in {1, 10, 200, 511}; lit in {0, 1, h-1, h, h+1, 127, 128, 511}; w 0 and 1..511 |
| V-CHAR | C-CHAR-1..7, C-FONT-1 | every code 0..255 at 1x with the font RAM (both `text_light` values); every code 0..127 with the ROM; the 16 scale combinations for 10 codes; fg/bg: black/white, white/black, the theme palettes (G8), channel extremes; tables: the v0.2 defaults, the shipped dark and light tables (classes); a cell crossing 2^19 (OOD) |
| V-COPY | C-COPY-1 | w 1, 2, 126, 127; h 1..20; overlaps left/right/up/down; both CPU buffers |
| V-BLIT | C-BLIT-1..7, C-ORD-1/2 | bases 0, 2^24, 2^25 - 2^16, strides 0, 1, 511, 512, 513, 1023; w 1..127 edges; plain, key (row start, row end, every word), blend modes 0..7 with alpha 0, 1, 127, 128, 254, 255 and channel extremes; key + blend; overlaps A (left), B (down in one command, MATCH), C (down in chunks) |
| V-SBLIT | C-SBLIT-1..5 | sizes 1, 2, 3, 42, 43, 63, 64, 127, 128, 200; selectors 0..3 per axis; both clamps (60 x 60 at 3x); key and blend on (no effect); **burst edges: a source row crossing a 1,024-word page, a source at the top of 2^25, stride 0**; SBLIT onto its own source one row down (C-ORD-1) |
| V-CBLIT | C-CBLIT-1..4 | random palettes; REINDEX 0, 1, 200, 255; high byte non-zero; key and blend on (ignored) |
| V-RRECT | C-RRECT-1/2 | r 0..15 and the field 16, 64, 127; tables zero, monotone, Helios' (G8); w, h at the domain edges |
| V-CORN | C-CORN-1 | Gallery's four cases plus the V-RRECT sweep; feature off: no-op |
| V-DSB | C-DSB-1..3 | Gallery's seven cases with their real parameters (G4); extents 0, 1, 126, 127 and clamped; **strides 512 and 1,023**; key and blend on (ignored); SBLIT-style self-overlap; G5 thumbnails |
| V-FENCE | C-FENCE-1, C-RET-1, C-IDLE-1/2 | FENCE alone, after each class, 50 in a row, among 300 pushes into an unavailable memory |
| V-ESC | C-ESC-1, C-OP-1 | opcodes 10..15 with every feature off and on; sub-opcodes 0, 1, 63 |
| V-DBUF | C-DBUF-1..4 | marks in both buffers; every frame-offset command with the CPU buffer 1 straddling row 360; **a row starting at 359*512 + 500 (moves whole)**; blit-class never offset; flips requested 0, 1, 2 times before an edge; **a `DBUF_CPU` change while a tall RECT is queued (rows whole, which rows: timing class)**; reset with the displayed buffer 1 (FREE: either result) |
| V-FILL | C-FILL-1..6 | marks in both buffers; lines 0, 1, 358, 359 with each displayed buffer; **lines 360, 600, 1023 with the displayed buffer 1 (read buffer 0)**; a request during a long command of every class; **two requests 0, 1, 100, 399, 400 cycles apart (lines n, n+1 and n, n), three back to back, two during a 511 x 300 RECT (all served, in order)** |
| V-STAT | C-Q-1..4, 4.3 | 255 kept and 45 dropped of 300 pushes with the memory unavailable before the first push; **the same with one command already dispatched (256 in the engine, 44 dropped)**; free counting; overflow saturation |
| V-RST | C-RST-1..5, C-REG-1..2 | reset with a full queue, during a fill, during each class; sticky and memory unchanged; **`fill_seen` and `fill_done_line` kept**; selector 7 sequence; 4,097 font loads |
| V-VIEW | C-VIEW-1..6, C-DBL-1 | G6 frames: UI, then viewer at a vblank, with and without the doubler; slow memory; base and stride changed mid-frame; base near 2^25 |
| V-WIDE (new) | C-WIDE-1/2, C-BLIT-6 | BLIT, COPY, CBLIT at w = 127, 128, 129, 255, 256, 400, 511 with `FEAT_WIDE` 1 (compared) and 0 (safety only: no bad request); key, blend, overlaps left/right inside a row, stride 0, base near 2^25 |
| V-OVL (new) | C-OVL-1/2, C-ORD-2 | COPY and BLIT 64 x 12 moved left 1, right 1, right 5, up 1, down 1, down 3; with key and blend; strides equal (512, 511, 513) and unequal (OOD under the opt-in); `FEAT_OVERLAP` 0 and 1, `FEAT_WIDE` both ways |
| V-REV (new) | C-REV-1/2, C-IF-6 | every command class with `cmd_rev` 1: BLIT, COPY, CBLIT rows bottom-up (write log order), the down-overlap cases give the snapshot result; every other opcode unchanged |
| V-CAP (new) | C-CAP-1, C-PAR-1..3 | `GFX_STATUS[24:17]` in each of the 8 matrix configurations plus WIDE and OVERLAP; illegal parameter sets fail elaboration |

### 2.3 Public-artefact replay (R3)
Replay the host-table call sequences of `sdk/sdk/conformance` and the lab `log` of each shipped pack through `fw2/gfx/gfx.c` semantics (`sim/p2_gfx_harness.c`, `sim/test_p2_gfx.py`, `sim/test_p2_blit_check.py` compile `gfx.c` for the host; a back end turns its register writes into pushes for the RTL bench) and compare the visible frame with `canvas.py`'s picture. Text is excluded (the models draw blocks). The host scale map is 1→0, 2→2, 3→3 (`gfx_sblit`).

### 2.4 Monitors armed on every run
Memory-protocol monitor (C-MEM-1..5, 7, 8); write-rectangle monitor (every write inside the commanded rectangle of the command that wrote it, or its companions; a keyed word may or may not appear, C-BLIT-7); retirement monitor (one retirement per accepted push, in order; FENCE count = FENCEs retired); fill-wait monitor (C-FILL-2); fill-order monitor (C-FILL-3: every request served once, in order, its own line); word-count monitor (contract 7.3 ceilings per command).

---

## 3. The classified differential (R1)

### 3.1 Oracles and method
**Oracles.** The shipped `tau_talos.sv` frozen at its hash (copied to `sim/oracle/tau_talos2_oracle.sv` when the new file takes its name); for the GALLERY set, Gallery's engine at `26d9b1c` in a separate tree. The harness is `tools/talos_v2_model/run_diff.py` with `sim/tb_talos_v2_diff.v` (oracle side, B-1181).
**Method.** The same stream, memory image and handshake stimulus go into the oracle bench and the new-engine bench. Every differing word is attributed to the last command that wrote it in either run and classified:

| Class | Predicate | Expected value | Approval |
|---|---|---|---|
| IDENTICAL | default | old = new = model | |
| IMP-TEXT-DARK | last written by CHAR with `text_light` = 0 (or copied onward from such a word) and the coverage of the pixel is **5** | model with the v0.2 dark table | C-CHAR-4, D-T21, D-T25 |
| IMP-TEXT-LIGHT | last written by CHAR with `text_light` = 1 and coverage 1, 4, 7, 8, 9, 10, 11, 12 or 13 (or copied onward) | model with the v0.2 light table | C-CHAR-7, D-T23 Q2, D-T25 (owner item O3) |
| IMP-RESERVED-NOOP | the old run's last writer is an opcode the new build does not implement | the value before that command | C-OP-1, D-T23 Q3 |
| IMP-FILL-NOLOSS | a fill request the old engine merged or lost is served | the line is filled and reported | C-FILL-3, D-T24 item 5 |
| IMP-WIDE, IMP-OVERLAP, IMP-REV | only in builds with `FEAT_WIDE`, `FEAT_OVERLAP`, or vectors with `cmd_rev` = 1 | model | C-WIDE-1, C-OVL-1, C-REV-2 |
| OOD | the command is outside its legal domain, abandoned by a reset (C-RST-2), or a setting changed while busy (C-ORD-5) | safety monitors decide | C-GEN-2 |
| TIMING (bookkeeping) | a read or fill taken while the transaction-level model still held unexecuted commands; accept/drop decisions after the old engine had drained part of the queue (the model is then replayed with the old engine's decisions) | compared after alignment | not an engine finding |
| PARAM (bookkeeping) | a vector built with parameters the old engine cannot express (for example the v0.2 light table in a vector run before O3 is decided) | model | not an engine finding |
IMP-SBLIT-BURST is speed only and needs no pixel class: V-SBLIT must stay IDENTICAL. Anything else is **UNAPPROVED = REGRESSION = FAIL**, printed with the seed, the command index, its fields and a shrunk replay. Triage: new-engine bug / model bug (fix contract and model, re-review) / old-engine behaviour outside the domain (tighten the generator, record in the contract) / proposed improvement (a new class, approved only by the owner in `docs/project/DECISIONS.md`). The new engine must also equal G1 on every word of every legal-domain vector.

### 3.2 Results so far (oracle side, B-1181, model v0.1)
1,013 vectors, 0 UNAPPROVED; the findings U1..U9 produced the v0.2 changes. Not a gate for the hand-off: the gate is 3.3.

### 3.3 The cold re-run (required before the hand-off)
1. A model author who has not read the v0.1 model, its gap list or the oracle results rebuilds G1 from contract v0.2 (and this plan's sections 1, 2, 4 to 10) alone, with the change list of `TALOS_ENGINE_V2_CONTRACT_V02_NOTES.md` section 2 as the oracle side's expectation (the author is not given it).
2. The oracle side re-runs the full differential (`make talos-v2-diff`) with the new model: 0 UNAPPROVED, with IMP-TEXT-DARK now at c = 5 only.
3. Any new gap goes back into the contract (v0.3) before X1.

---

## 4. Constrained-random stream generator (`tools/talos_fuzz/`, phase 2)
* **Seeds:** one 32-bit seed per run, printed; 200 seeds per gate run; any failing seed is kept as a regression vector.
* **Opcode mix:** *Real*: RECT 45 %, CHAR 30 %, BLIT 10 %, BAR 5 %, CBLIT 4 %, SBLIT 2 %, FENCE 4 % (refined by the replay). *Uniform*: every opcode 0..15 equally, `cmd_rev` 0 or 1 with probability 0.1.
* **Sizes:** w and h half from edge values (0, 1, 2, 126, 127, 128, 255, 256, 359, 360, 400, 511), half uniform in the legal domain; blit-class w in 1..127 (1..511 with `FEAT_WIDE`) in legal mode, 1..511 in OOD mode.
* **Addresses:** visible rows, stash rows, columns 400..511, row 359/360 straddles, rows ending at x = 511, page edges, near 2^19 (legal side of C-GEN-3, and past it in OOD mode), bases near 2^24 and the top of 2^25; overlaps in four directions with probability 0.2.
* **Sticky and memory state** (including `text_light` and `dbuf_cpu_buf`): changed only after a FENCE has retired (legal mode); at random points in OOD mode.
* **Hazards:** overlapping copies; queue back-pressure (memory unavailable for 0..20,000 cycles while 300 pushes arrive, before and after a first dispatch); fence storms; flips at random times; viewer mode switches; memory stalls; fill requests every scanline with jitter, plus doubled, close and missing ones; reset mid-run (1 run in 20).
* **Real streams:** the packs' lab logs, the UI views through the `gfx.c` harness, G10, Gallery firmware sequences.

---

## 5. Mutations the new engine's benches must kill
| # | Mutant | Killed by |
|---|---|---|
| M1 | rectangle one column short / one row long | V-RECT, write-rectangle monitor |
| M2 | BAR paints above the bar when `lit > h` (no clamp) | write-rectangle monitor, V-BAR `lit = h + 1` (inside the bar the result is the same: CON-5) |
| M3 | glyph index without bit 7 / Latin-1 range one glyph off | V-CHAR codes 0x80..0xFF |
| M4 | weight table select ignored / tables swapped | V-CHAR both polarities |
| M5 | mix rounded instead of floored | V-CHAR channel extremes |
| M6 | blend with weight 255 instead of 256 | V-BLIT alpha sweep |
| M7 | key ignored / key applied to SBLIT, CBLIT or DSBLIT | V-BLIT, V-SBLIT, V-CBLIT, V-DSB |
| M8 | SBLIT without the row clamp / source column `i` | V-SBLIT |
| M9 | CBLIT without REINDEX / without the lookup | V-CBLIT |
| M10 | RRECT/CORNERS cut index `k` / corners in fg / CORNERS with the fill | V-RRECT, V-CORN |
| M11 | DSBLIT truncating average / wrong neighbour row / green from 5 bits / step capped | V-DSB |
| M12 | double-buffer offset on blit-class, or decided per word instead of per row | V-DBUF |
| M13 | flip immediate instead of at vblank | V-DBUF, V-FILL |
| M14 | FENCE retires early / counts every command | V-FENCE, retirement monitor |
| M15 | idle ignoring an in-flight command | V-STAT |
| M16 | overflow not counted / full queue accepting | V-STAT |
| M17 | fill of 399 words / wrong half / no priority | V-FILL, fill-wait monitor |
| M18 | a zero-length or 513-word request | protocol monitor |
| M19 | row written before its source row is read | V-BLIT case A, V-SBLIT self-overlap |
| M20 | viewer chunk step 399 / stride ignored / doubler not halving | V-VIEW |
| M21 | the buffer-1 offset applied to fill lines >= 360 | V-FILL lines 360, 600 |
| M22 | `fill_seen` / `fill_done_line` cleared by reset | V-RST |
| M23 | the second of two close fill requests dropped | V-FILL, fill-order monitor |
| M24 | the second fill reported as the first line / written into the first's half | V-FILL |
| M25 | the old dark (or light) table built in | V-CHAR |
| M26 | wide rows taken modulo 128 with `FEAT_WIDE` = 1 | V-WIDE |
| M27 | a wide row written chunk by chunk before the whole row is read | V-WIDE right-overlap case |
| M28 | top-down order kept with `FEAT_OVERLAP` = 1 | V-OVL down cases |
| M29 | `cmd_rev` ignored / applied to RECT | V-REV |
| M30 | SBLIT burst one word short at the row end | V-SBLIT burst edges |
| M31 | capability bit wrong for a configuration | V-CAP |
| M32 | the CPU buffer re-read within a row (row split) | V-DBUF racing change, row-whole check |
The mutants are parameters of the new file, default 0, never set in a build, listed in its header and run by one Makefile target.

---

## 6. Feature-set matrix and structural checks
* **Simulation, 8 configurations** (D-T22): all off; CORNERS; DSBLIT; ESC; VIEW; VIEW + DBL; GALLERY; CORNERS + DSBLIT; plus TAU + WIDE, TAU + OVERLAP, TAU + WIDE + OVERLAP for the opt-ins. Base parameters `BLIT_BLEND_ENABLE`, `DBUF_ENABLE`, `FONT_RAM_ENABLE` = 1 in each, plus one all-defaults (0) configuration. Each runs the base sets, its feature's sets, the random differential (200 seeds) and the mutant sweep.
* **All-off proof:** (1) the all-off build passes every base vector and the differential with 0 UNAPPROVED (author); (2) a `quartus_map` probe of the all-off build gives the same counts as a build with the feature code removed (coordinator, B-1177 method).
* **Map-level resource gate:** contract 7.5; the opt-ins measured separately for the owner.
* **Lint:** `make rtl-lint` clean; no latch; one write port per inferred RAM.

---

## 7. Performance benches and how cost is measured
1. **Functional stub** (stand-alone, in the package): dispatch-to-retire cycles per class, from the port protocol (no internal signals). Context figures: contract 7.1. Clocks as contract C-IDLE-2.
2. **Realistic path (the R4 bench):** `tau_gfx` with the scan-out filling every line, `sched_a`, the PHY and the chip model; nine repeats per class at different addresses and phases; no CPU traffic for the ceilings of contract 7.1; a second run with the CPU hammer (`run_gfx_cost.sh 1`) compared engine against engine on the same load. The oracle-side bench (`sim/sdram_sched_a/tb_a_gfx_cost.sv`) reads an internal signal of the old engine; the package gets a port-level version (gap 5 of section 1).
3. **Fill-wait monitor:** worst cycles from a request being seen to its read request on the package's mixed stream; shipped 131; requirement at most 600 (C-FILL-2).
4. **Fence latency:** shipped 6 / 10 `clk_sys`; requirement 12 / 20 (C-IDLE-2); FENCE dispatch to retire at most 4 `clk_sdram`.
5. **SBLIT burst:** cycles per output pixel for 40 x 40 at 1x/2x/3x on the realistic path; ceiling 16.9, target 4.0 (owner item O4).
6. **Meter-tick replay:** each pack's lab log through the `gfx.c` harness into both engines on the realistic path; engine-busy cycles per tick (oracle side: the estimate `tick_cost_estimate.py` is context only).

---

## 8. Host verification gates before a fit (in this order)
1. The new file elaborates in all configurations of section 6; illegal combinations stop (V-CAP).
2. Directed sets of 2.2 on the stub: all pass against G1 (v0.2, cold-rebuilt).
3. The ported Gallery viewer bench (G6) with and without the doubler.
4. The classified differential: 200 seeds legal mode, 50 seeds OOD mode, the real-stream corpus; 0 UNAPPROVED.
5. Existing benches passing against the new engine: `test-rtl-gfx-t3` (and its mutants), `test-rtl-gfx-status-soc`, `test-rtl-helios-dbuf` (DBUF 1 and 0), `test-rtl-gfx-move`, `test-rtl-gfx-fill`, `test-rtl-gfx-cblit`, `test-rtl-font-ram`, `test-rtl-font-soc`, `test-rtl-scanout-trace`, `sim/sdram_sched_a/run_gfx.sh`, `test-rtl-wdog-soc`.
6. The mutant sweep: every mutant of section 5 killed.
7. Performance gates of section 7.
8. Lint and the map-level resource gate.
9. The similarity audit and copy-aware blame (`TALOS_ENGINE_V2_CLEANROOM_PROCESS.md` section 5).
10. Review X3 (Cyclone V RTL/timing review, including the crossings of contract 2.7 and C-FILL-4).
Then one fit, two seeds (D-T21).

---

## 9. Pocket proof
**Existing rows to compare with DEV 196 to 198 (B-900, B-902, B-904):** Check page all PASS; `GFX SCAN LATE` 0; `GFX Q OVF` 0; `GFX FENCE TMO` 0; `GFX HW FENCE` 2; `UNDER RING` 0; `GFX FENCES`, `GFX FENCE CYC`, `GFX CMDS`, `GFX STALLS`, `GFX STALL CYC`; the per-meter `M ...` rows (contract 7.2); `SDA ENG BAD` 0, `SDA SCAN WAIT` not worse; the SDRAM soak; `BLIT OPS`/`BLIT BAD`; the hang packs; screenshots of every view and meter against reference images, where text differs only at **dark coverage 5** and the light levels of IMP-TEXT-LIGHT.
**New rows (registered Diagnostic features in `fw2/diag_features.json`):** `GFX CAPS`; `GFX ENGINE`; per-opcode command counters.
**Gallery (at its import):** its M0 test page, the grid with rounded thumbnails, 2x and 4x zoom, `make test-gallery-ci`.

---

## 10. The hand-off package (allow-list) and the checklist
**The author receives (a fresh single-commit tree built by `git archive` of this list):**
1. `docs/specs/features/talos/TALOS_ENGINE_V2_CONTRACT.md` v0.2 and this plan (sections 1, 2, 4 to 10; section 3's class table without the oracle file names).
2. The **cold-rebuilt** G1 model source (v0.2) and its vector files, but not the oracle-side tools of `tools/talos_v2_model/` (`run_diff.py`, `oracle_experiments.py`, `summarize_diff.py`, `meter_tick_logs.js`, `tick_cost_estimate.py`); the weight tables, `tools/derive_text_weights.py` and its test; the G8 data; the black-box `font_ram.v`/`font_rom.v`.
3. Interface files: `docs/specs/reference/TALOS_SCANOUT_CONTRACT.md`; `docs/specs/features/memory/SDRAM_CONTROLLER_CONTRACT.md` section 4; the header comment of `tau_sdram_a_gfx_if.sv`; `tau_cdc_gray_ctr.sv`, `tau_cdc_gray_bus.sv`; a stub `tau_gfx.sv` port shim; the functional stub and the mixed stream; the port-level realistic bench; `sdk/docs/HOST_TABLE.md`, `tau_meter.h`, `canvas.py`, `tau_fb.js` (after the clamp fixes); `docs/specs/reference/MMIO_ALLOCATION.md` rows of the engine registers.
4. `docs/project/PROJECT_RULES.md` items 5, 6, 7, 9 and the Cyclone V guidance of the `analogue-pocket-dev` skill.
5. The bench requirements: sections 2.4, 5, 6, 7 and 8 of this plan.

**Checklist** (the coordinator ticks each item; a reviewer who did not write the package re-checks):
- [ ] The cold G1 re-run of 3.3 is done and the differential shows 0 UNAPPROVED with the v0.2 model.
- [ ] No file from `src/fpga/core/tau_talos.sv`, `sim/oracle/`, `src/fpga/core/mp3_*`, `legacy-harpmudd/`, `docs/archive/` engine copies, or Gallery's engine, in any form.
- [ ] None of the oracle-side documents and tools: `TALOS_ENGINE_V2_DIFFERENTIAL_RESULTS_2026-11-25.md`, `TALOS_ENGINE_V2_G1_GAPS_2026-11-25.md`, `TALOS_ENGINE_V2_CONTRACT_V02_NOTES.md`, `sim/tb_talos_v2_diff.v`, `sim/sdram_sched_a/tb_a_gfx_cost.sv`, `run_gfx_cost.sh`, the oracle tools listed in item 2, `sim/tb_talos_v2_contract_probe.v`.
- [ ] No old internal identifier in the contract, this plan or the model (grep against the coordinator's list; only port and MMIO names may match).
- [ ] No sentence copied from the old engine or `tools/host/blit_reference.py` (8-word shingle check over the contract and the model).
- [ ] Every vector produced by G1 (version and seed in the file), none dumped from an old-RTL run.
- [ ] The weight tables are the v0.2 tables (dark; light per owner item O3), with the method.
- [ ] Gallery material only as G1 vectors, G5 pictures and the ported G6 bench.
- [ ] The scoping report, the Gallery features scoping, the consumer import plan, `docs/specs/reference/TALOS.md`, the Talos reviews, the `TALOS_*` result notes, `TALOS2_REIMPLEMENTATION_PLAN.md` and the provenance measurements are absent.
- [ ] The tree's file list and hash are recorded in `docs/legal/PROVENANCE.md`.
**Known residual exposure:** the contract and this plan were written by a session that read the old engine and Gallery's engine; X1 reads them cold and lists every sentence that looks like an old-design description rather than behaviour.
