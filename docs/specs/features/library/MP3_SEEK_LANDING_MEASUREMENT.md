# MP3 seek landing: measurement and recommendation

Status: measured on the host 2026-12-17 (B-1337). **Option A is implemented for chapters (B-1341, owner request 2026-12-17): `tools/mp3_landing.py` gates ID3 chapters on MP3 files.** MP3 cue tracks stay off (`CUE_MP3 = False`, B-1342): the first version of the gate switched them on, but the firmware's `cue_open` still refuses an MP3 cue track, so they were listed and could not play; enabling them needs the transport stage for MP3 cue segments. The measurement itself changed nothing in the firmware or the builder, and nothing was run on a Pocket; the gate is builder-only (no firmware or index change). Gate check against the real `mp3d_plan_seek`: 12 synthetic classes and the owner's 59 test MP3 files: it passed 11 of 11 files that land exactly and refused 48 of 48 that land off (no false pass, no false refusal).

## 1. The question

`mp3d_plan_seek()` in `fw2/cores/mp3_frames_core.h` turns a target (a cue or a chapter start) into a restart byte and a frame index. After the restart the driver sets `frame_idx` to the PLANNED index and drops the pairs below `skip_before`; if the byte really holds another frame, the audible landing is wrong by `(real frame - planned frame) * samples_per_frame`, and nothing in the firmware knows. For a cue start or a chapter start that error IS the audible boundary. Three estimators exist:

| Case | How the byte is chosen | Exact when |
|---|---|---|
| Xing with a TOC (VBR) | the TOC entry for `floor(100 * frame / frames)` percent (8-bit values, 1/256 of the stream) | never exactly: 1% steps of the file's frames plus 1/256 byte quantisation |
| Info frame (CBR) | `frame * span / (frames + 1)`, half a frame early | the file is really CBR |
| no tag at all | `frame * spf * kbps * 125 / rate` from the FIRST frame's bitrate, half a frame early | the file is really CBR |

The same flaw sits in the builder: a no-tag file's length is guessed from the first frame (`mp3_seconds` in `tools/tau_library.py`), which is what dropped the chapters of `CUE H2` in B-1333.

## 2. Method

