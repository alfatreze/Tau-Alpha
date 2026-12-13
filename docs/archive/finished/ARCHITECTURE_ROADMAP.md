> ARCHIVED 2026-12-12: the September phase ordering; the phases it orders are built or replaced (docs/ROADMAP.md is the live order). Replaced by [docs/ROADMAP.md](../../project/ROADMAP.md). Kept for history, not maintained.
> STATUS: HISTORICAL-REFERENCE: kept as the record of a past design, plan or finding; not maintained.

# Architecture roadmap (720 last)

**Status:** planning document, 2026-09-20. No code, RTL, card or VM change.
Supersedes nothing; it orders the existing plans (`PSRAM_IMPLEMENTATION_PLAN.md`,
`SDRAM_MEMORY_ARCHITECTURE.md`, `EQ_DESIGN.md`, `PLAYLIST_SDRAM_MOVE_SPEC.md`).
Evidence labels as elsewhere: **[HW]** Pocket result, **[RTL]** read in source,
**[DOC]** documentation, **[EST]** estimate to be measured.

## 0. Owner decision

Resolution 720 is the **last** item. Every other feature is prioritised ahead of
it. Consequence: everything built earlier must not assume 400x360 or a 512-word
stride, so that 720 later is a configuration and memory-map change, not a rewrite
(section 4).

## 1. Corrections that shape the order

1. The CPU already has 4 KiB I/D caches (32-byte lines, cacheable by address bit
   31) **[RTL]**. The "cached window" is the `0x4010_0000` alias, which returns a
   bus error today. What is missing is a line-fill adapter (Phase 2 step 3,
   KB-024), not a new cache.
2. Moving data to SDRAM/PSRAM frees address space, **not** M10K blocks. Blocks
   only return if the 256 KiB CPU RAM shrinks (Phase 4), and `.text` alone is
   135,508 B, so that needs cold code executing from a cached window (Phase 3).
3. The SDRAM owner-locking arbiter (scanout wins) already exists. Audio as a
   real-time client would extend it; it is not new work unless the audio ring moves.
4. The draw engine (`mp3_fb`: RUN/RECT/CHAR FIFO, scanout-first dispatcher) is
   already a small 2D engine. The GPU is an extension of it.
5. Partial MP3 acceleration is already a deferred item with a profile-first gate.

## 2. Budgets (shared, tracked across phases)

