# Talos engine v2: behavioural contract (v0.3, for the cold model re-check G1 and then review X1)

**Status:** v0.3, 2026-12-11 (v0.2 of 2026-11-26 plus the clarifications of `TALOS_ENGINE_V2_CONTRACT_V03_DRAFT.md`, approved in D-T27; marked **[v0.3]** below). Documents only: no RTL, no firmware, no fit. Audit entries B-1178 (v0.1) and B-1182 (v0.2).
**Decisions honoured:** D-T18 (every command is kept), D-T19 and D-T22 (Gallery's features as build-parameter features, named sets, escape opcode, viewer registers above `0x200`, capability bits, `CORE_VERSION` namespace), D-T20 (no inherited text in what ships), D-T21 (regression definition R1 to R10, SBLIT 127-row clamp is the contract, improvements behind capability bits), D-T23 (Q1 to Q6), D-T24 (improvements 1 to 6), D-T25 (text-weight correction, Q7 answered as FREE, the drawing-buffer finding, the v0.2 process), D-T12 (no invented performance need), D-T07 and D-P01 (clean room, behaviour only, no copyleft).
**Who reads it:** the cold G1 model author (rebuilds the model from this text alone), the clean-room RTL author (with the vectors and the interface package, `TALOS_ENGINE_V2_CONFORMANCE_PLAN.md` section 10), reviewer X1 (who has read neither the old engine nor the scoping documents), the owner. The author must not read the files listed in `TALOS_ENGINE_V2_CLEANROOM_PROCESS.md` sections 3 and 8. This file is the behaviour; where it is silent the author asks, it does not guess.
**Location note:** the process document names `docs/research/` for this file; it lives in `docs/features/` next to the scoping documents. Same content either way.

## Change log

### v0.2 (2026-11-26, B-1182)
Sources: **CMP-n** = item n of the comparator's change list (`TALOS_ENGINE_V2_DIFFERENTIAL_RESULTS_2026-11-25.md` section 8, oracle side); **GAP-nn**, **CON-n**, **OLD-n**, **UNCHK-n** = the G1 model author's gaps, contradictions, old-design passages and uncheckable requirements (`TALOS_ENGINE_V2_G1_GAPS_2026-11-25.md` sections 1 to 4); **D-Tnn** = `docs/project/DECISIONS.md`.

| # | Where | Change | Source |
|---|---|---|---|
| 1 | 1.3, 3.4 C-CHAR-4, new C-CHAR-7 | Text tables replaced by the fit made with the engine's own arithmetic (C-CHAR-3); method and error metric stated. Dark `0 4 6 7 8 9 10 11 12 13 13 14 15 15 16 16` (differs from the shipped table at c = 5 only); light `0 0 1 2 2 3 4 4 5 6 7 8 9 11 13 16` (taken per Q2) | CMP-1, GAP-24, D-T23 Q2, D-T25 (1) |
| 2 | 1.3 new C-PAR-2 | `VIEW_LINE_WORDS` rule applies only with `VIEW_ENABLE`; VIEW needs `FILL_WORDS` 400; at most 2,048 | CMP-2, GAP-01, GAP-22, CON-2 |
| 3 | 1.3 new C-PAR-3 | each text weight 0..16; a larger value stops elaboration | CMP-14, GAP-23 |
| 4 | 1.3 `CBLIT_BURST` | stated as a parameter with no behavioural effect (old-design wording removed) | D-T23 Q5, OLD-1 |
| 5 | 1.3 | the old engine's mutation hooks no longer mentioned; mutants are the plan's | OLD-2 |
| 6 | 1.3 new C-SOC-1 | the 40 MHz video requirement is a SoC elaboration check, not the engine's | GAP-03 |
| 7 | 1.4 | named sets state `BLIT_BLEND_ENABLE`, `DBUF_ENABLE`, `FONT_RAM_ENABLE` | CMP-13, GAP-02 |
| 8 | 1.5 | capability bits narrowed to `R_GFX_STATUS[24:17]`: 17..21 features, 22 wide rows, 23 overlap-safe copy (D-T23 Q4, D-T24 item 6), 24 reverse row order (**proposal**) | D-T23 Q1/Q4, D-T24, CMP 8.4 |
| 9 | 2.1 | new ports `cmd_rev`, `gfx_caps[7:0]` (was `[13:0]`); port table stated as the drop-in interface | D-T24 item 3, OLD-11 |
| 10 | 2.2 | decode width: 9 bits confirmed (the "8 bits" sentence in `MMIO_ALLOCATION.md` is stale) | CMP-14, GAP-04, CON-4 |
| 11 | 2.2.1 | `FB_GO` bit 23 = reverse row order (C-IF-6); `FB_*` and `FB_STALL` are SoC registers cleared by the CPU reset | D-T24 item 3, D-T25 (4), CMP-4, CMP-14, GAP-08, GAP-28 |
| 12 | 2.2.2 | C-REG-1: selector 7 writes REINDEX and returns to 0 (MATCH); font load count wraps modulo 4,096 (new C-REG-2); `DBUF_CPU` write in a build without DBUF: not observable (FREE) | GAP-06, GAP-10, GAP-11, CMP-14 |
| 13 | 2.2.2 C-ORD-4, new C-DBUF-4 | `text_light` and `dbuf_cpu_buf` join the fence-before-change rule; the CPU buffer is taken per row, on the row's first word: **pinned behaviour that firmware must respect** | CMP-8, GAP-29, D-T25 (3) |
| 14 | 2.2.3 C-IF-5 | the viewer block at `0x280..0x290` is decided (was PROPOSAL); 10-bit decode required; firmware tests capability bit 20 first | D-T23 Q1 |
| 15 | 2.3 C-Q-2 | "held" and "stalled" defined; a dispatched command holds no slot | CMP-3, GAP-07, CON-1 |
| 16 | 2.3 C-Q-5, 2.5 | resource sentences moved to 7.5 (requirements there) | OLD-10 |
| 17 | 2.4 C-MEM-5, C-MEM-6 | old-engine and old-controller remarks removed | OLD-3, OLD-4 |
| 18 | 2.6 C-FILL-1 | the buffer-1 offset applies to lines below 360 only; lines 360..1023 read buffer 0 | CMP-5, GAP-25 |
| 19 | 2.6 C-FILL-3 | becomes CHANGE: every fill request is served, in order (replaces the v0.1 allowance) | D-T24 item 5, OLD-5 |
| 20 | 2.6 C-FILL-4 | rewritten as behaviour (each toggle change acted on once); the synchroniser stays a review item (R9) | OLD-11 |
| 21 | 2.6 new C-FILL-6 | what a fill shows of commands not yet retired is FREE | GAP-26 |
| 22 | 3.0 C-OP-1 | wording: behaviour only | OLD-6, D-T23 Q3 |
| 23 | 3.0 new C-GEN-3 | legal domain of every frame-offset command: no row may cross word 2^19 | CMP-11, GAP-16, GAP-12 |
| 24 | 3.2 C-BAR-1 | models corrected to the clamp (plan); text unchanged otherwise | D-T23 Q6, CON-5 |
| 25 | 3.5, 3.6, 3.8 | COPY domain via C-GEN-3; C-BLIT-6 old-engine remark removed; new C-BLIT-7 FREE (a keyed word may be skipped or written back unchanged); new C-CBLIT-4 FREE (CLUT entry never written) | GAP-12, GAP-13, GAP-14, OLD-7, CMP-14 |
| 26 | 3.6, new 3.16 | wide rows (C-WIDE-1, -2) as OPT-IN behind `FEAT_WIDE`, capability bit 22 | D-T24 item 6, CMP 8.4 |
| 27 | 3.7 new C-SBLIT-5 | SBLIT read pattern free (burst), pixel-identical; cost ceiling and target in 7.1 | D-T24 item 4, CMP 8.4 |
| 28 | 3.7 C-SBLIT-1 | host scale to selector map stated (informative) | GAP-32 |
| 29 | 3.9 C-RRECT-1 | old-engine remark removed; out-of-domain stays FREE under C-GEN-2 | OLD-8, GAP-17 |
| 30 | 3.14 C-DBUF-1, -3 | per-row decision on the row's first word; C-DBUF-3 becomes FREE (Q7) | CMP-10, CMP-12, GAP-05, D-T25 (2) |
| 31 | 3.15 C-ORD-1 | extended to SBLIT and DSBLIT | CMP-9, GAP-15 |
| 32 | new 3.16, 3.17 | overlap-safe copy (C-OVL-1, -2) OPT-IN behind `FEAT_OVERLAP`, bit 23; reverse row order (C-REV-1, -2) | D-T24 items 3 and 6, D-T25 (4) |
| 33 | 4.1 C-IDLE-1 | "one cycle later" restated as program order (testable at transaction level); C-IDLE-2 clock phases stated | GAP-30, UNCHK-3 |
| 34 | 5 | the two resets named; new C-RST-4 (fill state kept) | CMP-4, GAP-08, GAP-09, D-T25 (2) |
| 35 | 6 | C-VIEW-2 addresses modulo 2^25, 11-bit word index (new C-VIEW-6); C-VIEW-4 old-engine remark removed; `view_en` source and `VIEW_CAPS[1:0]` left to the second-step contract | CMP-14, GAP-19, GAP-20, GAP-21, GAP-22, OLD-9 |
| 36 | 7 | performance restated: requirement ceilings on the realistic memory path (absolute numbers), stub figures as context, CPU-load sensitivity, SBLIT ceiling and burst target, word-count ceilings (7.3), who checks what (7.6) | CMP 6.2, D-T24 item 4, OLD-12, UNCHK-1..7 |
| 37 | 8, 9 | PINNED table and counts updated; Q1..Q7 closed; new owner-approval items O1..O6 | D-T23, D-T25 |

The resolution of every model-author item (32 gaps, 5 contradictions, 12 old-design passages, 7 uncheckable requirements) is listed in section 11.

### v0.1 (2026-11-26, B-1178)
First draft: 77 rules (38 PINNED, 22 MATCH, 12 FREE, 3 CHANGE, 1 PROPOSAL, 1 REQUIREMENT).

**How the rules are tagged.** Every rule has an identifier (C-...) and one tag:
* **PINNED [artefact]**: a public artefact or a shipped output depends on it; the new engine must reproduce it exactly. The artefact is named.
* **MATCH**: nothing public depends on it, but the shipped engine does it and the contract asks for the same result so that the classified differential stays in its IDENTICAL class. A different result needs an owner-approved class (`docs/project/DECISIONS.md`).
* **FREE**: free to differ. Tests check only the stated property (for example "retires, writes nothing outside the rectangle"), never a particular result.
* **CHANGE [class, decision]**: the new engine must differ from the shipped engine, by an approved decision; the differential classifies the difference.
* **OPT-IN [parameter, capability bit, decision]**: a behaviour that exists only when its build parameter is 1 (default 0); with the parameter 0 the PINNED/MATCH behaviour holds.
* **PROPOSAL**: written so that the author can see it, not yet approved by the owner (section 9).
* **REQUIREMENT**: a measurable non-functional requirement (latency, cost).

Units: a **word** is 16 bits, one RGB565 pixel. A **word address** is 25 bits (the 64 MiB SDRAM as 32 Mi words). Channel values: red `R = word[15:11]` (0..31), green `G = word[10:5]` (0..63), blue `B = word[4:0]` (0..31). `floor` is integer division rounding down; all arithmetic in this file is exact integer arithmetic unless a width is stated.

---

## 1. Scope, parameters, named sets, capability bits

### 1.1 Role
The engine takes drawing commands from the CPU through a queue, executes them one after another against the SDRAM framebuffer memory through one memory master port, serves the scan-out's line fills ahead of any drawing, and reports idle, fence, queue and error counters to the CPU. It holds the colour palette (CLUT), reads a glyph memory (font) and a 16-entry corner table, and follows the double-buffer selection.

### 1.2 In and out of scope
* **In:** the module that replaces `tau_talos` (same module name, selected at build time; the old file stays as the oracle until a Pocket run, D-T01), its port list (section 2.1), the meaning of every CPU register that reaches it (section 2.2; the registers themselves live in the SoC, which is rewritten separately under D-T20 item 3), the commands (section 3), status (section 4), reset (section 5), the engine half of the viewer (section 6), performance (section 7).
* **Out:** the scan-out (`tau_scanout`, its own contract `docs/specs/reference/TALOS_SCANOUT_CONTRACT.md`), the viewer scan-out and mode sequencer (second step, `TALOS_SCANOUT_VIEWER_CONTRACT.md`, to be written, imported by hash per D-T22), the SDRAM scheduler and PHY (`docs/specs/features/memory/SDRAM_CONTROLLER_CONTRACT.md`), the font RAM and font ROM modules (black boxes, `font_ram.v`, `font_rom.v`, port lists only), the Gray counter module `tau_cdc_gray_ctr` (reused as is).

### 1.3 Build parameters
All are elaboration-time constants. A feature that is off must leave no logic, no register and no memory behind (proved at map level, conformance plan section 6). Illegal combinations stop elaboration with an error.

| Parameter | Default | Meaning | Rule |
|---|---|---|---|
| `BLIT_BLEND_ENABLE` | 0 | the blend of BLIT (section 3.6) | name kept: `tau_gfx` passes it |
| `DBUF_ENABLE` | 0 | double buffering (section 3.14) | |
| `FONT_RAM_ENABLE` | 0 | glyphs from the CPU-written font RAM (Latin-1); 0 = the fixed font ROM (ASCII) | |
| `FILL_WORDS` | 400 | words per scan-out fill | 400 or 512 (512 only for an A/B build; not with VIEW, C-PAR-2) |
| `CBLIT_BURST` | 1 | **C-PAR-1 FREE [D-T23 Q5]:** accepted and has no behavioural effect (no output, cost or protocol property depends on it); exists so that `tau_gfx` elaborates unchanged | |
| `FEAT_CORNERS` | 0 | opcode 10 | |
| `FEAT_DSBLIT` | 0 | opcode 11 | |
| `FEAT_ESC` | 0 | opcode 15 with its sub-opcode field (section 3.13) | |
| `FEAT_WIDE` | 0 | wide rows for BLIT, COPY, CBLIT (section 3.16); **name proposed, owner approval O1** | OPT-IN, capability bit 22 |
| `FEAT_OVERLAP` | 0 | overlap-safe BLIT and COPY (section 3.16); **name proposed, owner approval O1** | OPT-IN, capability bit 23 |
| `VIEW_ENABLE` | 0 | viewer fill (section 6) | C-SOC-1 |
| `VIEW_DBL_EN` | 0 | pixel doubler line select (section 6.3) | requires `VIEW_ENABLE` |
| `VIEW_LINE_WORDS` | 1200 | words per viewer plane line | C-PAR-2; 1200 is Gallery's RGB888 plane |
| `TEXT_W_DARK` | the table of section 3.4 | 16 weights | C-PAR-3 |
| `TEXT_W_LIGHT` | the table of section 3.4 | 16 weights | C-PAR-3 |

* **C-PAR-2 MATCH (elaboration rule):** with `VIEW_ENABLE` = 1, `FILL_WORDS` must be 400 and `VIEW_LINE_WORDS` must be a multiple of `FILL_WORDS` and at most 2,048; anything else stops elaboration. With `VIEW_ENABLE` = 0, `VIEW_LINE_WORDS` is ignored (so `FILL_WORDS` = 512 elaborates without the viewer).
* **C-PAR-3 MATCH (elaboration rule):** every entry of `TEXT_W_DARK` and `TEXT_W_LIGHT` is in 0..16; a larger entry stops elaboration.
* **C-SOC-1 FREE (not an engine rule):** the viewer needs the SoC's 40 MHz video build; the engine cannot see that build, so the SoC (or the top level) stops elaboration when `VIEW_ENABLE` = 1 without it. The engine itself elaborates either way.
* The tests' own mutation hooks belong to the new engine (conformance plan section 5); nothing of the old engine's test hooks is part of this interface.

### 1.4 Named feature sets (only these are fitted and supported, D-T22)
| Set | BLIT_BLEND | DBUF | FONT_RAM | CORNERS | DSBLIT | ESC | WIDE | OVERLAP | VIEW | VIEW_DBL | Users |
|---|---|---|---|---|---|---|---|---|---|---|---|
| TAU | 1 | 1 | 1 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | Tau Alpha Player 2 |
| V | the importing project's values (Tau V today: 1, 1, 1) | | | 0 | 0 | 0 | 0 | 0 | 0 | 0 | Tau V (first import) |
| GALLERY | 1 | 1 | 1 | 1 | 1 | 0 | 0 | 0 | 1 | 1 | Tau Gallery 1.0 |
`FILL_WORDS` is 400 in every set. The other combinations elaborate (the simulation matrix, conformance plan section 6) but are not fitted. `FEAT_WIDE` and `FEAT_OVERLAP` enter a named set only by owner decision after their cost is measured (D-T24: "an item whose measured cost outweighs its value may be dropped").

### 1.5 Capability bits (`R_GFX_STATUS[24:17]`, read only, constants from the parameters)
| Bit | Meaning | Source |
|---|---|---|
| 17 | `FEAT_CORNERS` built | D-T23 |
| 18 | `FEAT_DSBLIT` built | D-T23 |
| 19 | `FEAT_ESC` built | D-T23 |
| 20 | `VIEW_ENABLE` built (the viewer register block of 2.2.3 exists) | D-T23 Q1 |
| 21 | `VIEW_DBL_EN` built | D-T23 |
| 22 | `FEAT_WIDE` built (C-WIDE-1 holds) | D-T23 Q4, D-T24 item 6 |
| 23 | `FEAT_OVERLAP` built (C-OVL-1 holds) | D-T23 Q4, D-T24 item 6 |
| 24 | the engine honours `cmd_rev` (C-REV-2); 1 in every v2 build | **PROPOSAL, owner approval O2** (D-T23 placed capability bits at `[21:17]` plus the two reserved bits) |
| 25..30 | read 0; not claimed | |
* **C-CAP-1 CHANGE [new, D-T22, D-T23 Q1/Q4]:** these bits, constant per build. The engine exposes them on the output `gfx_caps[7:0]` (bit 0 = status bit 17). In the TAU and V sets bits 17..23 are 0; with the bit-24 proposal approved, a v2 engine reads bit 24 = 1 and the old engine 0 (that is how firmware tells them apart). **Collision check:** the shipped SoC returns 0 in bits 30:17; the only readers of `R_GFX_STATUS` found (Tau Alpha `fw2/gfx/gfx.c`, Gallery `fw2/gfx/gfx.c` at `26d9b1c`) test bit 31 only (static search, 2026-11-26).

---

## 2. Interfaces

### 2.1 Module ports (the drop-in interface of `tau_talos`; names, widths and domains fixed by `tau_gfx`)
This table is interface, not structure: `tau_gfx` instantiates the engine by these names. How the engine is built inside is free.

| Port | Dir | Width | Domain | Meaning |
|---|---|---|---|---|
| `reset` | in | 1 | treated as synchronous in each domain | the engine reset, section 5 |
| `clk_sys` | in | 1 | CPU clock (66.667 MHz shipped) | queue write side, status outputs, CLUT and font write ports |
| `clk_sdram` | in | 1 | 100 MHz | everything that executes |
| `clk_vid` | in | 1 | video clock | may be unused inside the engine |
| `cmd_push` | in | 1 | clk_sys | one cycle: append the command on the `cmd_*` inputs |
| `cmd_op` | in | 4 | clk_sys | opcode |
| `cmd_addr` | in | 19 | clk_sys | destination word offset |
| `cmd_w`, `cmd_h` | in | 9, 9 | clk_sys | width, height |
| `cmd_fg`, `cmd_bg` | in | 16, 16 | clk_sys | colours, or source offset (blit class) |
| `cmd_glyph` | in | 7 | clk_sys | glyph code low bits / lit count low bits / radius |
| `cmd_sx`, `cmd_sy` | in | 2, 2 | clk_sys | scale or ratio selectors |
| `cmd_glyph_hi` | in | 2 | clk_sys | glyph code bit 7 (bit 0) / lit count bits 8:7 |
| `cmd_subop` (new, `FEAT_ESC`) | in | 6 | clk_sys | escape sub-opcode, ignored when `FEAT_ESC` = 0 |
| `cmd_rev` (new) | in | 1 | clk_sys | reverse row order (section 3.17) |
| `cmd_full` | out | 1 | clk_sys | the queue cannot accept a push (section 2.3) |
| `font_we`, `font_waddr[12:0]`, `font_wdata[31:0]` | in | | clk_sys | font RAM write port (ignored when `FONT_RAM_ENABLE` = 0) |
| `text_light` | in | 1 | **already in clk_sdram** | weight table select |
| `blt_src_base[24:0]`, `blt_src_stride[9:0]`, `blt_dst_base[24:0]`, `blt_dst_stride[9:0]` | in | | clk_sys level, quasi-static | sticky blit addressing (section 3.0) |
| `blt_key_en`, `blt_key[15:0]` | in | | quasi-static | colour key |
| `blt_blend_en`, `blt_blend_mode[2:0]`, `blt_blend_alpha[7:0]` | in | | quasi-static | blend |
| `blt_reindex[7:0]` | in | | quasi-static | CLUT index offset |
| `rc_cut_lut[79:0]` | in | | quasi-static | corner table, entry `i` = bits `[5i+4:5i]` |
| `clut_wr`, `clut_waddr[7:0]`, `clut_wdata[15:0]` | in | | clk_sys | CLUT write port |
| `dbuf_cpu_buf` | in | 1 | **already in clk_sdram** | CPU drawing buffer |
| `dbuf_flip_req_tgl` | in | 1 | clk_sys toggle | each change requests one flip |
| `dbuf_disp_buf`, `dbuf_flip_pending` | out | 1, 1 | clk_sdram level (read informally by the SoC) | displayed buffer, flip pending |
| `sdram_init_complete` | in | 1 | clk_sdram | the memory may be used |
| `p0_*`, `wsrc_addr`, `wsrc_q`, `p0_is_fill`, `p0_rd_len` | | | clk_sdram | memory master port, section 2.4 |
| `fill_req_tgl`, `fill_line_req[9:0]`, `vblank_tgl` | in | | clk_vid toggles, line stable while the toggle is seen | scan-out handshake, section 2.6 |
| `lb_we`, `lb_waddr[9:0]`, `lb_wdata[15:0]` | out | | clk_sdram | line-buffer write port |
| `fill_done_inc`, `fill_done_line[9:0]`, `fill_seen` | out | | clk_sdram | fill completion (scan-out contract section 2) |
| `gfx_idle`, `gfx_fence[31:0]`, `gfx_free[8:0]`, `gfx_ovf[15:0]` | out | | clk_sys | status, section 4 |
| `gfx_caps[7:0]` (new) | out | 8 | constant | section 1.5 |
| `view_en`, `view_base[24:0]`, `view_stride[15:0]`, `view_dbl`, `vlb_we`, `vlb_waddr[11:0]`, `vlb_wdata[15:0]`, `view_active` (only with `VIEW_ENABLE`) | | | section 6 | viewer fill |

### 2.2 CPU registers that reach the engine (byte offsets in the MMIO page at `0x8000_0000`)
The shipped SoC decodes **9 bits** of offset (`0x000..0x1FC`); an offset at `0x200` or above aliases onto `offset & 0x1FC` (confirmed against the SoC source; the sentence in `docs/specs/reference/MMIO_ALLOCATION.md` that says 8 bits is stale). Gallery's SoC decodes 10 bits (1 KiB page). Write fields not listed are ignored; registers marked W read 0.

**Two resets (C-RST-5, section 5):** the **engine reset** is the engine's `reset` port; in the shipped integration it is asserted only while the PLL is not locked (configuration time). The **CPU reset** resets the CPU and the SoC's command registers (`FB_ADDR`, `FB_SIZE`, `FB_COLOR`, `FB_STALL`) and never reaches the engine. The sticky registers of 2.2.2 are changed by neither.

#### 2.2.1 Command registers (SoC registers)
| Offset | Name | Access | Fields and effect | Reset |
|---|---|---|---|---|
| 0x048 | `FB_ADDR` | W | `[18:0]` destination word offset; held until rewritten | 0 at the CPU reset |
| 0x04C | `FB_SIZE` | W | `[8:0]` w, `[17:9]` h; held | 0 at the CPU reset |
| 0x050 | `FB_COLOR` | W | `[15:0]` fg, `[31:16]` bg; held | 0 at the CPU reset |
| 0x054 | `FB_GO` | W | **pushes one command** made of the three held registers and this write: `op = {[14], [2:0]}`, `glyph = [9:3]`, `sx = [11:10]`, `sy = [13:12]`, `glyph_hi = [16:15]`, `subop = [22:17]` (only with `FEAT_ESC`), `rev = [23]`; bits 31:24 ignored | |
| 0x054 | `FB_GO` | R | `[0]` queue full (`cmd_full`), `[1]` idle (`gfx_idle`), other bits 0 | |
| 0x058 | `FB_STALL` | R | `clk_sys` cycles during which the queue was full, 32 bits, wraps; a SoC counter | 0 at the CPU reset |
The held registers make a string of glyphs cost two writes per glyph (`FB_ADDR`, `FB_GO`).
* **C-IF-1 PINNED [`fw2/gfx/gfx.c`, Gallery `fw2/gfx/gfx.c`]:** this packing of bits 22:0; the opcode values `R_FB_GO = 0x4001` (FENCE), `0x4002` (CORNERS), `0x4003 | rx << 10 | ry << 12` (DSBLIT), `0x4007` (ESC).
* **C-IF-6 CHANGE [new, D-T24 item 3, D-T25 item 4]:** `FB_GO` bit 23 is carried to `cmd_rev` (section 3.17). Every shipped `FB_GO` value has bit 23 = 0 (all shipped command words are below `0x10000`), so shipped firmware is unaffected.

#### 2.2.2 Sticky state registers
| Offset | Name | Access | Fields | Power-up value |
|---|---|---|---|---|
| 0x0C0 | `BLT_IDX` | W | `[2:0]` field selector | 0 |
| 0x0C4 | `BLT_DATA` | W | writes the selected field, then the selector steps (after field 6 it returns to 0). Field 0 `SRC_BASE[24:0]`; 1 `SRC_STRIDE[9:0]`; 2 `DST_BASE[24:0]`; 3 `DST_STRIDE[9:0]`; 4 `KEY`: `[16]` enable, `[15:0]` colour; 5 `BLEND`: `[0]` enable, `[3:1]` mode, `[15:8]` alpha; 6 `REINDEX[7:0]` | bases 0, strides 512, key off and 0, blend off, mode 0, alpha 0, reindex 0 |
| 0x0C8 | `CLUT_IDX` | W | `[7:0]` next CLUT entry | |
| 0x0CC | `CLUT_DATA` | W | `[15:0]` written at the entry, then the entry steps (255 wraps to 0) | contents not initialised (C-CBLIT-4) |
| 0x0D4 | `RC_IDX` | W | `[3:0]` next corner-table entry | 0 |
| 0x0D8 | `RC_DATA` | W | `[4:0]` written at the entry, then the entry steps (15 wraps to 0) | all 16 entries 0 |
| 0x114 | `TEXT_MODE` | R/W | write `[0]` = 1 selects the light-text table; read `[31]` = 1 present, `[0]` value | 0 |
| 0x118 | `DBUF_CPU` | R/W | write `[0]` CPU drawing buffer; read `[31]` present (`DBUF_ENABLE`), `[0]` value; reads 0 without `DBUF_ENABLE` | 0 |
| 0x11C | `DBUF_DISP` | R/W | write `[0]` = 1 requests a flip at the next vertical blank; read `[31]` present, `[1]` flip pending, `[0]` displayed buffer | 0 |
| 0x1A0 | `FONT_CTRL` | R/W | read `[31]` present, `[27:16]` completed loads, `[15:0]` 6,112 (words); write `[0]` restarts the write index | |
| 0x1A4 | `FONT_IDX` | R/W | write index 0..6111 (larger goes to 0) | |
| 0x1A8 | `FONT_DATA` | W | 32-bit glyph word at the index, then the index steps; after word 6111 it returns to 0 and the load count steps | |
* **C-REG-1 MATCH:** a selector of 7 writes REINDEX, and the selector then returns to 0.
* **C-REG-2 MATCH:** the completed-load count of `FONT_CTRL[27:16]` wraps modulo 4,096.
* **C-REG-3 FREE:** in a build without `DBUF_ENABLE`, whether the SoC stores a `DBUF_CPU` write is not observable (the register reads 0 and the engine ignores the input).
* **C-RST-3 MATCH:** the sticky registers keep their value across both resets; the font, CLUT and corner-table memories are not cleared by any reset.
* **C-ORD-4 PINNED [`fw2/gfx/gfx.c`: fences before base, palette, blend-off and font changes]:** software fences (or waits for idle) before changing a sticky field, the CLUT, the corner table, the font, **`TEXT_MODE` (`text_light`) or `DBUF_CPU` (`dbuf_cpu_buf`)**; a value written while the engine is idle applies to every command pushed after the write.
* **C-ORD-5 FREE:** what a queued or running command does when one of those values changes before it retires, except as C-DBUF-4 states for the drawing buffer. **[v0.3]** When a sticky field, `TEXT_MODE` or `DBUF_CPU` changes while a command runs, the engine may use the old or the new value for any row that has not started. A conformance vector counts steps only in units it defines, and memory after a reset during a command is FREE (C-RST-2) in every vector set.
* **Firmware note (D-T25 item 3, not an engine rule):** shipped `fw2` changes `DBUF_CPU` in two places without a fence (`gfx_frame_begin`, `gfx_compose_begin`) and `TEXT_MODE` without a fence (`fw2/ui/theme.c`); C-ORD-4 makes the fence a software obligation. The engine is not required to make those sequences safe.

#### 2.2.3 Status registers and the viewer block
| Offset | Name | Access | Fields |
|---|---|---|---|
| 0x1B8 | `GFX_FENCE` | R | FENCE commands retired, 32 bits, wraps |
| 0x1BC | `GFX_STATUS` | R | `[31]` 1 (present), `[24:17]` capability bits (section 1.5), `[16]` idle, `[8:0]` free queue slots |
| 0x1C0 | `GFX_COUNTS` | R | `[31:16]` late scan-out lines (from the scan-out), `[15:0]` pushes dropped while full (saturating) |
| 0x1D4/0x1D8 | `SDA_SEL`/`SDA_VAL` | R/W | scheduler per-port counters (not the engine's; port 1 "bad requests" must stay 0, section 2.4) |
| **0x280** | `VID_MODE` (`VIEW_ENABLE`) | R/W | Gallery's `0x1EC` fields unchanged: write `[0]` requested mode; read `[31:16]` completed switches, `[2]` requested, `[1]` pending, `[0]` on the bus. **[v0.3]** `[1]` reads 1 from a write of `[0]` that differs from the latched mode until the vertical-blank edge that latches it; `view_en` follows `[0]` in engine-only benches. |
| **0x284** | `VIEW_BASE` | R/W | `[24:0]` word address of plane line 0 |
| **0x288** | `VIEW_STRIDE` | R/W | `[15:0]` words per plane line, reset 1,200 |
| **0x28C** | `VIEW_CAPS` | R | `[31]` present, `[3]` doubler, `[2]` pixel effects (0 unless the importing project builds them), `[1]` 800 x 720 viewer, `[0]` mode sequencer (bits 1 and 0 are defined by the second-step viewer contract) |
| **0x290** | `VIEW_CTRL` | R/W | `[0]` doubler (moved out of Gallery's `R_PIX_CTRL` bit 3) |
* **C-IF-5 CHANGE [new interface, D-T22, D-T23 Q1]:** the viewer block at `0x280..0x290`. All five read 0 and ignore writes when `VIEW_ENABLE` = 0. In a 9-bit-decode SoC the block aliases onto `0x080..0x090` (the `SDR_*` mailbox), so **a VIEW build needs the 10-bit decode** (part of the SoC rewrite), and **firmware tests capability bit 20 before touching the block**. Collision table:

| Range | Tau Alpha main (9-bit decode) | Gallery 1.0.0 (10-bit decode) | Tau Reader (draft) |
|---|---|---|---|
| Gallery's old `0x1EC..0x1F8` | taken: `SAVE_ST`, `SAVE_IDX`, `SAVE_DATA` at `0x1EC..0x1F4` (the collision that forces the move) | its viewer block today | its video MMIO test configuration at `0x1DC..0x1FF` |
| `0x280..0x290` | not decodable (aliases onto `0x080..0x090`) | free: Gallery uses `0x200..0x214`, `0x220..0x24C`, `0x250..0x254`, `0x260..0x278` | free |
`CORE_VERSION`: the engine needs nothing from it; firmware detects engine features by the capability bits. The per-project namespace (D-T22) is an SoC change, outside this contract.

### 2.3 The command queue
* **C-Q-1 MATCH:** commands execute in push order, one at a time; a command's effects are complete in memory before the next command's first memory write (section 4.3 states what software can observe).
* **C-Q-2 PINNED [`fw2/gfx/gfx.c` polls bit 0 before every push; T3 spec]:** a command is **held** from its push until its dispatch (the moment the engine starts it); a dispatched command holds no slot, even while it waits for memory. The queue holds at least **255** commands; `cmd_full` is 1 when 255 are held. Dispatch needs `p0_available` and `sdram_init_complete` (C-MEM-2), so when the memory is unavailable before the first push nothing is dispatched (the pinned case of C-Q-3); when one command was already dispatched and waits, 255 more are held. A depth above 255 is allowed but `gfx_free` then saturates at 255 and `cmd_full` must still rise before an entry can be lost.
* **C-Q-3 PINNED [T3 spec; `tb_tau_gfx_t3`: 300 pushes with the memory unavailable from before the first push: 255 kept, 45 counted]:** a push while `cmd_full` is 1 is dropped (not stored, not counted as accepted) and increments `gfx_ovf`, which saturates at 65,535.
* **C-Q-4 MATCH:** `gfx_free` = 255 minus the held count seen from `clk_sys` (0 when full), registered; it may under-report free space for a few clocks after a dispatch (the read side crosses domains), never over-report.
* **C-Q-5 FREE:** the stored entry width and layout (the resource requirement for the queue is in 7.5).
* Flow control for software: poll `FB_GO[0]` (or `GFX_STATUS[8:0]`) before a push; the driver never relies on the overflow count except as an alarm.

### 2.4 The memory master port (the `p0` protocol)
The port connects through `tau_sdram_a_gfx_if` to the scheduler (`SDRAM_CONTROLLER_CONTRACT.md` sections 4 and 6). All signals in `clk_sdram`.
* **C-MEM-1 PINNED [interface: `SDRAM_CONTROLLER_CONTRACT.md` section 4, `tau_sdram_a_gfx_if`] Request:** one cycle of `p0_rd_req` or `p0_wr_req` with `p0_addr[24:0]` and, for a read, `p0_rd_len[9:0]` and `p0_is_fill` valid in that cycle; for a write `p0_wr_len[10:0]`, `p0_wr_stream`, `p0_byte_en` (always `2'b11`: the engine writes whole words), and for a constant write `p0_data[15:0]` held unchanged until the write completes. **[v0.3]** A request covers consecutive word addresses only. A row that crosses word 2^19 (frame offset) or 2^25 (blit class) is split at the crossing, and the words after the split continue at the wrapped address. A BLIT row crossing 2^25 is in the legal domain.
* **C-MEM-2 PINNED [interface] One at a time:** a request is issued only while `p0_available` and `sdram_init_complete` are 1; after a request the engine issues nothing until the request has finished: a read when its last word has been taken, a write when `p0_ready` has pulsed. Then it waits for `p0_available` again.
* **C-MEM-3 PINNED [interface] Read:** words arrive in address order, one per cycle in which `p0_data_available` is 1 (gaps allowed); the engine takes exactly `p0_rd_len` words and raises `p0_end_burst_req` in the cycle it takes the last one.
* **C-MEM-4 PINNED [interface] Streamed write:** the memory side presents `wsrc_addr` (0, 1, 2, ... within the request) and expects the word for that index on `wsrc_q` **one cycle later** (a registered read).
* **C-MEM-5 PINNED [scheduler contract: `bad_req`] Lengths:** every read and write length is 1..512, for every input sequence (legal or not). A request of length 0 or above 512 is rejected by the scheduler and counted in its `bad_req` counter (`SDA` port 1).
* **C-MEM-6 FREE Pages:** the scheduler splits a request that crosses a 1,024-word page; the engine may issue page-crossing requests.
* **C-MEM-7 PINNED [interface] Fill marking:** a scan-out fill read has `p0_is_fill` = 1 (the scheduler's urgent port); no other request has it.
* **C-MEM-8 PINNED [interface; Chladni `mb_read` after `fence`] Ordering between ports:** the scheduler does not order the engine's port against the CPU's. A write is in memory when `p0_ready` has pulsed; a later CPU read returns the new data. Retirement (section 4.1) waits for this.

### 2.5 Memories the CPU writes
* **CLUT:** 256 entries of 16 bits, written from `clk_sys` (port of section 2.1), read by the engine.
* **Font RAM** (`FONT_RAM_ENABLE` = 1): the black-box `font_ram` (6,112 words of 32 bits, write in `clk_sys`, registered read in `clk_sdram`). **C-FONT-1 PINNED [`docs/specs/features/graphics/FONT_SPEC.md`, `fw2/gfx/font.c`, the font generator]:** glyph `g` (0..190) occupies words `32g .. 32g+31`; row `r` (0..15) of the glyph is words `32g + 2r` (pixels 0..7) and `32g + 2r + 1` (pixels 8..15); pixel `p` of a word is the 4-bit coverage in bits `[4p+3:4p]`.
* **Font ROM** (`FONT_RAM_ENABLE` = 0): the black-box `font_rom` (3,040 words, the same layout for glyphs 0..94).
* **Corner table:** 16 entries of 5 bits on `rc_cut_lut` (entry 0 is never used by a command).

### 2.6 Scan-out interplay (what the engine guarantees)
The scan-out (`TALOS_SCANOUT_CONTRACT.md`) requests line `n` (0..359 in UI mode) one scanline ahead by toggling `fill_req_tgl` with `fill_line_req` = `n`; it reads the line buffer half `n mod 2` while the engine fills the other half; it counts a line as late when the last finished fill is neither that line nor the next one.
* **C-FILL-1 PINNED [scan-out contract; every picture]:** on each request for line `n` (any value 0..1023 of the 10-bit field, in UI mode) the engine reads `FILL_WORDS` words starting at word `512n`, plus 1,048,576 **when the displayed buffer is 1 and `n` < 360** (lines 360..1023 always read buffer 0), and writes word `i` (0..`FILL_WORDS`-1) to the line buffer at address `{n[0], i[8:0]}` with `lb_we`. When the last word is written it sets `fill_done_line` = `n`, pulses `fill_done_inc` and sets `fill_seen` (sticky).
* **C-FILL-2 PINNED [B-904, B-929: `GFX SCAN LATE` 0 on a Pocket] REQUIREMENT:** a fill's read request is never delayed by more than **one** engine memory request already issued plus at most **256** `clk_sdram` cycles of engine work that does not use the memory port. On the functional stub with the mixed stream of the package (conformance plan 7.3; the shipped engine's worst there was 131 cycles over 478 fills), the worst wait from a request being seen to its read request is **at most 600 cycles**; on the realistic bench and on a Pocket: no late line.
* **C-FILL-3 CHANGE [IMP-FILL-NOLOSS, D-T24 item 5]:** every request is served, in order. A request seen while a fill is in progress, or while an earlier request waits, is kept (at least two outstanding requests); each served request reads its own line, writes its own line-buffer half and reports its own line. Two requests for the same line in a row may be served once and reported once. (The shipped engine can serve two requests that arrive less than about one fill time apart as one; the differential classifies the difference IMP-FILL-NOLOSS.) Open for the scan-out contract (O5): whether a request older than one scanline may be dropped and counted instead of served late. **[v0.3]** This includes a request pending at an engine reset (C-RST-1).
* **C-FILL-4 PINNED [scan-out contract]:** each change of `fill_req_tgl` starts exactly one request and each change of `vblank_tgl` is exactly one vertical-blank edge; `fill_line_req` is stable for the whole scanline and is the line of the request whose toggle change is seen. (The crossing from `clk_vid` must be metastability-safe: a review item, R9, plan gate 10.)
* **C-FILL-5 MATCH:** the displayed buffer used by a fill is the value at the moment the fill's read is issued; flips happen only at a vertical-blank edge (section 3.14), and no fill is requested between that edge and the end of vertical blanking, so a frame never mixes buffers.
* **C-FILL-6 FREE:** a fill shows every write of every command retired before the fill's read was issued; what it shows of a command not yet retired, or of commands still queued, is free (fills are asynchronous to commands; vectors that compare a fill's words wait for idle first).

### 2.7 Clock-domain crossings visible at the interface
Exactly these, no more (R9): the queue (`clk_sys` to `clk_sdram`, a proven asynchronous FIFO); the retirement count and the fence count (`tau_cdc_gray_ctr` into `clk_sys`); the flip request toggle (`clk_sys` to `clk_sdram`); the fill and vertical-blank toggles (`clk_vid` to `clk_sdram`); the CLUT and font RAMs (dual-clock memories); the quasi-static inputs (sticky fields, corner table, reindex, viewer base and stride: sampled without a synchroniser, safe because software fences before changing them, C-ORD-4); `dbuf_disp_buf` and `dbuf_flip_pending` read informally by the SoC (change at most once per frame). `text_light` and `dbuf_cpu_buf` arrive already synchronised.

---

## 3. Commands

### 3.0 Opcode map and common rules
| op | Command | Built | Rule |
|---|---|---|---|
| 0 | RUN | always | 3.1 |
| 1 | RECT | always | 3.1 |
| 2 | CHAR | always | 3.4 |
| 3 | COPY | always | 3.5 |
| 4 | BLIT | always | 3.6 |
| 5 | BAR | always | 3.2 |
| 6 | SBLIT | always | 3.7 |
| 7 | CBLIT | always | 3.8 |
| 8 | RRECT | always | 3.9 |
| 9 | FENCE | always | 3.10 |
| 10 | CORNERS | `FEAT_CORNERS` | 3.11; off: no-op |
| 11 | DSBLIT | `FEAT_DSBLIT` | 3.12; off: no-op |
| 12, 13, 14 | reserved | | no-op |
| 15 | ESC | `FEAT_ESC` | 3.13; off: no-op |
* **C-OP-1 CHANGE [IMP-RESERVED-NOOP; D-T19/D-T22 opcode map, D-T23 Q3]:** a reserved opcode, or a feature opcode whose feature is off, retires without any memory access and counts for idle like any command. (The shipped engines write memory for these opcodes; no shipped firmware sends them; the differential classifies the difference.)
* **C-GEN-1 MATCH:** a command whose drawn width or height is 0 makes no memory access and retires. For CHAR, `w` and `h` are ignored.
* **C-GEN-2 FREE (safety rule binding):** outside the legal domain stated per command, the result is not compared, but the engine must retire, must not hang, must not issue an illegal memory request (C-MEM-5) and must not write outside the destination rectangle of the command (for RRECT and CORNERS: outside the `w` x `h` rectangle at the address; with the row-crossing of C-GEN-3 the rectangle is taken modulo 2^19).
* **Address classes.** "Frame offset" commands (RUN, RECT, BAR, CHAR, COPY, RRECT, CORNERS) address with a 19-bit word offset: pixel `(x, y)` of a command at offset `A` is word `A + 512y + x` computed modulo 2^19, then the double-buffer rule (3.14) adds 1,048,576 or not, per row. "Blit-class" commands (BLIT, SBLIT, CBLIT, DSBLIT) address with the sticky 25-bit bases and 10-bit strides, modulo 2^25, and are not touched by the double-buffer rule. **C-MAP-1 PINNED [`sdk/docs/HOST_TABLE.md` (`mb_write`, `blit_abs`, `rect_stash`), `canvas.py` `PITCH 512, ROWS 1024`]:** pitch 512 words per row for frame-offset commands; visible frame rows 0..359, columns 0..399; the stash (rows 360..1023, and columns 400..511 of every row) is ordinary memory.
* **C-GEN-3 MATCH (legal domain of every frame-offset command):** no row may cross word 2^19: `(A mod 2^19) + 512 (rows - 1) + width - 1 < 2^19`, with rows and width the drawn extents (CHAR: 16/24/32/48 per axis; COPY: for source and destination). Beyond it the result is FREE (C-GEN-2).
* **Source offset of blit-class commands and COPY:** `S = {fg[2:0], bg[15:0]}` (19 bits). `fg[15:3]` is ignored.

### 3.1 RUN and RECT
* **C-RECT-1 PINNED [`canvas.py` rect/rect_stash, `tau_fb.js`, HOST_TABLE `rect`]:** RECT writes `fg` to every pixel `(x, y)`, `0 <= x < w`, `0 <= y < h`, at the address of 3.0. Legal domain: `w`, `h` 1..511 and C-GEN-3.
* **C-RUN-1 MATCH:** RUN is RECT with `h` replaced by 1 (`h` ignored).

### 3.2 BAR
* **C-BAR-1 PINNED [`canvas.py` bar, `tau_fb.js` bar, HOST_TABLE `bar`, packs Winamp Bars and Sound Map]:** `lit = min(L, h)` with the 9-bit count `L = {glyph_hi[1:0], glyph[6:0]}`. Rows `y < h - lit` get `bg`, rows `y >= h - lit` get `fg`, columns `0 <= x < w`; nothing is written outside the `w` x `h` rectangle. Legal domain: `w`, `h` 1..511 and C-GEN-3. The SDK model and the lab twin are corrected to the clamp together with the SBLIT row clamp (D-T23 Q6; the firmware wrapper clamps before the call, so no pack output differs).

### 3.3 (reserved number, not used)

### 3.4 CHAR (glyph)
* **Glyph index.** With the font RAM: code `c = {glyph_hi[0], glyph[6:0]}` (8 bits); index `g = c - 0x20` for `0x20 <= c <= 0x7E`, `g = c - 0xA0 + 95` for `c >= 0xA0`, otherwise `g = 0`. With the font ROM: `c = glyph[6:0]`, `g = c - 0x20` for `0x20 <= c <= 0x7E`, otherwise 0. **C-CHAR-1 PINNED [`docs/specs/reference/MMIO_ALLOCATION.md` OP_CHAR note, `FONT_SPEC.md`, `fw2/gfx/gfx.c` Latin-1 text]:** this mapping (an unmapped code draws glyph 0, whatever the CPU loaded there).
* **Cell size and scale.** Per axis a selector `s` (`sx` across, `sy` down) gives a ratio `(num, den)` and an extent: `s` = 0: (1, 1), 16; 1: (2, 3), 24; 2: (1, 2), 32; 3: (1, 3), 48. Output column `i` (0..extent-1) uses source column `floor(i * num / den)`; output row `j` uses source row `floor(j * num_y / den_y)`. **C-CHAR-2 PINNED [every UI screen, 4 packs]** for 1x (`sx = sy = 0`); **C-CHAR-6 MATCH** for the other scales (D-T18 keeps them). `w`, `h` ignored. Legal domain: C-GEN-3 with the cell extents.
* **C-CHAR-3 PINNED [all shipped screens, Gallery text, the screenshot gate R2] (pixel):** with coverage `c` (0..15) of the source pixel and weight `wt = T[c]` (`T = TEXT_W_LIGHT` when `text_light` = 1, else `TEXT_W_DARK`), each channel field is mixed on its own value: `out = floor((fg_ch * wt + bg_ch * (16 - wt)) / 16)` for R (5 bits), G (6 bits), B (5 bits) separately. Every pixel of the cell is written (the cell is opaque: `bg` where the coverage is 0).
* **C-CHAR-5 MATCH:** the cell's rows are written top to bottom at `A + 512j`, each row subject to the double-buffer rule.

**Weight tables (data).** Method (`tools/derive_text_weights.py`, MIT, new, D-T20; corrected in v0.2, D-T25 item 1): for each coverage `c` in 1..14, the integer `wt` in 0..16 that minimises the weighted sum, over the 36 weighted text-on-ground pairs of `themes/tau.json` and `themes/ocean.json` for the polarity, of the squared CIE L* difference between (a) the physically correct pixel (linear-light mix at `a = c/15` of the two colours, encoded to 8-bit sRGB and rounded) and (b) the engine's pixel by **C-CHAR-3 on the 5/6/5 fields** with that weight, shown as the panel shows it (each field expanded to 8 bits by bit replication); `T[0] = 0`, `T[15] = 16`; then made non-decreasing. **Error metric** (the comparison below): for each interior `c` (1..14) and pair, `e = |L*(engine pixel) - L*(ideal pixel)|`; mean = pair-weighted mean over all `(c, pair)`, every interior `c` counting equally; worst = the largest `e`.

| c | 0 | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 14 | 15 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| `TEXT_W_DARK` (light text on a dark ground; **v0.2 default**) | 0 | 4 | 6 | 7 | 8 | 9 | 10 | 11 | 12 | 13 | 13 | 14 | 15 | 15 | 16 | 16 |
| `TEXT_W_LIGHT` (dark text on a light ground; **v0.2 default**) | 0 | 0 | 1 | 2 | 2 | 3 | 4 | 4 | 5 | 6 | 7 | 8 | 9 | 11 | 13 | 16 |

Context (not handed to the author as a requirement): on the engine's arithmetic, mean / worst `|dL*|` dark: the v0.2 table 1.898 / 6.45 against 1.949 / 6.45 for the table the shipped engine uses; light: 2.182 / 6.35 against 2.958 / 10.45. The v0.1 rows were fitted to a different arithmetic and are withdrawn.
* **C-CHAR-4 CHANGE [IMP-TEXT-DARK, D-T21, D-T25 item 1]:** `TEXT_W_DARK` differs from the shipped engine's dark table at `c` = 5 only (one step lower). Applied to Tau Alpha and Gallery together in one release; Gallery's text goldens recaptured together.
* **C-CHAR-7 CHANGE [IMP-TEXT-LIGHT, D-T23 Q2, D-T25 item 1]:** `TEXT_W_LIGHT` differs from the shipped engine's light table at `c` = 1, 4, 7, 8, 9, 10, 11, 12, 13 (one step lower each). Taken in the same release as the dark table (Q2); the refit values are owner-approval item O3.

### 3.5 COPY
* **C-COPY-1 MATCH (no shipped Player 2 caller; Tau V and Tau Μ old-player firmware: 10 call sites):** copies `w` x `h` words from source offset `S + 512y + x` to destination offset `A + 512y + x`, both frame-offset addresses (both subject to the double-buffer rule), rows in the order of 3.15. No key, no blend. Legal domain: `w` 1..127 (1..511 with `FEAT_WIDE`, 3.16), `h` 1..511, C-GEN-3 for source and destination.

### 3.6 BLIT (with key and blend)
* **Addresses.** Source pixel `(x, y)` at `SRC_BASE + S + y * SRC_STRIDE + x`, destination at `DST_BASE + A + y * DST_STRIDE + x` (modulo 2^25). **C-BLIT-1 PINNED [`canvas.py` blit/blit_abs/scroll_*, `tau_fb.js`, HOST_TABLE; Gallery `tb_talos_tilecopy` for 25-bit bases and stride use]** for `w` 1..127, `h` 1..511, strides 0..1023 (stride 0 repeats one source row: the lab's `Fb.blend` uses it).
* **Plain:** destination word = source word.
* **Key** (`KEY` enable = 1): a source word equal to `KEY` (all 16 bits) leaves the destination word's value unchanged. **C-BLIT-2 MATCH** (no shipped caller).
* **C-BLIT-7 FREE:** whether a keyed destination word is skipped or written back with its own value (the memory result is the same; the word-count ceiling of 7.3 allows either; the write-rectangle monitor accepts either).
* **Blend** (`BLIT_BLEND_ENABLE` = 1 and `BLEND` enable = 1), destination channel `b`, source channel `f`, per channel (R, G, B with their own maxima `m` = 31, 63, 31):
  * mode 0: `floor((f * a + b * (256 - a)) / 256)` with `a` = alpha 0..255. **C-BLIT-3 PINNED [`canvas.py` blend_blit, `tau_fb.js` blendBlit, HOST_TABLE `blend_on` "a/256", Winamp Scope pack, crossfade].**
  * mode 1: `floor((b + f) / 2)`; mode 2: `min(m, b + f)`; mode 3: `b - f` if `f <= b`, else 0; mode 4 and modes 5..7: `min(m, b + floor(f / 4))`. **C-BLIT-4 MATCH [lab-only `tau_fb.js` `Fb.blend`].**
* **C-BLIT-5 MATCH:** key and blend together: a keyed word leaves the destination; the others are blended.
* With `BLIT_BLEND_ENABLE` = 0 the blend enable is ignored (plain copy).
* **C-BLIT-6 PINNED [HOST_TABLE `cblit w <= 127`; `fw2/gfx/gfx.c` splits at 127, 120, 112; `tau_fb.js` "rows of at most 127"]:** legal domain `w` 1..127 for BLIT and CBLIT with `FEAT_WIDE` = 0. Wider is out of domain (C-GEN-2). With `FEAT_WIDE` = 1: section 3.16.

### 3.7 SBLIT (nearest-neighbour scale up)
* Selector per axis (`sx`, `sy`): 0 = 1x, 1 = 1.5x, 2 = 2x, 3 = 3x, ratios `(num, den)` = (1,1), (2,3), (1,2), (1,3). Output extent per axis `E = min(127, floor(s * den / num))` for source extent `s`. Output pixel `(i, j)` = source pixel `(floor(i * num / den), floor(j * num_y / den_y))` at the blit-class source address; destination as BLIT. Zero output: no access.
* **C-SBLIT-1 PINNED [`canvas.py` sblit `min(127, w*sc)` and `i // sc`, `tau_fb.js`, Chladni pack]:** the 1x/2x/3x map and the 127-column clamp. Informative: the host scale `sc` = 1, 2, 3 maps to the selector 0, 2, 3 (`fw2/gfx/gfx.c` `gfx_sblit`); selector 1 has no host call.
* **C-SBLIT-2 PINNED [shipped hardware, D-T21]:** the output height is also clamped to 127. `canvas.py` (`oh = h * sc`) and `tau_fb.js` are corrected to this (D-T21, D-T23 Q6).
* **C-SBLIT-3 MATCH:** selector 1 (1.5x): extent `floor(3s/2)`, column `floor(2i/3)`.
* **C-SBLIT-4 MATCH:** no key, no blend (the sticky key and blend do not apply).
* **C-SBLIT-5 FREE [IMP-SBLIT-BURST, D-T24 item 4]:** how SBLIT reads its source (one word per request, per source row, or per span) is not contractual; the output is C-SBLIT-1..4 exactly (no pixel class: speed only). Cost ceiling and target: 7.1. **[v0.3]** The read pattern is free only within one output row: C-ORD-1 (all source words of the row before the first destination write of the row) still holds. The same applies to C-DSB-3.
* Legal domain: source extents 1..511, the output inside the destination's memory without wrapping 2^25.

### 3.8 CBLIT (palette)
* Output pixel = `CLUT[(src_word[7:0] + REINDEX) mod 256]`; `src_word[15:8]` ignored; addresses as BLIT. No key, no blend. **C-CBLIT-1 PINNED [`canvas.py` cblit, `tau_fb.js`, HOST_TABLE `w <= 127`, Waterfall pack]** for `REINDEX` = 0; **C-CBLIT-2 MATCH** for the offset (wraps modulo 256). Legal domain `w` 1..127 (C-BLIT-6; 1..511 with `FEAT_WIDE`).
* **C-CBLIT-3 MATCH:** the engine does not clip to the visible frame (the models clip; legal pack use stays inside the meter box).
* **C-CBLIT-4 FREE:** the output of a lookup through a CLUT entry never written since configuration (vectors load all 256 entries).

### 3.9 RRECT (rounded rectangle)
* Radius `r = min(glyph[6:0], 15)` (the 7-bit field clamped, not its low 4 bits). First the whole `w` x `h` rectangle in `fg` (as RECT). Then, for each corner row `k = 0 .. r-1` with cut `c = TABLE[r - k]` greater than 0, the words `[0, c)` and `[w - c, w)` of rows `k` and `h - 1 - k` of the rectangle are written in `bg`. `r = 0`: the fill only. **C-RRECT-1 MATCH** (no shipped Player 2 caller; old-player firmware of Tau V/Tau Μ: 7 call sites). Legal domain: `r <= h`, every used cut `<= w`, C-GEN-3. Out of domain: FREE with C-GEN-2 (in particular nothing may be written outside the `w` x `h` rectangle).
* **C-RRECT-2 FREE:** the order in which corner words are written. **[v0.3]** This frees the order of corner words only, not the buffer choice: for RRECT and CORNERS a row is every word the command writes in that row (fill and corner words together); the CPU buffer is taken once for that row, before its first write, and every word of the row uses it (C-DBUF-4).

### 3.10 FENCE
* **C-FENCE-1 PINNED [`fw2/gfx/gfx.c` hardware fence, HOST_TABLE `fence`, T3 spec, `tb_tau_gfx_t3`]:** draws nothing; retires only after every earlier command has retired (section 4.1); its retirement increments the fence count by exactly 1; no other command changes it.

### 3.11 CORNERS (opcode 10, `FEAT_CORNERS`)
* The corner part of RRECT alone, in `bg`, with the same radius rule and table; no fill; the words inside the corners are not touched. `w = 0`, `h = 0` or `r = 0`: nothing written. Double-buffer rule as a frame-offset command. **C-CORN-1 PINNED [Gallery 1.0.0 thumbnails; Gallery `sim/tb_mp3_fb.v` CORNERS cases]:** r = 2 with `TABLE[2] = 1`, `TABLE[1] = 0` on a 10 x 6 rectangle writes exactly words 0 and 9 of rows 0 and 5; r = 3 with `TABLE[3] = 3, TABLE[2] = 1, TABLE[1] = 0` on 20 x 9 writes `[0,3)`, `[17,20)` of rows 0 and 8 and `[0,1)`, `[19,20)` of rows 1 and 7; a command queued after CORNERS executes after all its writes. The radius field is clamped to 15 as in RRECT.

### 3.12 DSBLIT (opcode 11, `FEAT_DSBLIT`)
* Ratio selector per axis (`sx`, `sy`): 0 = 3:4, 1 = 2:3, 2 = 1:2, 3 = 1:3 (output : source), `(num, den)` = (3,4), (2,3), (1,2), (1,3). Output extent `E = min(127, floor(s * num / den))` per axis. Output pixel `(i, j)` uses `X = floor(i * den / num)`, `Y = floor(j * den_y / num_y)` and the four source words at `(X, Y)`, `(X+1, Y)`, `(X, Y+1)`, `(X+1, Y+1)` (source address as BLIT: the row below is `+ SRC_STRIDE`); per channel `out = floor((p0 + p1 + p2 + p3 + 2) / 4)`. Destination as BLIT. Zero output: no access.
* **C-DSB-1 PINNED [Gallery 1.0.0 grid sizes; Gallery `tb_mp3_fb.v` seven cases]:** the extents, the position map, the four taps and the rounding.
* **C-DSB-2 MATCH:** the sticky key and blend do not apply.
* The taps never leave the source rectangle for these ratios (output extents are floors). **C-DSB-3 FREE:** the read pattern.

### 3.13 ESC (opcode 15, `FEAT_ESC`)
* The 6-bit sub-opcode selects the command; the other fields are its operands with their usual positions. Sub-opcode 0 = NOP. **No other sub-opcode is defined**: every sub-opcode retires as a no-op and counts for idle. A future sub-opcode is added to this contract with its own parameter, capability bit and vectors (the parked in-queue setting writes of D-T24 item 7 would be one). **C-ESC-1 CHANGE [new, D-T22].** With `FEAT_ESC` = 0, `cmd_subop` is ignored and opcode 15 is a no-op (C-OP-1).

### 3.14 Double buffering (`DBUF_ENABLE`)
* **C-DBUF-1 PINNED [`fw2/gfx/gfx.c` frame begin/end, compose, crossfade; `tb_helios_dbuf`]:** for frame-offset commands (RUN, RECT, BAR, CHAR, COPY source and destination, RRECT, CORNERS) the decision is made **per row, on the address of the row's first word**: when that 19-bit address is below 184,320 (row < 360) and the CPU buffer is 1, the whole row is written (and, for COPY, read) at that address plus 1,048,576, at consecutive addresses (a row that starts below 184,320 moves whole, even if it runs past it). Blit-class commands are never changed (their bases select the buffer).
* **C-DBUF-2 PINNED [`fw2/gfx/gfx.c` waits for flip pending to clear]:** a change of `dbuf_flip_req_tgl` sets "flip pending"; at the next vertical-blank edge with a flip pending the displayed buffer inverts and pending clears; several requests before one edge give one flip. The fill (C-FILL-1) reads the displayed buffer.
* **C-DBUF-3 FREE [D-T23 Q7, D-T25 item 2]:** the displayed buffer and flip pending may keep their value across the engine reset or clear to 0 (no firmware depends on it: the engine reset happens only at configuration, and boot assumes buffer 0).
* **C-DBUF-4 PINNED [shipped behaviour that `fw2/gfx/gfx.c` must respect, D-T25 item 3]:** the CPU buffer (`dbuf_cpu_buf`) is taken **once per row**, when the row starts; a row is never split between the buffers. A change while a command runs or while commands are queued therefore redirects the rows that start after it. Software that wants every queued row in one buffer fences before changing `DBUF_CPU` (C-ORD-4). Which rows a racing change catches is timing (FREE, C-ORD-5); that a row is whole is not. **[v0.3]** For RRECT and CORNERS the row includes its corner words (see C-RRECT-2); a racing change must never split such a row.
* With `DBUF_ENABLE` = 0 the CPU buffer and flip inputs are ignored, the displayed buffer stays 0 and `DBUF_*` read 0.

### 3.15 Row order and overlap (default behaviour)
* **C-ORD-1 PINNED [`fw2/gfx/scroll.c` one-pass scroll, `tb_tau_gfx_move` cases A and C]:** for BLIT, COPY, CBLIT, SBLIT and DSBLIT (and the destination pre-read of a keyed or blended BLIT), every source word an output row needs is read before any destination word of that row is written; rows are processed top to bottom (unless `cmd_rev` = 1, 3.17); row `y` reads memory as left by rows `0..y-1`.
* **C-ORD-2 MATCH:** the consequence for a downward overlapping copy in one command (destination below the source, overlapping): not a memmove. With `FEAT_OVERLAP` = 1 see C-OVL-1.

### 3.16 Wide rows and overlap-safe copy (OPT-IN, D-T24 item 6)
* **C-WIDE-1 OPT-IN [`FEAT_WIDE`, capability bit 22, D-T24 item 6]:** with `FEAT_WIDE` = 1, BLIT, COPY and CBLIT accept `w` 1..511 with the result of C-BLIT-1/-2/-3/-4/-5, C-COPY-1 and C-CBLIT-1/-2 for every column, and C-ORD-1 holds for the whole row (every source word of the row is read before any destination word of the row is written). SBLIT and DSBLIT keep the 127 clamp (C-SBLIT-2). With `FEAT_WIDE` = 0, `w` above 127 is out of domain (C-BLIT-6).
* **C-WIDE-2 PINNED [C-MEM-5]:** no request of length 0 or above 512 in either setting, for every width 0..511.
* **C-OVL-1 OPT-IN [`FEAT_OVERLAP`, capability bit 23, D-T24 item 6]:** with `FEAT_OVERLAP` = 1, a BLIT or COPY gives the **snapshot result**: every destination word is computed from the source words and (for key and blend) destination words as they were in memory before the command's first write, whatever the overlap. Domain of the guarantee: COPY always (both pitches are 512); BLIT when `SRC_STRIDE` = `DST_STRIDE` >= `w`. Outside that domain the result is FREE (C-GEN-2). CBLIT, SBLIT and DSBLIT are unchanged. The implementation is free (processing rows bottom-up when the destination lies after the source is one way).
* **C-OVL-2 MATCH:** with `FEAT_OVERLAP` = 1 every case that is not overlapping, and every overlap whose result C-ORD-1 already makes a snapshot result (left, right, up), is unchanged from `FEAT_OVERLAP` = 0. **[v0.3]** *Overlapping* means that some source word of the command is also a destination word of the same command. A command whose destination rows overlap each other (`DST_STRIDE` < w) is outside the C-OVL-1 domain; with `FEAT_OVERLAP` = 1 its result equals that with `FEAT_OVERLAP` = 0 when its source does not overlap its destination.

### 3.17 Reverse row order (D-T24 item 3, built in every v2 engine, not used by firmware)
* **C-REV-1 PINNED [every shipped command word has bit 23 = 0]:** with `cmd_rev` = 0 every command behaves as this contract states without section 3.17.
* **C-REV-2 CHANGE [new, D-T24 item 3, D-T25 item 4]:** with `cmd_rev` = 1, BLIT, COPY and CBLIT process their rows from `h - 1` down to 0; each row's addresses and words are those of the same row with `cmd_rev` = 0 (the order changes, the address map does not); C-ORD-1 holds per row. Every other opcode ignores `cmd_rev`. Consequence: a downward-overlapping COPY or BLIT with equal strides gives the snapshot result. Firmware does not set the bit until the owner wires it (D-T12(c): the vertical fullscreen Waterfall, about 450 k cycles a tick, is the known candidate). Cost: zero memory traffic (same reads and writes as `cmd_rev` = 0), within R4 and R8.

---

## 4. Fence, status, idle, retirement

### 4.1 Retirement and idle
* **C-RET-1 PINNED [T3 spec; `fw2` wd recovery waits for idle]:** each accepted push retires exactly once, in push order, including no-ops and FENCE. A command retires when all its memory writes have completed (C-MEM-8).
* **C-IDLE-1 PINNED [T3 spec, `tb_tau_gfx_t3`]:** `gfx_idle` = (accepted pushes == retired commands), counted modulo 2^16 at least. Every register read that follows an accepted `FB_GO` write in program order sees idle = 0 until that command has retired (the push takes effect on the clock after the write, and the next CPU read is at least one `clk_sys` cycle later).
* **C-IDLE-2 REQUIREMENT (latency):** an idle engine shows a pushed FENCE in `gfx_fence` within **12** `clk_sys` cycles and shows idle again after a 1 x 1 RECT within **20** `clk_sys` cycles, on the functional stub of the package with `clk_sdram` = 100 MHz and `clk_sys` = 66.667 MHz, both starting low at time 0 (first rising edges at 5 ns and 7.5 ns). (Shipped: 6 and 10.)
* `R_FB_GO[1]` and `R_GFX_STATUS[16]` are the same signal.

### 4.2 Counters
`gfx_fence` (32 bits, wraps), `gfx_ovf` (16 bits, saturates), `gfx_free` (0..255), the late-line count (scan-out). The engine reset sets the first two to 0 and free to 255.

### 4.3 What software may rely on (the ordering guarantees)
1. After `gfx_fence` reaches the count of FENCE pushes issued, every command pushed before that FENCE has retired and its writes are readable by the CPU (Chladni's `mb_read` after `fence`).
2. After idle reads 1, every accepted push has retired.
3. A sticky field, CLUT entry, corner-table entry, font word, `TEXT_MODE` or `DBUF_CPU` written while idle reads 1 (or after the fence count has caught up) applies to all later pushes.
4. Commands never overtake each other; a command's writes never land after a later FENCE retires.
5. A row of a frame-offset command is never split between the two buffers (C-DBUF-4).

---

## 5. Reset and error behaviour
* **C-RST-5 MATCH (which reset is which):** the engine `reset` port is the engine reset (configuration time in the shipped integration); the CPU reset does not reach the engine (2.2). Nothing in this section applies to the CPU reset.
* **C-RST-1 MATCH:** the engine reset empties the queue (pending commands are discarded and never retire), abandons the command in progress, clears the push, retire, fence and overflow counts, sets free to 255, and the engine resumes accepting pushes when `reset` falls. A memory request in flight is dropped by the scheduler at its own reset (no `done`). **[v0.3]** The engine reset does not discard fill requests: a request seen before or during the reset and not yet served is served, and reported (C-FILL-3), once memory is available after `reset` falls. (The shipped RTL clears `fill_pending` at reset; the replacement differs here by decision D-T27.)
* **C-RST-2 FREE:** what part of an abandoned command reached memory.
* **C-RST-3 MATCH:** see 2.2.2.
* **C-RST-4 MATCH:** `fill_seen` and `fill_done_line` are not changed by the engine reset (the scan-out's late-line check keeps working across it). The displayed buffer and flip pending: C-DBUF-3 (FREE).
* **Errors:** the engine has no error register. The only error signals are the overflow count (C-Q-3), the scheduler's `bad_req` per port (must stay 0, C-MEM-5) and the late-line count. No input sequence may hang the engine (C-GEN-2, R10).

---

## 6. The engine half of the viewer (`VIEW_ENABLE`, `VIEW_DBL_EN`); second step per D-T22
**Belongs here:** what the engine fetches and writes. **Belongs to the viewer scan-out contract (second step):** the 800 x 720 timing at 40 MHz, the mode sequencer and what drives `view_en`, the 1,666 x 400 UI timing at 40 MHz, how the scan-out repeats pixels for the doubler, the `VID_MODE` handshake and `VIEW_CAPS[1:0]`, the scaler slot word, `video.json`. To the engine `view_en`, `view_base`, `view_stride` and `view_dbl` are inputs.

### 6.1 Latching
* **C-VIEW-1 PINNED [Gallery 1.0.0 viewer frames; Gallery `tb_tau_gfx_view`]:** at each vertical-blank edge seen by the engine it takes `view_en`, `view_base`, `view_stride` and `view_dbl` as the frame's mode, base, stride and doubler; they never change within a frame. `view_active` shows the latched mode. The engine reset clears the latched mode to 0 (UI).

### 6.2 The viewer fill
* **C-VIEW-2 PINNED [same]:** with the latched mode 1, a fill request for screen line `n` (0..719) reads `VIEW_LINE_WORDS` words from `view_base + p * view_stride` where `p = n` (or `floor(n/2)` with the doubler, 6.3), as `VIEW_LINE_WORDS / FILL_WORDS` consecutive requests of `FILL_WORDS` words at consecutive addresses, and writes word `i` to the viewer line buffer at `{n[0], i}` with `vlb_we`; after the last word it reports `n` as the finished line (C-FILL-1 outputs). The UI line buffer is not written in viewer mode.
* **C-VIEW-6 MATCH:** viewer addresses are modulo 2^25; the word index `i` is 11 bits (0..2,047), which is why `VIEW_LINE_WORDS` is at most 2,048 (C-PAR-2).
* **C-VIEW-3 MATCH:** no queued command runs between the chunks of one viewer line; queued commands run in the time left (each chunk boundary is a point where a waiting fill wins; C-FILL-2 applies per chunk).
* **C-VIEW-4 FREE:** the latency from a line request to its first read, provided the line deadline holds (a viewer line is 900 clocks at 40 MHz, 2,250 `clk_sdram` cycles; the ported Gallery frame bench of 576,000 pixels with no late line is the acceptance).
* **C-VIEW-5 FREE:** a mode change while a fill is in flight may glitch that one line.

### 6.3 Doubler (`VIEW_DBL_EN`)
* **C-DBL-1 PINNED [Gallery 2x and 4x zoom; `tb_tau_gfx_view` DBL=1]:** with the latched doubler bit, the plane line for screen line `n` is `floor(n/2)`; the line-buffer half is still `n[0]`. Fetching only the words a doubled line uses, or once per two lines, is allowed only if the frame pixels stay identical.

---

## 7. Performance requirements
"No regressions, improvements welcome" (owner); D-T21 approved R1 to R10. **Requirement** rows are ceilings the new engine must meet; **context** rows are measurements that explain them and are not gates by themselves. All cycle figures are `clk_sdram` cycles (100 MHz) from dispatch to retirement unless stated.

### 7.1 Per command (R4): ceilings on the realistic memory path
**Bench:** the realistic path (`tau_gfx` with the scan-out filling every line, the `sched_a` scheduler, the PHY and the chip model), the engine idle before each push, no CPU traffic, nine repeats per class at different addresses and phases; dispatch and retirement taken from the engine's port protocol (conformance plan 7.2). **Requirement:** per class, p50 and p95 not above the ceiling (the shipped engine's figure + 5 %); no class above +10 % at any percentile; `bad_req` 0; no late line.

| Command | shipped p50 | shipped p95 | **ceiling p50** | **ceiling p95** |
|---|---|---|---|---|
| RECT 1 x 1 | 15 | 25 | 15 | 26 |
| RECT 16 x 16 | 480 | 893 | 504 | 937 |
| RECT 127 x 16 | 2,697 | 2,757 | 2,831 | 2,894 |
| RECT 400 x 1 | 414 | 414 | 434 | 434 |
| RECT 511 x 1 | 525 | 535 | 551 | 561 |
| RECT 400 x 360 | 168,466 | 168,891 | 176,889 | 177,335 |
| RUN 100 | 114 | 114 | 119 | 119 |
| CHAR 1x / 1.5x / 2x / 3x | 1,056 / 2,166 / 3,653 / 8,618 | 1,069 / 2,176 / 3,662 / 8,635 | 1,108 / 2,274 / 3,835 / 9,048 | 1,122 / 2,284 / 3,845 / 9,066 |
| BAR 8 x 100 | 2,138 | 2,559 | 2,244 | 2,686 |
| COPY 127 x 16 | 4,993 | 5,444 | 5,242 | 5,716 |
| BLIT 127 x 16 plain | 4,998 | 5,417 | 5,247 | 5,687 |
| BLIT 127 x 16 blend / key | 7,730 / 7,706 | 7,807 / 7,738 | 8,116 / 8,091 | 8,197 / 8,124 |
| BLIT 16 x 16 | 968 | 1,404 | 1,016 | 1,474 |
| SBLIT 40 x 40 1x / 2x / 3x | 26,180 / 102,887 / 230,935 | 26,451 / 103,281 / 231,310 | 27,489 / 108,031 / 242,481 | 27,773 / 108,445 / 242,875 |
| CBLIT 127 x 16 | 5,019 | 5,442 | 5,269 | 5,714 |
| RRECT 100 x 50 r 8 | 7,204 | 7,215 | 7,564 | 7,575 |
| FENCE (idle) | 1 | 1 | 7.4 | |
* **SBLIT, the burst improvement (C-SBLIT-5, D-T24 item 4).** Context: the shipped SBLIT costs **16.1 cycles per output pixel** at every scale on this path (BLIT 2.46). Requirement: at most **16.9** cycles per output pixel (baseline + 5 %, the ceilings above). **Target (owner-approval item O4, not a requirement until approved):** at most **4.0** cycles per output pixel for the 40 x 40 source at 2x and 3x (an output row then costs about what a BLIT row costs plus the source-row read); if the measured gain does not justify the added memory and logic, the owner may drop the item (D-T24).
* **Context: CPU load.** With the CPU hammering the SDRAM (a mailbox access every 0..24 `clk_sys` cycles) the shipped p50 figures move by at most about 1 % for RECT, CHAR, COPY, BLIT, CBLIT and RRECT, by +11 % for SBLIT (2x 114,549, 3x 257,019) and by +24 % for BAR 8 x 100 (2,658). Requirement under load: the new engine within +5 % of the shipped engine measured on the **same** loaded run (the unloaded ceilings above do not apply to a loaded run).
* **Context: the functional stub** (reads one word a cycle after the request, constant writes in one cycle, streamed writes one word a cycle) is a functional bench, **not a cost model** for constant writes (RECT 400 x 360: 1,801 stub cycles against 168,466 realistic). Shipped stub figures, for comparing two engines on the stub only: FENCE 1; RECT 1 x 1 to 511 x 1 6, 16 x 16 and 127 x 16 81, 400 x 360 1,801; RUN 100 6; CHAR 928 / 1,968 / 3,392 / 7,392; BAR 8 x 100 501; BLIT 127 x 16 4,225 (blend 6,353, key 6,337), 16 x 16 673; COPY and CBLIT 127 x 16 4,225; SBLIT 40 x 40 11,401 / 45,201 / 101,401; RRECT 100 x 50 r 8 443; Gallery's engine: DSBLIT 96 x 12 at 2:3 by 3:4 14,446, 120 x 120 at 1:2 90,301, CORNERS 100 x 50 r 8 193.
* **Context: a mixed stream** (`sim/sdram_sched_a/run_gfx.sh 150`, 150 random commands with CPU traffic, B-1178): 591,783 cycles to idle, 13 fences, 0 late lines, 0 overflow. The new engine's figure on the legal-domain variant of the stream (shipped text tables built in for the comparison) is within +5 %.
* DSBLIT and CORNERS (GALLERY set): ceilings are the Gallery engine's realistic figures + 5 %, to be measured on the oracle side before the hand-off (conformance plan 7.2); until then the stub figures above are the only reference.

### 7.2 Per meter tick on a Pocket (R4)
Requirement (hardware gate): CPU cycles and fence cycles per tick no worse than +5 % (moving averages; within noise is a pass) against:

| Meter (window / fullscreen) | cycles per tick | in fences | source |
|---|---|---|---|
| Winamp Bars | 16.3 k / 17.0 k | 0 | B-900 (DEV 196) |
| Winamp Scope | 9.4 k / 8.1 k | 0.9 k / 0.3 k | B-900 |
| Chladni | 234 k / 251 k | 90 k / 127 k | B-900 |
| Layered Wave | 29.8 k / 87.6 k (worst tick 5.25 M, firmware-bound) | 0 | B-900, B-904 |
| Master VU | 12.4 k / 16.3 k | 0 | B-900 |
| Waterfall horizontal | 89.9 k / 226.8 k (225 k on DEV 198) | 69.3 k / 203.0 k | B-902, B-904 |
| Waterfall vertical | 125.1 k / 450.4 k (443 k on DEV 198) | 68.8 k / 282.0 k | B-902, B-904 |
| Sound Map | 177 k (fullscreen) | 0 | B-900 |
Context: an estimate from the lab twin's call logs costed with the realistic per-row figures puts every meter's engine work at or below about 0.6 M `clk_sdram` cycles per tick (of about 2.6 M available at 38 ticks a second); where the CPU waits (Chladni, Waterfall) the estimate agrees with the fence times above within a factor of 1.2 to 1.8. A new engine within the 7.1 ceilings therefore cannot move a row of this table by more than +5 %. Command issue is at most 9 % of any tick and the queue never filled (B-896).

### 7.3 Scan-out and memory traffic (R6, R7)
Requirements: `GFX SCAN LATE` 0 and `GFX Q OVF` 0 over the Pocket checks and a blit storm; C-FILL-2; no request longer than 512 words; `bad_req` of the engine port 0. **Word-count ceilings per command** (sum of request lengths on the port, counted by the protocol monitor; `E` = drawn pixels):

| Command | words read at most | words written at most |
|---|---|---|
| RUN, RECT, BAR, CHAR | 0 | `E` |
| RRECT | 0 | `w*h` + 4 x (sum of the used cuts) |
| CORNERS | 0 | 4 x (sum of the used cuts) |
| COPY, BLIT plain, CBLIT | `w*h` | `w*h` |
| BLIT with key or blend | 2 `w*h` (source and destination pre-read) | `w*h` |
| SBLIT | output pixels (a burst reads fewer) | output pixels |
| DSBLIT | 4 x output pixels | output pixels |
| fill | `FILL_WORDS` (UI) or `VIEW_LINE_WORDS` (viewer) | 0 |
| FENCE, no-ops | 0 | 0 |

### 7.4 Fence latency
C-IDLE-2. A fence adds no work of its own beyond waiting for retirement: FENCE on an idle engine retires within **4** `clk_sdram` cycles of dispatch (shipped: 1).

### 7.5 Fit, timing and resources (R8)
Requirements: two seeds, all corners positive; worst setup not below **+0.655 ns** at 100 MHz and hold not below **+0.078 ns** (fast 0C), no engine-internal path below the current overall worst (today the SDRAM read capture); ALM not above the replaced code +5 %, M10K and DSP not above it; LAB use not above today's; every memory inferred as a RAM block or MLAB (no register-file fallback, map-report check); the command queue in at most 3 M10K blocks in every named set; the CLUT in one M10K. Map-level context (B-1177, `quartus_map` only, top = the engine):

| Configuration | ALMs (est.) | ALUTs | registers | block bits | DSP |
|---|---|---|---|---|---|
| Tau Alpha engine as shipped (TAU set) | 1,489 | 2,120 | 1,219 | 221,696 | 6 |
| Gallery engine, GALLERY set | 1,902 | 2,732 | 1,433 | 221,696 | 11 |
| per feature: CORNERS / DSBLIT / viewer fill / doubler | +142 / +130 / +136 / +9 | +136 / +234 / +187 / +15 | 0 / +41 / +173 / +1 | 0 | 0 / +4 / +1 / 0 |
Fitted reference for the whole graphics entity (T0, `stats-b821`): 1,532 ALMs, 38 M10K, 6 DSP. Whole device as shipped: 15,484 to 15,507 ALMs (84 %), 274 to 281 of 308 M10K, 23 of 66 DSP; LABs 93 % at T0. Per set: the TAU set's map figures not above the first row (+5 % ALM); the GALLERY set's not above the second; the all-off build equal to a build without the feature code (map level). `FEAT_WIDE` and `FEAT_OVERLAP` are measured separately (their row storage may cost an M10K; the owner decides on the figures, D-T24). **Target (not a requirement):** DSBLIT without DSP blocks.

### 7.6 Who checks what (the requirements the author cannot run alone)
| Requirement | Checked by | With |
|---|---|---|
| 7.1 ceilings | the author on the realistic bench of the package (port-level, no old engine); confirmed by the oracle side on the same bench with both engines (gate 7) | conformance plan 7.2 |
| C-FILL-2 600 cycles, C-IDLE-2 | the author on the functional stub and mixed stream of the package | conformance plan 7.1, 7.3, 7.4 |
| 7.2 per-tick | owner, on a Pocket (DEV pages) | conformance plan 9 |
| 7.3 word counts | the author (protocol monitor) | conformance plan 2.4 |
| 7.5 fit and map | the coordinator on the VM (map probes, one fit after the host gates) | conformance plan 6, 8 |
| "a feature that is off leaves no logic" | the coordinator (map probe); the author shows the all-off build passes every base vector | conformance plan 6 |

---

## 8. PINNED rules (one table)
| Rule | What | Artefact that pins it | Test |
|---|---|---|---|
| C-IF-1 | MMIO command packing (bits 22:0) and opcode values | `fw2/gfx/gfx.c` (Tau Alpha and Gallery) | SoC bench + firmware harness |
| C-Q-2, C-Q-3 | 255 held slots, full flag, dropped push counted | T3 spec, `fw2` poll, `tb_tau_gfx_t3` | queue-pressure vectors |
| C-MEM-1..5, -7, -8 | memory protocol, lengths 1..512, fill marking, write completion | `SDRAM_CONTROLLER_CONTRACT.md` section 4, `tau_sdram_a_gfx_if`, scheduler `bad_req` | protocol monitor on every run |
| C-FONT-1 | font word layout | `FONT_SPEC.md`, `fw2/gfx/font.c` | font vectors (every code 0..255) |
| C-FILL-1, -2, -4 | fill address, line-buffer address, done report, wait bound, toggle handling | scan-out contract; B-904, B-929 | fill vectors, fill-wait monitor, chip-model run, Pocket `GFX SCAN LATE` |
| C-MAP-1 | pitch 512, stash layout | HOST_TABLE, `canvas.py` | address vectors |
| C-RECT-1 | rectangle | `canvas.py`, `tau_fb.js`, HOST_TABLE | directed + random |
| C-BAR-1 | bar with `lit` clamped | `canvas.py`, `tau_fb.js` (after the clamp fix), HOST_TABLE, packs | lit 0, 1, h-1, h, h+1, 127, 128, 511 |
| C-CHAR-1, -2 (1x), -3 | glyph mapping, 1x cell, mix formula | `FONT_SPEC.md`, `fw2` text, shipped screens | font vectors; screenshot gate |
| C-BLIT-1, -3, -6 | blit addressing, blend, width domain | `canvas.py`, `tau_fb.js`, HOST_TABLE, Scope pack, `tb_talos_tilecopy` | blit vectors, alpha 0, 1, 127, 128, 255 |
| C-SBLIT-1, -2 | nearest map, 127 clamp on both axes | `canvas.py`/`tau_fb.js` (after the row fix), shipped hardware + D-T21 | sblit vectors incl. clamp |
| C-CBLIT-1 | palette lookup | `canvas.py`, `tau_fb.js`, HOST_TABLE | cblit vectors |
| C-FENCE-1 | fence semantics | `gfx.c`, HOST_TABLE, `tb_tau_gfx_t3` | fence storms |
| C-CORN-1 | CORNERS pixels | Gallery 1.0.0, Gallery bench | Gallery vectors, thumbnail golden |
| C-DSB-1 | DSBLIT pixels | Gallery 1.0.0, Gallery bench | Gallery vectors, thumbnail golden |
| C-DBUF-1, -2, -4 | double-buffer rule (first word of the row), flip at vblank, whole rows | `gfx.c`, `tb_helios_dbuf` | dbuf vectors |
| C-ORD-1 | row read before row write, top-down, all blit-class and COPY | `fw2/gfx/scroll.c`, `tb_tau_gfx_move` | overlap vectors |
| C-ORD-4 | changes after a fence apply | `gfx.c` | fence-then-change vectors |
| C-RET-1, C-IDLE-1 | retire once, idle definition | T3 spec, `tb_tau_gfx_t3`, `fw2` | status vectors |
| C-VIEW-1, -2, C-DBL-1 | viewer latch, fetch, doubler | Gallery 1.0.0, `tb_tau_gfx_view` | ported frame bench |
| C-WIDE-2 | no illegal request at any width | scheduler `bad_req` | width sweep 0..511 |
| C-REV-1 | bit 23 clear is v0.1 behaviour | every shipped command word | every vector (rev 0) |

**Count (v0.2, by identifier in sections 1 to 6): 100 identifiers: 41 PINNED, 30 MATCH, 17 FREE, 9 CHANGE, 2 OPT-IN, 1 REQUIREMENT, 0 PROPOSAL rules** (the one proposal left, capability bit 24, sits inside C-CAP-1 and is owner item O2). C-FILL-2 is PINNED and carries a latency requirement. UNCONFIRMED: 0 (C-DBUF-3, the only one in v0.1, settled as FREE). v0.1 had 77 (38 / 22 / 12 / 3, 1 PROPOSAL, 1 REQUIREMENT); C-IF-5 moved from PROPOSAL to CHANGE, C-DBUF-3 from MATCH to FREE, C-REG-1 from FREE to MATCH, C-FILL-3 from FREE to CHANGE; 23 identifiers are new.

### 8.1 Identifier list by tag
* **PINNED (41):** C-BAR-1, C-BLIT-1, -3, -6, C-CBLIT-1, C-CHAR-1, -2, -3, C-CORN-1, C-DBL-1, C-DBUF-1, -2, -4, C-DSB-1, C-FENCE-1, C-FILL-1, -2, -4, C-FONT-1, C-IDLE-1, C-IF-1, C-MAP-1, C-MEM-1, -2, -3, -4, -5, -7, -8, C-ORD-1, -4, C-Q-2, -3, C-RECT-1, C-RET-1, C-REV-1, C-SBLIT-1, -2, C-VIEW-1, -2, C-WIDE-2.
* **MATCH (30):** C-BLIT-2, -4, -5, C-CBLIT-2, -3, C-CHAR-5, -6, C-COPY-1, C-DSB-2, C-FILL-5, C-GEN-1, -3, C-ORD-2, C-OVL-2, C-PAR-2, -3, C-Q-1, -4, C-REG-1, -2, C-RRECT-1, C-RST-1, -3, -4, -5, C-RUN-1, C-SBLIT-3, -4, C-VIEW-3, -6.
* **FREE (17):** C-BLIT-7, C-CBLIT-4, C-DBUF-3, C-DSB-3, C-FILL-6, C-GEN-2, C-MEM-6, C-ORD-5, C-PAR-1, C-Q-5, C-REG-3, C-RRECT-2, C-RST-2, C-SBLIT-5, C-SOC-1, C-VIEW-4, -5.
* **CHANGE (9):** C-CAP-1, C-CHAR-4, C-CHAR-7, C-ESC-1, C-FILL-3, C-IF-5, C-IF-6, C-OP-1, C-REV-2.
* **OPT-IN (2):** C-WIDE-1, C-OVL-1.
* **REQUIREMENT (1):** C-IDLE-2.
* **New in v0.2 (23):** C-PAR-2, -3, C-SOC-1, C-CAP-1, C-IF-6, C-REG-2, -3, C-DBUF-4, C-FILL-6, C-GEN-3, C-BLIT-7, C-CBLIT-4, C-SBLIT-5, C-CHAR-7, C-WIDE-1, -2, C-OVL-1, -2, C-REV-1, -2, C-RST-4, -5, C-VIEW-6.

---

## 9. Owner questions: v0.1 closed, v0.2 open
**Closed (v0.1 Q1..Q7):** Q1 viewer block `0x280..0x290`, 10-bit decode, capability bit 20 first (D-T23; C-IF-5). Q2 the derived light table, same release (D-T23; refitted per D-T25, C-CHAR-7). Q3 reserved opcodes are no-ops (D-T23; C-OP-1). Q4 bits 22 and 23 reserved for wide rows and overlap-safe copy (D-T23; now C-WIDE-1, C-OVL-1). Q5 `CBLIT_BURST` an ignored parameter (D-T23; C-PAR-1). Q6 the models clamp BAR and SBLIT rows (D-T23; plan 1). Q7 FREE (D-T25; C-DBUF-3).

**Open for the owner (v0.2):**
| # | Item | Proposal |
|---|---|---|
| O1 | parameter names for the two opt-ins | `FEAT_WIDE` (bit 22), `FEAT_OVERLAP` (bit 23), default 0, in no named set until measured |
| O2 | capability bit 24 = "`cmd_rev` honoured" (1 in every v2 build) | approve; D-T23 placed the capability bits at `[21:17]` plus 22 and 23, so bit 24 needs a decision; it also lets firmware tell the v2 engine from the old one |
| O3 | the light text table: the refit `0 0 1 2 2 3 4 4 5 6 7 8 9 11 13 16` differs from the table in use at nine levels (the withdrawn v0.1 alternative differed at six) | take it in the same release as the dark table (as Q2 decided for the derived table) |
| O4 | SBLIT burst target of 4.0 cycles per output pixel | approve as the target (the requirement is the no-regression ceiling either way) |
| O5 | stale fill requests under C-FILL-3 | ask the scan-out contract owner whether a request older than one scanline may be dropped and counted |
| O6 | the semantics of `R_FB_GO` bit 23 (row order only, BLIT/COPY/CBLIT only, other opcodes ignore it) | approve as written in C-REV-2 |

---

## 10. Glossary and trace table
**Glossary.** *Accepted push*: a push made while the queue was not full. *Held*: pushed and not yet dispatched. *Dispatch*: the moment the engine starts a command. *Retire*: the moment a command's writes are complete and the retirement count steps. *Frame-offset address*: the 19-bit `A + 512y + x` form. *Blit-class*: BLIT, SBLIT, CBLIT, DSBLIT. *Sticky*: held in SoC registers between commands. *Fill*: the engine's read of one display line into the line buffer for the scan-out. *Engine reset / CPU reset*: section 2.2. *Snapshot result*: the result of reading every word a command needs before it writes any. *Functional stub*: the memory model of the package (section 7.1 context). *Realistic path*: scheduler, PHY and chip model. *Class*: a named kind of allowed difference between old and new engine in the classified differential.

**Trace (requirement to conformance test class).** D = directed vectors; R = constrained-random differential; P = performance bench; S = structural/map check; H = Pocket.

| Requirement | Classes |
|---|---|
| C-IF-1, C-IF-5, C-IF-6, C-CAP-1 | D (SoC bench), S (decode, caps) |
| C-PAR-1..3, C-SOC-1 | S (elaboration matrix) |
| C-Q-1..5 | D, R (back-pressure), S |
| C-MEM-1..8 | D (protocol monitor on every run), R, P |
| C-FONT-1, C-CHAR-1..7 | D (all 256 codes, both tables, four scales), R, H (screenshot gate) |
| C-FILL-1..6 | D, R (fill-wait monitor), P, H (`GFX SCAN LATE`) |
| C-OP-1, C-GEN-1..3 | D (reserved and zero vectors, 2^19 edge), R (out-of-domain fuzz with safety monitor) |
| C-MAP-1, C-RECT-1, C-RUN-1, C-BAR-1 | D, R |
| C-COPY-1, C-BLIT-1..7 | D, R, H (Scope, crossfade) |
| C-SBLIT-1..5, C-CBLIT-1..4 | D, R, P (SBLIT burst), H (Chladni, Waterfall) |
| C-RRECT-1..2, C-CORN-1, C-DSB-1..3 | D (Gallery vectors, thumbnail goldens), R |
| C-FENCE-1, C-RET-1, C-IDLE-1..2 | D, R (fence storms), P |
| C-ESC-1 | D |
| C-DBUF-1..4 | D, R, H |
| C-ORD-1..5 | D (overlap), R (mid-stream changes after fences) |
| C-WIDE-1..2, C-OVL-1..2, C-REV-1..2 | D (width and overlap sweeps, `cmd_rev` vectors), R (opt-in configurations), S (map cost) |
| C-REG-1..3, C-RST-1..5 | D (reset mid-run, register sequences) |
| C-VIEW-1..6, C-DBL-1 | D (ported frame bench), P |
| 7.1 to 7.6 | P, S (map probes, two-seed fit), H |

---

## 11. Resolution of the G1 model author's items (v0.1 review)
Resolution types: **T** = contract text changed; **P** = conformance plan changed; **D** = stated decision with its reason; **F** = left free deliberately, with the reason.

### 11.1 The 32 gaps
| Gap | Resolution | Where / reason |
|---|---|---|
| 01 | T | C-PAR-2 (the multiple-of rule applies only with VIEW; VIEW needs 400) |
| 02 | T | 1.4 table states the three base parameters per set |
| 03 | T | C-SOC-1: the SoC raises the error; the engine elaborates either way |
| 04 | T | 2.2: 9-bit decode; the "8 bits" sentence of `MMIO_ALLOCATION.md` is stale (a doc follow-up) |
| 05 | T | C-DBUF-1: the row's first word decides; the row moves whole |
| 06 | T | C-REG-1 MATCH: selector 7 writes REINDEX, then 0 |
| 07 | T | C-Q-2: held vs dispatched; dispatch needs `p0_available` |
| 08 | T | 2.2 and C-RST-5: engine reset and CPU reset named; `FB_*`, `FB_STALL` cleared by the CPU reset |
| 09 | T | C-RST-4 MATCH: `fill_seen`, `fill_done_line` kept |
| 10 | F | C-REG-3: not observable (reads 0, engine ignores the input) |
| 11 | T | C-REG-2 MATCH: wraps modulo 4,096 |
| 12 | T | C-COPY-1 domain completed (`h`, C-GEN-3); out of domain stays C-GEN-2 |
| 13 | D | C-BLIT-7 FREE: skipping or rewriting a keyed word gives the same memory; both fit the 7.3 ceiling; no artefact depends on the write count |
| 14 | D | C-CBLIT-4 FREE: CLUT content at configuration is undefined; vectors load all 256 entries |
| 15 | T | C-ORD-1 extended to SBLIT and DSBLIT |
| 16 | T | C-GEN-3 for every frame-offset command |
| 17 | F | C-RRECT-1: out-of-domain corners stay FREE under C-GEN-2 (no caller relies on them; the safety rule binds) |
| 18 | P | plan 1 and 10: the data (Helios corner table, theme palettes, font images, Gallery's DSBLIT cases as G1 vectors) enter the package |
| 19 | T | C-VIEW-6: modulo 2^25 |
| 20 | F | section 6: `view_en` is an engine input; what drives it belongs to the second-step contract |
| 21 | F | `VIEW_CAPS[1:0]` defined by the second-step contract (they describe the scan-out, not the engine) |
| 22 | T | C-VIEW-6 and C-PAR-2: 11-bit index, at most 2,048 |
| 23 | T | C-PAR-3: 0..16, elaboration stops otherwise |
| 24 | T | 3.4 tables refitted on the C-CHAR-3 arithmetic, method and metric stated; tool corrected |
| 25 | T | C-FILL-1: lines 360..1023 read buffer 0 |
| 26 | T+P | C-FILL-6 FREE; plan: a compared fill follows a wait for idle |
| 27 | P | plan 2.1 (e): CRC-32 defined (algorithm, byte order, range) |
| 28 | T | 2.2.1: `FB_STALL` is a SoC counter, cleared by the CPU reset; not an engine output |
| 29 | T | C-ORD-4 lists `text_light`, `dbuf_cpu_buf`; C-DBUF-4 per-row rule |
| 30 | T | C-IDLE-1 restated in program order |
| 31 | P | plan V-DSB: strides 512 and 1,023 |
| 32 | T | C-SBLIT-1 informative map 1→0, 2→2, 3→3 |
Totals: **T 23** (gaps 01-09, 11, 12, 15, 16, 19, 22-26, 28-30, 32), **P 3** (18, 27, 31), **D 2** (13, 14), **F 4** (10, 17, 20, 21) = 32. Gap 26 changes both contract and plan (counted under T).

### 11.2 The 5 contradictions
1 (C-Q-2 against its test): C-Q-2 rewritten (held vs dispatched). 2 (`VIEW_LINE_WORDS` against 512): C-PAR-2. 3 (stride 1,208): plan V-DSB 512 and 1,023. 4 (decode width): 9 bits stated; `MMIO_ALLOCATION.md` follow-up. 5 (mutant M2 unobservable inside the bar): plan M2 is "paints above the bar when `lit > h`", killed by the write-rectangle monitor and V-BAR `lit = h + 1`.

### 11.3 The 12 old-design passages
1 `CBLIT_BURST` → C-PAR-1 states no behavioural effect. 2 old mutation hooks → removed (1.3 last bullet). 3 C-MEM-5 remark → removed. 4 C-MEM-6 history → removed. 5 C-FILL-3 → a CHANGE rule stated as behaviour. 6 C-OP-1 → behaviour plus the differential class. 7 C-BLIT-6 `w mod 128` → removed. 8 C-RRECT-1 remark → replaced by the safety requirement. 9 C-VIEW-4 latency remark → removed. 10 resource sentences → requirements in 7.5. 11 port table and C-FILL-4 → the port table is declared the drop-in interface; C-FILL-4 restated as behaviour, the synchroniser a review item. 12 the 7.1 stub table as the performance contract → 7.1 states realistic-path ceilings; stub figures are context.

### 11.4 The 7 uncheckable requirements
1 R4 → absolute ceilings in 7.1 and a port-level realistic bench in the package (7.6). 2 C-FILL-2 stub and stream → in the package. 3 C-IDLE-2 → clock phases stated. 4 7.2 → a hardware gate for the owner (7.6). 5 7.3 bandwidth → word-count ceilings per command. 6 7.5 fit → the coordinator's gate. 7 all-off map proof → the coordinator's map probe; the author's part is the all-off vector run.