* **The real plan.** `sim/p2_mp3_seek_harness.c` is compiled from the REAL `fw2/cores/mp3_frames_core.h` over the real Mera decoder, driven through the real stream reader. It decodes a file up to its first block (so the driver's own state is filled in by the driver: Xing/Info fields, TOC, first frame's bitrate, per-file pre-roll, gapless trim), then calls the real `mp3d_plan_seek` for every target. No Python re-implementation of the plan is measured.
* **The landing.** From the planned byte the harness runs the driver's own sync search (`mp3d_find_sync` + `mp3d_confirm`; a refused candidate is skipped one byte, as `mp3d_step` does) and reports the byte of the first frame accepted. (This is the same code path as the driver's, run on the in-memory file; the real driver loop was not stepped after the seek.)
* **The ground truth.** `tools/measure_mp3_seek.py` walks the file in Python (ID3v2 and its footer skipped, ID3v1 ignored, MPEG-1/2/2.5 layer III, padding bit, frames confirmed by the next header) and has the exact byte offset and index of every frame. The Info/Xing frame is frame 0, as the driver counts it.
* **The error** is `index of the frame really landed on - planned index`, in frames and in ms (`frames * samples_per_frame / rate`). Positive = the audio that plays is LATER than the target says. A target whose planned byte is past the last frame finds no frame at all (the driver would hit the end of the file at once): it is counted in its own column, not in the error columns.
* **Targets.** 400 random pair positions per file (seeded), and every chapter start of the CUE H1/H2/H3 books.
* **Files.** Synthetic ones made with lame (noise, chords and silence alternate, so a VBR encoder's bitrate swings far more than in music: the VBR numbers are a worst case) and the owner's own test music, plus a copy of every real file with its tag frame cut out. Generated files stay under `work/` (untracked).

Run it: `python3 tools/measure_mp3_seek.py classes` (synthetic, about 1 minute with the 1-hour files), `... real "<music folder>"`, `... albums --media work/cue_test_media`, `... file X.mp3`. Host test: `sim/test_mp3_seek_measure.py`.

## 3. Numbers

### 3.1 Synthetic classes (5 minutes each, 15 and 60 minutes for the long ones)

| file | class | length | max frames | max ms | p99 ms | mean ms (signed) | within 1 frame | plan points past the end | builder length error |
|---|---|---|---|---|---|---|---|---|---|
| cbr128_info | Info, CBR | 5.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| cbr128_notag | no tag, CBR | 5.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| cbr320_notag | no tag, CBR | 5.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| vbr_xing_toc | Xing+TOC, VBR | 5.0 min | 126 | 3291 | 3291 | -771 | 3% | 0% | -0 s |
| vbr_notag | no tag, VBR | 5.0 min | 8060 | 210547 | 210081 | +113371 | 0% | 69% | -211 s |
| vbr_notag_silent_start | no tag, VBR | 5.0 min | 7991 | 208744 | 207076 | -104207 | 4% | 0% | +704 s |
| abr96_xing | Xing+TOC, VBR | 5.0 min | 63 | 2268 | 1944 | -238 | 7% | 0% | -0 s |
| abr96_notag | no tag, VBR | 5.0 min | 4443 | 159948 | 158541 | +80203 | 0% | 54% | -162 s |
| mono_lsf_cbr32_info | no tag, CBR | 5.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| mono_lsf_cbr32_notag | no tag, CBR | 5.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| mono_lsf_vbr_xing | Xing+TOC, VBR | 5.0 min | 121 | 3161 | 2928 | -847 | 3% | 0% | -0 s |
| mono_lsf_vbr_notag | no tag, VBR | 5.0 min | 8565 | 223739 | 217981 | +117192 | 1% | 76% | -226 s |
| mpeg25_cbr16_info | no tag, CBR | 5.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| cover500k_cbr128_info | Info, CBR | 5.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| cover500k_vbr_notag | no tag, VBR | 5.0 min | 8060 | 210547 | 210081 | +113371 | 0% | 69% | -211 s |
| long15_cbr128_info | Info, CBR | 15.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| long15_vbr_xing_toc | Xing+TOC, VBR | 15.0 min | 349 | 9117 | 7875 | -1423 | 3% | 0% | -0 s |
| long15_vbr_notag | no tag, VBR | 15.0 min | 24029 | 627696 | 618416 | +295289 | 0% | 71% | -633 s |
| long15_abr96_notag | no tag, VBR | 15.0 min | 13174 | 474264 | 468387 | +235709 | 0% | 55% | -477 s |
| long60_cbr128_info | Info, CBR | 60.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
| long60_vbr_xing_toc | Xing+TOC, VBR | 60.0 min | 1034 | 27011 | 27011 | -1992 | 1% | 0% | -0 s |
| long60_vbr_notag | no tag, VBR | 60.0 min | 95106 | 2484402 | 2472129 | +1193867 | 0% | 71% | -2533 s |
| long60_cbr128_notag | no tag, CBR | 60.0 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |

"max frames" is the largest `|real - planned|` over the targets that landed; one frame is 26 ms (MPEG-1 44.1 kHz: 1152 samples; the LSF files have 576 samples at half the rate: also 26 ms). "Plan points past the end" is the share of targets whose byte lies beyond the last frame. Low-rate CBR files (32 kb/s mono and below) carry no Info frame at all (lame writes none: the frame is too small), so they fall in the no-tag CBR row, which is exact.

### 3.2 Real files (the owner's test music folder: 59 MP3 files, each tagged one also with its tag frame cut out; summary by class)

| class | files | median of the worst landing error | worst of all | worst error / file length (median, max) | builder length error (median, worst) |
|---|---|---|---|---|---|
| Info, CBR | 10 | 0.0 s | 0.0 s | 0.00%, 0.00% | 1 s, 1 s |
| Xing+TOC, VBR | 48 | 1.2 s | 2.0 s | 0.48%, 1.56% | 1 s, 1 s |
| no tag, CBR | 11 | 0.0 s | 0.0 s | 0.00%, 0.00% | 1 s, 1 s |
| no tag, VBR | 48 | 72.8 s | 322.5 s | 32.74%, 87.39% | 101 s, 2615 s |

(Error columns count only the targets that landed; the no-tag VBR files additionally have targets planned past the end of the file, see 3.1.)

### 3.3 The test albums (CUE H1/H2/H3, 14.5 minutes, 12 chapters)

| file | class | length | max frames | max ms | p99 ms | mean ms (signed) | within 1 frame | plan points past the end | builder length error |
|---|---|---|---|---|---|---|---|---|---|
| CUE H1 Book Info Header | Info, CBR | 14.5 min | 0 | 0 | 0 | +0 | 100% | 0% | -0 s |
    chapter start errors (ms): +0, +0, +0, +0, +0, +0, +0, +0, +0, +0, +0, +0
| CUE H2 Book VBR No Xing | no tag, VBR | 14.5 min | 20528 | 536242 | 529771 | +249652 | 33% | 75% | -707 s |
    chapter start errors (ms): +0, +212715, +536242   [9 planned past the end of the file]
| CUE H3 Book ABR No Xing | no tag, VBR | 14.5 min | 3170 | 82808 | 82163 | +44489 | 9% | 8% | -86 s |
    chapter start errors (ms): +0, +7863, +18756, +27429, +40934, +47256, +56111, +63164, +68702, +76356, +82808   [1 planned past the end of the file]

## 4. What the numbers mean

* **CBR is exact, with or without a tag.** Every CBR file measured (Info or no tag, 16 to 320 kb/s, MPEG-1, LSF and 2.5, mono and stereo, with a 500 KB cover, 15 and 60 minutes) lands on the planned frame for every target: error 0. (CBR files with lame's padding bit are covered: the estimate uses the exact fraction.)
* **VBR with a Xing TOC is not exact and the error grows with the file.** On real music files the worst landing error of a file is a median of 1.2 s and at most 2.0 s on 3 to 6 minute tracks (0.5% of the length typically, 1.6% worst); on the synthetic 60-minute VBR book it is 27 s. On a one-hour book expect 15 to 30 s, signed (it can be early or late).
* **A file without a tag and a variable bitrate is unusable.** The estimate assumes the first frame's bitrate for the whole file: errors of tens of percent of the file (a median of 73 s on 4-minute tracks, 2,480 s on the one-hour file), and most targets in the second half of a long file point past the end of the file. The builder's length guess is just as wrong (median 101 s, worst 2,615 s too long on real files; 2,533 s too short on the one-hour synthetic file).
* **ABR without a tag** behaves like VBR without a tag (it is a variable bitrate).
* A cue start or a chapter start needs better than a frame or two (a gapless boundary): only the CBR rows pass. A loose bar of one second would still fail every VBR audiobook longer than about three minutes.

**Current exposure (not only for MP3 cue).** Chapters are NOT held back today (only `CUE_MP3` is). A VBR or ABR book with ID3 chapters that the builder accepts (e.g. `CUE H3`: ABR without a table) plays each chapter start up to 83 s off on a 14.5-minute file, with no warning anywhere; `CUE H2` was only refused because its length guess happened to be too short. Whatever is decided for cue should be decided for chapters at the same time.

## 5. Options

Tolerance used below: a mark must land within 1 frame (26 ms) of its start for the library to offer it.

### A. Enable MP3 cue and chapters only for files that measure within the tolerance; refuse the rest with a build warning

* **How the builder knows.** Per file, a header walk (the code of `walk()` here moves into `tools/`): enable when every frame has the same bitrate (a true CBR file: Info or no tag, the estimate then lands exactly) and refuse a file with a Xing TOC and a variable bitrate, an ABR/VBR file without a tag, or anything whose frames are not all one bitrate. Stronger and still cheap: for every mark, apply a Python copy of `mp3d_plan_seek`, check where the sync search lands against the walk, and enable only when all marks land within 1 frame (a test compares the Python copy with the real harness on random files, so drift is caught).
* **Cost.** Builder only: no firmware change, no index change, no Pocket risk. One extra read pass over each MP3 that has a mark (a 1-hour book is about 60 MB: seconds). Warnings like `landing check: VBR file, chapter 5 would start 18.2 s late; chapters not used`.
* **Risk.** VBR books (a common audiobook format) get no chapters and no cue; they stay plain. A file the walk calls CBR but whose encoder inserts junk between frames could still land off (the per-mark check catches it).
* Passes: CBR with an Info frame; CBR with no tag. Fails: VBR with a Xing TOC; VBR/ABR without a tag.

### B. Builder-supplied exact landing hints (design only, not implemented)

The PC knows the exact byte and frame index of every frame, so it stores the restart point per mark and the firmware uses it instead of the estimate.

* **Index.** The marks section (`TMRK`, `docs/specs/features/library/CUE_CHAPTERS_SCOPE.md` 5.1) has the header `{magic u32, sv u16 = 1, rs u16 = 8, nm u32, nc u32}` then `nm` mark records (one per track id) then `nc` chapter records, 8 bytes each. Proposal: `sv = 2` appends `nm + nc` hint records of 8 bytes after the chapters, same order: `{byte_off u32, frame_idx u32}`, `0xFFFFFFFF` in `byte_off` = no hint (FLAC tracks, plain tracks). The hint is the restart point the driver would have planned, chosen by the PC: the exact byte of frame `f - P` and that index, `P` = the pre-roll (the PC applies the firmware's `mp3v2_preroll_frames` rule from MP3_V2_CONTRACT.md section 6, plus 2 frames of margin; the firmware's `skip_before` still trims to the exact target pair).
* **Size.** 8 B per mark: at the caps (16,384 tracks and 16,384 chapters) 256 KiB worst case (6% of the 4 MiB index limit; marks + chapters are 256 KiB today); a typical book with 12 to 60 chapters adds under 0.5 KB. A sparse form (hints only for MP3 marks) is possible but needs a lookup; the dense array keeps the loader trivial.
* **Compatibility.** The builder writes `sv = 2` only when at least one hint exists, so every library without MP3 marks stays `sv = 1` (the current marks section) and loads on every firmware that has stage 1. A loader that does not know `sv = 2` rejects it (the reference loader `tau_library.parse` does: `marks section header`): the same behaviour as any new index version, acceptable because marks v2 has only shipped in DEV cores.
* **Firmware.** New `mp3d_plan_seek_hint(d, target, hint, out)`: if the hint is present and `hint.frame_idx * spf <= abs` and `abs/spf - hint.frame_idx <= 64`, plan `{hint.byte_off, hint.frame_idx, abs}`, else the estimate as today. The mark lookup is in the transport's `MPA_PLAY_MARK` path (`fw2/transport/cue_glue.c`), which already holds the mark; one more `u32` pair travels with the request. About 40 lines resident (hot path) and the loader's section check: the heap gap had 96 B of headroom at diag0 after stage 5 (18,016 vs 18,112 baseline), so the new code goes to the cold image or something else leaves. A stale hint (file replaced after the build) is detected by the sync search: the landing byte must equal `hint.byte_off`; a skip means the hint is wrong, the driver replans with the estimate and counts it (see 7).
* **Cost.** Builder: the walk (here), the hint computation and a test against the C harness; index spec, loader, firmware, host tests with mutants (a firmware change: full `make test-host`, heap gap, a fit-free build); a Pocket test. Several times the work of A (builder, index spec, loader, firmware, mutants, a Pocket round).
* **Risk.** The pre-roll rule is replicated on the PC (mitigated by taking the larger of the two and a margin, and by the harness test); a hint is only as good as the index is fresh (every other index field has the same property). Plain seeking and scrubbing in a VBR file stay imprecise by design: only marks become exact.
* Passes: everything, VBR with or without a tag included.

### C. Require CBR, or convert on the PC

Re-encoding the owner's files to CBR (or remuxing VBR to CBR) on the PC changes the audio files (lossy re-encode: a generation loss) or writes duplicates; it breaks the read-only rule of the library tools and the owner's tags and gapless data. It is A's pass set reached the expensive way. Not recommended; offering the owner the (existing) option of re-encoding their own books to CBR in their own tools is just A with a documented way to get CBR.

## 6. Recommendation

**A now, B when the owner wants VBR audiobooks to have chapters; not C.**

1. Ship A first (builder only, no firmware change, no index change): `CUE_MP3` can be switched to True for files that pass, and chapters get the same gate, which also closes the silent exposure of section 4. CBR is the dominant case for the files that matter (many audiobook rips are CBR, 64 kb/s speech being typical; the owner's CBR files measured exact at 16 to 320 kb/s, mono and stereo, LSF and MPEG-1), and the failure mode of A is "no chapters, a warning", never a wrong boundary.
2. Do B only if a VBR book matters in practice: it makes every class exact, but costs an index version, firmware, tests and a Pocket round. A's per-mark check and B share the walk and the Python plan copy, so A is not throwaway work.
3. The per-mark landing check of A needs a Python copy of the plan; the host test must compare it with `sim/p2_mp3_seek_harness.c` over the synthetic classes (the harness exists now).

## 7. Pocket measurement procedure

See `docs/specs/features/library/CUE_POCKET_TEST_PLAN.md`, section 6. In short: play the chapters of `CUE H1` (CBR, expect 0), `CUE H3` (ABR, expect up to about 80 s) and, through plain seeks, `CUE H2` (VBR, no chapters); record the Pocket's audio output (the owner's loopback recorder); read the landing from the beep and tick layout of each chapter.

**Counters that exist** (Diagnostic Build, `fw2/diagnostics/info_counters.c`): `MP SEEKS` (seeks done), `MP SEEK FAIL`, `MP SEEK IGN`, `MP SEEK TO` (the last target in pairs), `MP SEEK WAIT`. They say that a seek happened, not where it landed.

**One more DIAG-only counter would measure the landing without a recorder (design only).** For a file with a frame count (Info or Xing), the driver counts every frame it decodes from the landing on (`frame_idx`, labelled with the planned index). At the end of the file `frame_idx` should equal `xing_frames + 1`; after a seek that landed on another frame than planned it differs by exactly the landing error. A signed counter `MP SEEK END DELTA` = `frame_idx_at_eof - (xing_frames + 1)` of the last track that ended after a seek, plus `MP SEEK HINT MISS` (for B). It costs about 12 bytes of code in the end-of-file path and one `int32`. Registration rules (`docs/project/PROJECT_RULES.md` rule 5): a row in `fw2/diagnostics/info_counters.c` inside `#if P2_DIAG`, listed in `fw2/diag_features.json` `counter_rows_left_out_when_off` (checked by `sim/test_p2_diag_split.py`), never a bare `#if`. It needs the whole remaining file to play after the seek (a 3-5 minute test file, not the one-hour book): the owner seeks into a track, lets it finish and reads the delta. It would work on a VBR file with an Xing frame count (TOC error shows up as a delta in frames) but not on a no-tag file (no count to compare with).

## 8. What was not run

No Pocket (the planned seek was never run on the device; the landing is the driver's sync code run on the host, not the device's decoder after the restart); no pre-roll or audio comparison after the landing (the error here is the frame index, the quantity the firmware cannot know); no change to the firmware, the builder or `CUE_MP3`; option B is a design only.

## 9. Option 3, built: the seek table in the library index (B-1383, 2026-12-20; owner decision D-C23)

The owner chose a coarse seek table written by the library builder (no change to the MP3 files). Format, loader codes and the firmware plan: `MEDIA_LIBRARY_0.4_SPEC.md` section 18. Evidence: **HOST SIM** (the real `mp3d_plan_seek` and `mp3d_step` over the Mera harness, `tools/measure_mp3_seek.py ... --table both`; no Pocket). Worst landing error of a file over 300 random targets, without then with the table (the same files as sections 3.1 to 3.3):

| file | without the table | with the table |
|---|---|---|
| vbr_xing_toc, 5 min | 3,291 ms | 0 |
| abr96_xing, 5 min | 2,268 ms | 0 |
| mono_lsf_vbr_xing, 5 min | 3,161 ms | 0 |
| long15_vbr_xing_toc | 9,117 ms | 0 |
| long60_vbr_xing_toc | 27,011 ms | 0 |
| vbr_notag, 5 min | 209,450 ms (70% of targets past the end) | 0 |
| long60_vbr_notag | 2,484,402 ms | 0 |
| every CBR file (Info or no tag, 16 to 320 kb/s, 5 to 60 min) | 0 | 0 (no table written, the plan is unchanged) |
| CUE H2 (VBR, no tag) chapter starts | +212,715 and +536,242 ms, 9 past the end | all 12 exact |
| CUE H3 (ABR, no tag) chapter starts | up to +82,808 ms | all 12 exact |

The owner's 59 test files (48 variable, 11 + 20 constant, each tagged one also with its tag cut out): Xing+TOC VBR worst error 2.0 s (median 1.2 s) becomes 0; no-tag VBR worst 322.5 s (median 72.8 s) becomes 0; the builder's length error of a no-tag VBR file (median 101 s, worst 2,615 s) becomes 1 s, because the builder now writes the true length for such a file. The whole index of that folder is 36 KB; its seek table is 22.4 KB for 48 files and 3.0 hours (7.2 KB per hour including the directory).

What the sections above predicted and what happened: the error is removed entirely because the table holds real frames, not estimates; the cost is a header walk of at most one step (4 s of stream) after the restart, with no decoding (checked: the number of decoded frames after a seek is the pre-roll plus the block asked for, whatever the distance to the table entry). At an 8 s step the result is still exact. The decoder output after a table seek equals the whole-file decode from the target sample for sample (real driver, four VBR classes, eleven targets each). Mutants of the plan and the walk are caught (`sim/mutants/mp3_frames_core_h.mut` 8 to 12).

Consequence for D-C21.3: a variable-bitrate MP3 that has a table now passes the landing gate, so ID3 chapters and MP3 cue tracks are offered on it (`tools/tau_library.py`, `landing()`); the gate still refuses a file with no table (one shorter than a step, or one built with `SEEK_TABLES = False`). Per-mark hints (D-C22) stay parked and are not needed.

Not run: a Pocket (the device's decoder after a table seek, the SD read of the header walk, the load time of an index with a larger seek section); a library with thousands of variable files (the budget widens the step, tested on synthetic tables only); FLAC (exact already).