| Resource | Now | Owner of the next claim | Rule |
|---|---|---|---|
| M10K blocks | 300 / 308 **[HW]**; **full per-instance map in `docs/archive/finished/PHASE_F_SPEC.md` section 1** | GPU working buffers, kernel buffers | Size each first (EST). Stay at <= 300 until a consumer is measured to need more. **85% of the 300 is one thing: the 256 KB main RAM (256 blocks).** Release plan and ledger: PHASE_F_SPEC section 4. |
| MLAB | **0 used** — entirely unclaimed | small SDP FIFOs and delay lines migrated off M10K | The EQ set the precedent (`ramstyle = "MLAB, no_rw_check"`; its design doc: "the EQ must not use M10K"). ~7 blocks are recoverable this way for no functional change. |
| **ALMs (logic fabric)** | **RESOLVED for the current bundle [HW, B-378]: 18,064 / 18,480 -- 98%, fits with 416 ALMs (~2%) to spare, all four corners closed clean (worst setup +0.116 ns, worst hold +0.231 ns, TNS 0.000 everywhere).** Baseline before the fix (all6-combined + unfixed `tau_flac_lpc`) was 17,285/18,480 (94%) *without* LPC, and adding it unfixed needed the equivalent of >20,610 ALMs -- over capacity even alone, a real Fitter failure (`Error (170012): Fitter requires 2061 LABs, device has 1848`), not a timing miss. **Corrects the old "~35% free" MLAB-row estimate above**, which this real measurement disproved. Root cause and fix, in two real attempts (`analogue-pocket-dev` skill KB-069, local, corrected in place after the first attempt's real numbers came back): Attempt 1 (B-377) assumed the expensive part was `hist_mem`'s 31-way parallel-shift WRITE and converted it to a ring buffer -- correct, but a real **negative result**, essentially zero ALUT/register change (1,922->1,914), because the write side was always cheap. Attempt 2 (B-378), the actual fix: the expensive part was the READ side -- `hist_mem[addr]`/`coef_mem[addr]` at a runtime-computed index costs a LUT mux regardless of write pattern. Forced both into `ramstyle="MLAB, no_rw_check"` (this project's own established idiom, `mp3_fb.sv`'s `glyphbuf`) to route the read through dedicated memory hardware instead, which needs a registered (1-cycle) read -- split the MAC state into two (present address, then accumulate once the read lands), doubling tap cost to 2 cycles (max 64/sample, trivially fine even at 96kHz). Re-verified against the full existing testbench (20,000 vectors, sequential push test, 5 mutation hooks) after BOTH attempts -- unchanged, confirming each RTL change was itself correct even when the first one didn't help resource-wise. Full story: B-376/B-377/B-378 in `docs/AUDIT_TRAIL.md`. | any new hardware kernel (MP3 IMDCT, any Talos opcode) | **This, not M10K, is the tight budget for new RTL -- 2% margin left, not comfortable.** Before adding a state array to any kernel: does it need MEMORY (single address touched per cycle) -- if so, force `ramstyle` explicitly AND accept a registered read (pipeline accordingly), a plain declaration is not enough (KB-069). `mp3_fb` (Talos, the blit engine) is 12,763 ALUTs alone -- 47% of the whole design and the single largest consumer by far, but it is one flat file with no internal entity boundaries Quartus can report separately, so whether it also has an oversized substructure needs reading the RTL directly, not a synthesis-report shortcut. A memory-inference pass on it specifically came back clean (`cmd_mem`/`linebuf` explicit `ramstyle="M10K"`, `glyphbuf` explicit `"MLAB"`, `clut` has no attribute but the entity report confirms it DID auto-infer as a 4096-bit `altsyncram` anyway) -- so the KB-069 class of bug is ruled out there specifically. **Flagged as the next candidate for a closer look** if more headroom is ever needed -- not urgent now that LPC fits, but its size is still unexplained and this project has repeatedly found real waste inside it before (the shared glyphbuf write-network congestion B-109/150, the rounded-rect cut-LUT chain B-211); the investigation needed is opcode-by-opcode logic-complexity reading, a bigger and more open-ended task than the array-inference check that found the LPC issue, not started. `tau_mp3_poly` (2,142 ALUTs) and `eq_biquad` (1,313 ALUTs) were checked and are NOT flagged -- both already have deliberate, explicit `ramstyle` choices on every state array (source-verified by reading the RTL, not just their size). |
| DSP blocks | 11 / 66 **[HW]** (includes the shipped EQ's one) | GPU blend, spectrum filter bank, kernel accelerator | Track per phase. DSP is **not** the constraint here; block RAM is. |
| MMIO offsets | used up to 0xAC (0xA8 + PSRAM window counter) in a 4 KiB page; table in `docs/reference/MMIO_ALLOCATION.md` (corrected 2026-09-21) | EQ extras, accelerators, GPU | Allocate from the table before any new block. Do not widen the page (8 offset bits are decoded; 0x100+ aliases). |
| SDRAM bandwidth | scanout about 17 MB/s (400x360x60x2) **[EST]** of 200 MB/s peak | audio (if ring moves), GPU, CPU window | Add a busy-cycle counter, bundled into the Phase F blit-engine build (deliberately skipped in Phase C/G3 so timing changes there stayed attributable to PSRAM instruction fetch alone; owner decision 2026-09-22). |
| Quartus slots | about 45 min per build, one at a time | every RTL change | Bundle RTL changes into one build where safe; multi-seed each. |
| Decoder stage cost (Phase D step 1) | **[HW, B-087]** MP3 measured, prediction wrong: **Subband (the synthesis filterbank) dominates, not the bit reader.** Three bitrates, `TAU DEV 36`: 128 kbps CBR 44.1k H3/I11-12/S55 (~69-70% of realtime); 320 kbps CBR 44.1k H5/I13/S55 (~73%); 320 kbps CBR 48k H5/I13/S59 (~77%). Huffman/bit-reading (H) is the *smallest* share at 3-5%, confirmed unchanged whether an accidental 1.2x speed mode was engaged or not (retested) — the speed feature resamples already-decoded PCM downstream of Subband, so it doesn't touch these numbers. **FLAC's R could not be refreshed**: the `flac-tests/` synthetic vectors used (t1-t6, chosen because the original FLAC.md files are gone, see B-086) turned out to be built entirely from VERBATIM subframes (`tools/flac_make_test.py`: "every subframe VERBATIM", for decode-path correctness testing) — VERBATIM bypasses the Rice/LPC bit-reader path R measures, so R0 across all six is the *correct* reading for that content, not a bug, and not evidence about real-music cost. FLAC.md's original 64-76% R stands unrefreshed; needs a real-music FLAC file to redo. **Conclusion: the two codecs point different ways, so the kernel order is per-codec, not universal.** For MP3 the *original* roadmap order (filterbank first) is right after all — a bit-reader kernel would only touch 3-5% of decode, while the filterbank is over half; D3's inference (extrapolating FLAC's bit-reader dominance to MP3) was an overgeneralization and is corrected here. FLAC's own bit-reader-first case (from the real measurement that does exist) is untouched by this — it was never about MP3. | Kernel work (Phase D step 7 / PHASE_F_SPEC item 7) | **MP3: build the synthesis-filterbank kernel first**, matching the pre-D3 roadmap order. **FLAC: still open** — redo the R refresh on a real-music FLAC file (t1-t6 cannot answer it) before ordering FLAC's kernel. **[HW, B-098] FLAC refresh done, on the content-controlled Test Album** (real music, not synthetic vectors; a cross-format contamination bug found and fixed along the way, B-097). MacCunn (dense) R 12% (44.1k) / 15% (48k); Clementi (sparse) R 7% (44.1k) / 11% (48k) — confirms Subband/MP3's finding of "bit reader is not always dominant," but **contradicts FLAC.md's own original figure** (Pink Floyd 16-bit measured R=64%; these two pieces sit at 7-15%, nowhere near it) despite both being real, comparably-bitrated 16-bit content. Not yet explained — content/dynamics may matter far more to R than bit depth alone, or the original files had some other distinguishing property; needs the *same* files re-measured before trusting either number over the other, and neither is a stand-in for the other. MP3's own finding holds up cleanly on real content: Subband dominates (41-58%), Huffman smallest (2-5%), rising slightly with bitrate as predicted (H 3%→5% at 128→320 kbps) while IMDCT/Subband stay roughly flat — matching the *design*, not the earlier stress-test-file numbers. One new, unpredicted result: at the same 320 kbps, all three stages read *lower* at 48 kHz than 44.1k (H5/I13/S54 vs H3/I9/S41) — consistent with the same bits-per-sample logic FLAC.md found (320 kbps over more samples/sec means fewer coded bits per sample), now shown to apply to MP3 too. |

## 3. Phases

### Phase A - close the current product RTL
- A-114 probe-free fits (seeds 1, 2) finish; pick by the pre-set rule.
- Re-run gates 2-4 (`CURRENT_STATUS.md`) on the probe-free RTL: margin/soak,
  contention with real playback, product build.
- Decide promotion of the A-105 playlist-in-SDRAM move (`TAU_PL_SDRAM`, 13 KiB;
  A-096 says this alone leaves about 12.7 KiB spare, enough for the 7-row settings
  menu). The 24 KiB target is not supported by a measured need.
**Exit:** probe-free window RBF passes the gates; playlist move decided.

### Phase B - measurements (mostly no hardware)
1. **M10K map** from the Quartus fit report: per-instance blocks, what is movable,
   what breaks if moved. No hardware, no build. **DONE 2026-09-22** - derived from
   the B-018 product-config fit report, cross-checked against seven other saved
   fits (all 300/308). Table and analysis: `docs/archive/finished/PHASE_F_SPEC.md` section 1.
   Follow-up: extend `tools/quartus_fit_summary.py` to emit this table per build
   instead of it being hand-derived.
2. **SDRAM busy-cycle counter** (scanout + CPU window + audio) published via
   `interact.json`. **Not yet built.** Deliberately left out of every RTL build since
   (A-101/A-114 product fits, B-005/007/018 PSRAM builds, the G3 instruction-fetch
   build) so each build's timing/gate changes stayed attributable to what that build
   actually changed. Now targeted at the **Phase F blit-engine build** (owner decision
   2026-09-22): that build already changes RTL and firmware together and a Quartus
   slot is being spent anyway, matching the "no extra slot" rule below.
3. **SDRAM map document**: framebuffer, upstream font (byte 2 MiB), Tau diagnostic
   window (2-3 MiB), CPU windows from 1 MiB, PSRAM window, and a **reserved region
   for a 720 framebuffer** (about 1.15 MB **[EST]**, more than the 1 MiB now kept
   free). Upstream flagged the font collision; write this before either side moves.
4. **MMIO allocation table** covering PSRAM, EQ, accelerators, GPU. (Done: `docs/reference/MMIO_ALLOCATION.md`.)
**Exit:** three documents/tables reviewed; counter bundled into the Phase F build.

### Phase C - PSRAM (P2-P5 of the PSRAM plan)
**Status (2026-09-21):** P2 and P3 done on the Pocket, read margin measured, P4 (CPU window) built and simulated with two Quartus builds running; see `docs/logs/sessions/SESSION_HANDOFF_PSRAM_2026-09-21.md`.
- P2 diagnostic core (bundle with the Phase B counter), P3 Pocket matrix (5 cold +
  5 warm), P4 uncached window plus A-094/A-097-style cost and soak, P5 one cold-data
  move (`art_acc` only if the measured cost keeps the decode delta small).
- Keep PSRAM behind the existing decoder/bus interface (single outstanding request,
  held response, `clk_sys`, no arbiter). Firmware uses ready/wait, never fixed
  delays. Real-time masters (scanout, audio) never touch PSRAM.
**Exit:** PSRAM access cost and worst case measured; no SDRAM gate affected.

### Phase D - hardware audio (partial acceleration)
**Status correction 2026-09-22:** step 2 (the EQ) **shipped some time ago** - `eq_biquad`
is instantiated in `mp3_soc.v`, listed in `ap_core.qsf`, wired to `R_EQ` (0x68) and
confirmed on hardware. `EQ_DESIGN.md`'s "Nothing here is built" was stale and is
corrected. The EQ's one DSP is already inside the 11/66 figure in section 2.

1. **Profile** the software decoder first (CPU share per stage). If it is already
   fast enough, stop here for kernels. **This has never been run**, and it is free -
   no RTL, no Quartus slot. It gates everything below and may cancel it.
2. ~~**EQ**~~ - shipped, see the correction above. It also set the M10K precedent this
   project now relies on: "the EQ must not use M10K", solved with MLAB.
3. **One kernel at a time.** **Ordering corrected 2026-09-22:** this list used to read
   "synthesis filterbank, then IMDCT", but the only real measurement points elsewhere -
   `docs/features/flac/FLAC.md` reports the **bit reader at 64-76% of FLAC decode time**, rising with
   bitrate. A bit reader is a barrel shifter and a table (~1-2 M10K), not a DSP kernel
   (~8-12 M10K for the MP3 synthesis filterbank, whose V[] buffer must be on-chip). So:
   smallest and best-evidenced first, and only after step 1. There is still **no MP3
   per-stage profile at all**. Memory-mapped block with on-chip buffers, completion flag,
   software path kept selectable and bit-exact compared over a long soak.
4. Each stage records ALM/DSP/M10K/timing and audio underruns under the existing
   stress matrix.
5. **Spectrum filter bank** (moved here from "someday"): port the shipped software
   octave cascade into RTL. ~0 M10K, one time-shared DSP MAC. Rationale and the
   decision *not* to build an FFT: `docs/archive/finished/PHASE_F_SPEC.md` section 7.
**Exit:** per-stage resource line added to section 2; no underrun regression.

**Parked, independent of this phase (owner, 2026-09-23): MOD/tracker format support.** Full
design in `docs/features/MOD_TRACKER_SUPPORT_SPEC.md` - software mixer first (profile before any RTL,
same discipline as step 1 above), toggleable Amiga output filter (cutoff value OPEN pending a
verified source), quantization effect (needs disambiguation: linear 8-bit vs. non-linear
companding, not the same feature), and a tracker pattern-view UI gated on the Phase F blit
engine's ticker/overlay primitives. Architecturally independent of this phase's kernel work - no
shared code path with MP3/FLAC, not a Phase D sub-item.

### Phase E - media library
- Firmware and data layout first: indexes and sorted tables in SDRAM/PSRAM, loaded
  on demand; large-list behaviour already proven to 240-256 entries (A-108).
- Optional small FPGA helpers only if measured: SD-to-memory copy engine, CRC/hash
  for change detection.
- Cover art: decide `art_acc` placement from the Phase C cost, or restructure the
  decode.
**Exit:** library size/latency targets defined and measured; no BRAM growth.

### Phase F0 - JTAG debug access (immediately before the blit engine)
- Owner decision 2026-09-21. Procedure and background: `docs/procedures/JTAG_DEBUG_ACCESS.md`
  (USB-Blaster through UTM works; `quartus_pgm` reloads a `.sof` in about 5 s).
- Add, behind a macro and in the Diagnostic Build only: SignalTap for the memory
  controllers and video timing; a JTAG-to-Avalon master for memory/frame reads and MMIO;
  optional JTAG UART. Check free M10K/ALM and timing first; release stays unchanged.
- First step: the SignalTap proof build (files prepared, `docs/procedures/JTAG_DEBUG_ACCESS.md` s5.5).
**Exit:** a frame buffer and a memory range read from the Mac; a SignalTap capture of an
SDRAM window access; fit still closes on several seeds; product config unchanged.

### Tooling track - faster firmware testing (added 2026-09-21, B-034)
Not a phase of its own; each item is scheduled where it first pays off. Basis: firmware (`tau.rom`) is delivered from the SD card at core start, so JTAG alone
does not shorten a firmware iteration (JTAG reload re-initialises the core and re-delivers slots, but the ROM must still be on the card).
1. **Host-side firmware harness** - starts with Phase E firmware (media library phase 2, `TAU_LIBRARY`). Extend `tools/host` and the real-CPU sim (`sim/tb_psram_fw.v`)
   with a file-backed fake bridge (serves `tau-library.tdb`, music files, data slots) and a framebuffer-to-PNG dump. Use it first for the library loader, browse
   logic and the E10-E17 corruption matrix; then reuse for BUG-001 (path handling), settings, and the Phase F blit engine's firmware side. Most valuable while a feature
   is being written, before any Pocket run. Exit: library loader and browse pages run in the harness over the same fixtures as the Python reference reader.
2. **One-command card push** (`make card-fw` style: backup, copy, `cmp`/SHA-256, remove `._*`, sync, eject; stops for owner approval before writing) - ready by the end
   of Phase E firmware, before the first library Pocket install (`TAU PSRAM 07`); useful for every later numbered test core. Removes manual steps, not the approval rule.
3. **JTAG RAM loader** (debug-only bitstream: Virtual JTAG block writes firmware into CPU RAM and resets the CPU; seconds per iteration, no card swap) - a decision gate,
   not a commitment. Earliest sensible point: Phase F (blit engine), where RTL and firmware change together and one Quartus build is being spent anyway; bundle it into that
   build rather than paying for its own. Also reconsider if firmware iteration count is still the bottleneck after items 1 and 2. Rules: separate dev bitstream, never the
   product one (B-021: shared RTL changes even with macros off); needs a host tool to drive the JTAG chain (VM blaster or a host tool); full gates if it ever touches shared RTL.
4. **VM stays RTL-only.** The media library needs no RTL and no Quartus build.
5. **Quartus Rapid Recompile, for the fit side rather than firmware (added 2026-09-23, KB-046).** A distinct
   cost from the above: this project's own recent history is ~15+ full Quartus fits across the Phase F blit
   engine work alone, each 50 min-1h45m, almost all touching only one file (`mp3_fb.sv`) while the VexRiscv
   core, SDRAM/PSRAM controllers and `apf_top` stayed unchanged. Quartus's **Rapid Recompile** feature
   (distinct from full incremental compilation, which needs explicit design partitions and is judged not
   worth the setup for a single-owner, single-partition-in-practice design like this one) reuses prior
   fit/routing results for small isolated changes with **no partition setup required** - Intel's own figures
   are ~65% average compile-time reduction for exactly this shape of change. Not yet tried on this project.
   Before trusting it as the default: confirm the installed Quartus edition supports it, and verify the
   *timing result* doesn't silently degrade from reused placement (compare against a from-scratch fit of the
   same RTL once). Full detail and a validation plan: `KB-046` in the `analogue-pocket-dev` skill's local KB.

**Parked in Phase E (owner, 2026-09-21):** a Settings (advanced) switch to disable / enable the library, with a confirmation and an explanation of what it does; design notes in `docs/features/MEDIA_LIBRARY_0.4_SPEC.md` section 13. Also open in Phase E: library resume (two persist words) and a Diagnostic Build library check page.

**Parked behind more free CPU RAM (owner, 2026-09-21):** library resume by second, the Diagnostic Build library page, negative-test indexes, fixtures for the new screens, Settings-style legacy playlist overlay, per-colour text colours, release 0.4 documents; list and memory sources in `docs/features/MEDIA_LIBRARY_0.4_SPEC.md` section 14. RAM is expected mainly from Phase G (cold code in the cached PSRAM window); Phases D and F give less unless the software audio path is retired.

**Open question, not yet investigated (owner, 2026-09-23):** does the media library index (`tau-library.tdb`) or the cold image (`tau-cold.bin`) need a migration path across real Tau version updates — a schema bump, playlist entries surviving a re-sync, an old index on new firmware? Prompted by B-136 (`docs/AUDIT_TRAIL.md`), a stale-index bug in a test-build install, not a real version update, but it exposed a real coupling worth designing for deliberately. Full writeup, what's already covered vs genuinely open, and next steps: `docs/features/MEDIA_LIBRARY_0.4_SPEC.md` section 15.

### UI/UX redesign - ground-up rethink, not yet scoped (owner, 2026-09-23, B-115)

The current UI (now-playing, library, settings, playlist, diagnostics) grew incrementally across
releases 0.2-0.4, each screen solving its own immediate problem rather than being designed against
a single interaction model. The owner wants to revisit the whole UI design and rethink the UX from
the ground up, rather than keep patching individual screens one bug at a time.

**Not scoped yet** - this entry exists so the intent is on record, not to pre-commit to a shape.
When picked up, a real spec should live in its own doc (matching the project's convention: see
`docs/archive/finished/PHASE_F_SPEC.md`, `docs/features/MEDIA_LIBRARY_0.4_SPEC.md` for the template) covering at minimum:
screen inventory and navigation model, what state persists across boot vs. session, and how it
interacts with the Phase F blit engine (a redesign is the natural point to also decide the
tracker-visualization idea from `docs/features/MOD_TRACKER_SUPPORT_SPEC.md` section 5 and the parked
"per-colour text colours"/"Settings-style legacy playlist overlay" items above).

**2026-09-25 (B-232): a first real, evidence-based answer to "how it interacts with the Phase F
blit engine"** — `docs/archive/finished/PHASE_F_SPEC.md` section 15 investigates the long-reported minor UI
tearing/glitching (root cause confirmed by reading the actual video-timing RTL: no frame-synchronized
draw commit exists anywhere, only a one-row-ahead scanout *read* prefetch with zero protection for
CPU *writes*) and designs a phased UI controller (T0: expose vblank/scan-position via a CDC'd MMIO
register, the same proven technique as B7's SDRAM busy counter; T1: convert `fb_round_rect`/
`fb_round_rect_on` — used for nearly every panel and every selected list row in the whole UI — from
a ~33-transaction-per-call software loop to one `OP_RRECT` command, plus a real vblank-aware draw-
batching layer; T2: true double buffering, held since SDRAM capacity is not the blocker but RTL/
firmware-convention complexity is). Design only, nothing built.

**2026-09-25 (B-237): named and completed as `docs/features/graphics/HELIOS_SPEC.md`.** Owner named the UI controller/graphics
library **Helios** and the blit engine RTL **Talos**, asked for prior-art research before finalizing the
design, and asked whether UI should be decoupled from audio/decode via real concurrency. Research (Amiga
Copper/blitter, PS1 Ordering Tables, LVGL, u8g2, MiSTer's OSD compositing) grounded the final architecture: a
PS1-OT-style flat per-frame display list, LVGL-style per-region dirty tracking simplified for Tau's
fixed-layout UI, vblank-gated flush (B-232's T0), and — a genuinely new finding from the Amiga research —
real double buffering via base-address pointer-swap (matching Talos's existing sticky `SRC/DST_BASE`
mechanism) rather than pixel-copying, revising B-232's earlier T2 assessment. UI/audio decoupling via real
concurrency (threads or an interrupt controller, neither of which exists in this design today) was assessed
and declined: the reentrancy risk across this firmware's entire global state and the risk to the
audio-never-glitches guarantee outweigh the benefit, and the bounded vblank-flush design already prevents a
large UI paint from itself blocking audio, which was the more realistic direction of the actual risk.
`docs/archive/finished/PHASE_F_SPEC.md` section 15 is superseded by `docs/features/graphics/HELIOS_SPEC.md` as the complete proposal; nothing
built yet, phased as H0 (vblank MMIO)/H1 (Helios core + `OP_RRECT` conversion + B13's gradient bar)/H2
(double buffering, held).

**Several currently-open or currently-parked items may be superseded rather than fixed by this,
and should be re-checked against whatever the redesign produces before being independently
investigated:**
- The release-vs-diagnostic boot-restore mismatch (`docs/issues/021-boot-restore-release-vs-
  diagnostic-mismatch.md`, escalated by the B-112 audit, deliberately left parked pending this).
- The missing loading-message on an album pick (parked under the old B-082 numbering).
- Library browse-position memory (not a bug, a design question, noted in the 0.4 handoff).
- The meter/visualizer split (`docs/CURRENT_STATUS.md`, waiting on the blit engine anyway).

**Relationship to Phase F:** independent in principle (Phase F is backend rendering capability;
this is frontend interaction design), but sequencing matters - a redesign decided before the blit
engine's primitives (tickers, overlays, scaled blits) exist risks specifying UI that then has to be
reworked against what actually got built, the same trap already noted for async track loading
above. Recommend treating the blit engine's completion as a soft gate for finalizing (not
necessarily starting) this redesign's spec.

### Phase F - GPU (at the current resolution)
**Full spec, written 2026-09-22: `docs/archive/finished/PHASE_F_SPEC.md`.** It carries the feature tiers,
the M10K release plan bundled into this same build, the prior-art/licensing review, the
verification and fail-safe plan, and the parked-ideas list. Summary only here.

**Status, 2026-09-23:** Tier 1 (B1/B2/B4/B5/B6) is RTL/simulation-complete; the first real
multi-seed fit found and (mostly) fixed a genuine timing violation (B-107..B-111), and a
full audit (B-112, `docs/logs/audits/FULL_AUDIT_2026-09-23.md`) found the same bug shape recurs
elsewhere in the engine and should be fixed proactively before the next fit. Current
detail lives in `docs/archive/finished/PHASE_F_SPEC.md` sections 10/11/14 and `docs/CURRENT_STATUS.md` -
this line exists so a reader of the roadmap alone isn't left thinking Phase F is still
just a plan.

- Extend the `mp3_fb` command set. Tier 1: generalised blit (arbitrary rect, independent
  stride), colour-key transparency, **sub-pixel skew + first/last column masks** (the
  Amiga/Atari-ST barrel-shifter mechanism - this is what fixes the marquee's
  whole-character scrolling), nearest scaled blit, alpha blend (DSP multiply, with
  PSX-style shift-add fixed ratios as a cheap mode), a meter-column primitive, and the
  SDRAM busy-cycle counter. Tier 2 if it fits: CLUT blit, palette re-index for
  dim/highlight, hardware RLE source blit, hardware rounded-rect.
- **Bundled into the same build** (one Quartus slot): the MLAB migration (~7 blocks) and
  the font-ROM repack (~4 blocks). Both are functionally inert, so a timing failure
  bisects by macro rather than by rebuild - keep each behind its own macro.
- **Scaled blit needs no line buffer**: the decoded cover is already randomly addressable
  in memory, so scaling is one read per output pixel. Line buffers are a streaming-source
  problem and this source does not stream.
- Source assets from PSRAM/SDRAM through the existing arbiter; separate read and
  write paths if a DMA/GPU master is added (a shared single CPU port serialises
  copies).
- Parametrise width, height, stride and framebuffer base (section 4).
- Carry the two upstream lessons: font/burst starvation and the -1.888 ns timing
  cliff from a new pipeline path at 100 MHz.
- **Ordering constraint that drives everything after this phase:** the meters (~17 KB)
  are hot *because* they wait on this engine. Blit engine -> meters go cold -> ~29 KB
  freed -> main RAM 256 KB to 192 KB (two power-of-two arrays, address-decoded) ->
  **64 M10K blocks released**. The RAM shrink cannot come first.
**Exit:** GPU commands validated on Pocket under playback with the busy-cycle counter,
with no regression in the zero-late-underrun record.

**Parked here on purpose (owner decision 2026-09-22): async track loading.** Every track
open (`pl_open_try`, boot and every skip/library pick alike) is fully synchronous today --
SD read, decoder header parse and album art JPEG decode, all with zero `poll_input()` calls,
so the UI is unreachable for however long that takes (B-027: 2.6-15.8 s for a large cover).
The fix shape is known (the FLAC/MP3 ring buffer's `refill_pump()` issue-then-poll pattern
already does this for continuous data; the same restructure -- header read and art decode as
resumable steps ticked from the main loop, `poll_input()`/`set_input()` interleaved between
them -- would apply to track-open too), but scoping and speccing it now was judged premature:
**the blit engine and the M10K release change the equation this would be built against** --
freed M10K, cold meters, and a real GPU command set for progress UI all land first, and a
spec written against today's constraints would likely need reworking once they do. Revisit
with a full scope/spec once Phase F (or at least the blit engine step within it) has landed,
not before.

### Decision 2026-09-22: no 3D GPU
Recorded so it is not re-derived. A full-screen 16-bit Z-buffer at 400x360 is about
**281 M10K** on a device with 308 in total; 8-bit Z is about 141. Tile-based rendering is
the only feasible form (~20-25 blocks plus heavy ALM) and puts the zero-late-underrun
record at real risk. PocketQuake shows 3D *is* possible on this chip alongside real-time
audio, but it spends a dedicated external SRAM on the z-buffer, which this design does not
have free. What the ambition is actually for - visualiser eye-candy - is reachable from
**2.5D primitives on the 2D engine for ~2-4 blocks**: per-row scaled blit, rotated blit,
affine textured quad. Revisit honestly after the 192 KB shrink if still wanted.

### Phase G - cached window / BRAM return (partly delivered)
**Status 2026-09-22:** the first two steps are done and shipped in v0.4.0 - the PSRAM
instruction-fetch path and about 24 KB of cold code now run from PSRAM (`docs/archive/superseded/PHASE_G_SPEC.md`).
What remains is the third step, **returning main RAM to the M10K pool**, now specced in
`docs/archive/finished/PHASE_F_SPEC.md` section 4 with one correction to the plan as written here:

- **192 KB, not 128 KB.** `RAM_WORDS` must be a power of two (a 48 KB attempt once exploded
  the fitter into LUTs), but **two** power-of-two arrays address-decoded as one contiguous
  region (128 KB + 64 KB) keeps each array clean while landing at 192 KB. That frees
  **64 blocks** and needs only ~29 KB more headroom, against ~93 KB for a true halving -
  which is not reachable from the ~34.7 KB free today.
- **Gated on the blit engine**, because the ~29 KB comes from moving the meters (~17 KB)
  and picojpeg (~8 KB) cold, and the meters wait on Phase F.
- Measure the hot set *with* margin and write down a floor before shrinking: this trades a
  scarce resource for another one, and heap gap has repeatedly been driven to its floor.
- **Before fixing the two arrays' widths, check each against M10K's native shapes (added
  2026-09-23, KB-047)** - roughly 8Kx1, 4Kx2, 2Kx4/5, 1Kx8/9, 512x16/18, 256x32/36/40. A
  power-of-two *total size* doesn't guarantee an efficient *per-word width* - an off-native
  width wastes a fraction of every block it's built from, the same class of surprise B-100
  already hit once with the font ROM repack (synthesis-stage reports don't reveal physical
  packing, only a real fit does). Cheap to check on paper before committing to the shrink's
  exact array shapes; expensive to discover after a fit shows more blocks used than expected.

### Phase H - 720 (last)
1. Check the maximum video mode in the APF docs snapshot (`video.json`); not yet
   verified.
2. Bandwidth budget from the Phase B counter: scanout would take roughly 35-45% of
   SDRAM cycles at 800x720 against about 12% now **[EST]**. Decide 16 bpp vs 8-bit
   palette and any line-buffer/FIFO depth.
3. Apply the reserved memory map (Phase B); raise stride; extend the arbiter so
   scanout has fixed top priority; re-run contention and soak.
4. Re-validate GPU commands and the media/cover paths at the new size.
**Exit:** all earlier gates re-pass at 720; timing closes over several seeds.

## 4. Decisions to make now so later phases stay cheap
- No hardcoded 400, 360 or 512-word stride in firmware, GPU or packager; use named
  constants or registers.
- Reserve the 720 framebuffer region in the SDRAM map (Phase B) even though it is
  unused.
- Keep GPU coordinates and clipping parametric.
- Keep per-line pixel work bounded, so a 4x pixel count is a bandwidth question,
  not an algorithm rewrite.
- **MMIO: split engine state from per-command fields.** Decided 2026-09-22; full form in
  `docs/archive/finished/PHASE_F_SPEC.md` section 9. Only 0xBC-0xFC is free (17 words) and only 8 offset bits
  are decoded. Do **not** add a register per parameter, and do **not** widen the command FIFO
  word either - widening `cmd_mem` to carry a full descriptor would take it from 3 M10K to
  ~7, eating most of what the MLAB migration frees. Instead: sticky state (bases, strides,
  colour key, alpha, palette, scale) lives in flops; only op/x/y/w/h/offset ride the FIFO.
  **As built (B-103, corrected from this row's original plan): two registers, not three** -
  `R_BLT_IDX`, `R_BLT_DATA` (both auto-incrementing) - plus the existing `R_FB_GO`'s opcode
  field widened 2->3 bits, rather than a new dedicated `R_BLT_GO`. Reuse achieved the same
  "unbounded state fields for few registers" goal more cheaply than a duplicate GO register
  would have. This is the Amiga split (`BLTCON`/`BLTAFWM` persist; only the size write
  triggers). Full detail: `docs/reference/MMIO_ALLOCATION.md` 0xC0-0xC4.
- **Tau is MIT, so copyleft RTL cannot be copied in.** (An earlier version of this line
  wrongly claimed there was no LICENSE file - there is, MIT, tracked since the first commit,
  with both the previous author's and Tau's copyright lines; `NOTICE.md` and the README Credits already
  document third-party boundaries correctly.) The consequence for Phase F: the best reference
  implementations are GPLv2/GPLv3 (Minimig's Amiga blitter, PSX_MiSTer) or carry no stated
  licence at all (AtariST_MiSTer, Saturn_MiSTer - treat those as do-not-copy). Techniques are
  decades-old and safe to reimplement independently; code is not. See `docs/archive/finished/PHASE_F_SPEC.md`
  section 6.

## 5. Stop conditions
- A step that raises M10K above 308, or timing failure over all seeds: stop and
  redistribute buffers before continuing.
- Any underrun or display corruption attributable to a new client: stop, record,
  and fix before the next phase.
- A mailbox test passing while the CPU-window test fails (the A-092 pattern):
  suspect the bus adapter and registered ACK before the memory.
- Do not combine two RTL clients in one change ("do not attempt the port and the
  decoder in the same change" applies to every pairing).
