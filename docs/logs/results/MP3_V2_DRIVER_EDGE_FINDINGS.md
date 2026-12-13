# MP3 decoder v2 (Mera), WP-11: driver edge findings on the current Helix driver (2026-11-26)

Work package WP-11 of `docs/features/mera/MP3_DECODER_V2_PLAN_2026-11-25.md`. The test is `sim/test_mp3_driver_edge.py` (with `sim/mp3_driver_edge_harness.c`), registered in `make test-host` after `sim/test_mp3v2_api_header.py`. **HOST-ONLY: nothing was run on a Pocket; no `fw2` source, RTL, build output, card, VM or fit was touched.** The driver is not fixed here: every wrong behaviour below is a "driver defect" the test reports as a `KNOWN DEFECT` line (counted, not a failure) with the reproducer named in the line.

**What the test is.** 271 checks, all green on today's driver (`fw2/cores/mp3_frames_core.h` over Helix, the real stream reader and a card model), each named with the contract rule (`M-nnn`) it supports. The oracle is independent of the driver: a whole-file Helix decode (`sim/mp3_decode_host.c`), a Python frame walker over the bytes, a Python parse of the Xing/LAME numbers and the trim formula, and a Python model of the acceptance rule. Streams: the WP-08 corpus (27 files) plus seeded variants built in the test (tags, junk, tails, trims, channel changes, free format, and "deep reservoir" streams whose `main_data_begin` is forced to the reservoir limit). **Red cases first:** the driver's own mutants (BUG 1 tag not skipped, 2 trim ignored, 3 frame window too small, 4 seek without warm-up, 5 landing not dropped, 7 sync trusted without the next header) are built and every one is caught; so is a one-bit change in the PCM. The six-file gapless set (`test music/Test Album`, MP3 against FLAC, lag 0 at both ends, plus five seeks each) runs when the music is present and prints `SKIP` otherwise; it was present and green for this run.

## Green on today's driver (what Mera must preserve)

| Rule | Held today |
|---|---|
| M-705 | ID3v2 skipped by a stream seek: size 0, footer (+10), extended header, unsynchronisation, v2.4 header, a 300,000-byte tag, all with whole valid frames and false sync words inside the tag; ring 24,576 and 8,199 bytes. `tag_bytes` is exact. |
| M-706 | 417 zero bytes after a tag, a second ID3v2 tag, and junk before the first frame are skipped and never decoded. |
| M-707, M-404, M-405 | Xing/Info/LAME parse and trim: PCM equals the whole-file decode cut at S, P for typical, delay 0, delay beyond a frame, padding exactly 529, and the refusals (padding 528, delay + padding beyond the stream, both zero); `pairs_total == pairs_out == P`; tag with fewer frames than the file ends where the tag says; with more frames than the file holds ends cleanly. Six real files: trimmed length equals the FLAC's, aligned at lag 0. |
| M-403 | frame-count invariant: frames decoded equals frames found by walking the bytes on all 21 decodable corpus streams, pairs = frames x spf (or P), PCM length matches, PCM equals the whole-file Helix decode. |
| M-408 | VBRI file untrimmed, (frames + 1) x spf pairs; the Xing and VBRI frames decode to exact silence (answers plan unknown U11 for these frames: Helix emits exact zeros because their side information is zero). |
| M-709 | ID3v1, TAG+ with ID3v1, APEv2, APEv2 with ID3v1 and 300 zero bytes after the last frame, with no tag frame, with Info/LAME and with Xing only: never audio, output equals the tailless decode. |
| M-712 | free-format frames are skipped as junk (0 frames, clean EOF). |
| M-601, M-604 | seek to every frame of every decodable corpus stream with the driver's pre-roll (5) is bit-exact against the continuous decode; the real files likewise at five targets. |
| M-702 | frames of the maximum size (1441 bytes, 32 kHz 320 kb/s padded) are all found. |

## Known driver defects (the test prints each; fixing them is not part of WP-11)

| Id | Rule | Defect | Reproducer |
|---|---|---|---|
| DEF-1 | M-704 | MPEG-2.5 is not decoded (Helix's sync is 12 bits): no frame of an 8/11.025/12 kHz stream is found, status EOF, 0 pairs. | the six `*_m25_*` streams of `tools/mp3_v2/corpus` |
| DEF-2 | disc. 12 | Untrimmed Xing/Info file: `pairs_total` = frames x spf leaves out the tag frame whose spf pairs of silence the driver outputs (P3 expects spf fewer). | `corpus/container_xing.l3` (5760 against 6912) |
| DEF-3 | M-708 | VBRI frame not recognised: decoded as audio, frame count unread (`xing=0`, `pairs_total=0`). | `corpus/container_vbri.l3` |
| DEF-4 | M-709 | A tail of 400 bytes or more after the last frame (long APEv2, cover, padding) makes `mp3d_confirm` reject the LAST frame; Helix decodes it. Losses by tail size: 132 B 0, 399 B 0, 400 B 1, 1032 B 1, 5032 B 1 frames. For a trimmed file the last frame still holds music. | random_m1_44k_joint frames + 368 zero bytes + a 32-byte APETAGEX footer |
| DEF-5 | disc. 12 | An Info/LAME file the trim refuses (padding < 529) is untrimmed and `pairs_total` is spf short, as DEF-2. | Info(delay 576, padding 528) + 8 frames |
| DEF-6 | M-712 | Free format rejected by `mp3d_confirm` before Helix (which could decode it): 0 pairs against 6,912. Kept in release 1 by decision. | corpus frames with bitrate index 0 patched in |
| DEF-7 | M-904, M-311 | Channel count latched from the first frame: stereo frames after mono frames are delivered as mono blocks (36,864 bytes against 55,296). | random_m1_44k_mono frames then random_m1_44k_joint frames |
| DEF-8 | M-904 | Sample rate latched (`rate` stays 44,100 after a 48 kHz change); and the frame before the change is rejected by the confirmation (15 of 16 frames). | random_m1_44k_joint then random_m1_48k_joint frames |
| DEF-9 | M-713 | The channel count is latched from the first DECODED frame, which is the Info frame: an Info frame flagged mono in front of stereo audio makes the whole file mono. | Info(mode mono) + random_m1_44k_joint frames |
| DEF-10 | M-601, M-604 | With the fixed `MP3D_WARM` = 5 a seek into a deep reservoir is not exact (the target frame errors with a main-data underflow and its pairs are missing). | `deep_stream()` in the test, seek to pair 30 x spf + 300 |
| DEF-11 | M-407 | A damaged frame header costs TWO frames: the confirmation of the frame BEFORE it reads the damaged header as "no next frame" and rejects it too. Helix without confirmation loses one. | random_m1_44k_joint with the sync byte of frame 2 (or 5) set to 0 |
| DEF-12 | M-711 | Junk between two frames costs the frame BEFORE the junk (even one byte). Junk at the start of the file costs nothing. | random_m1_44k_joint frames with one 0x00 byte before frame 3 |

DEF-4, DEF-11 and DEF-12 (and the frame lost at a rate change in DEF-8) have one cause: a frame is accepted only when a header follows it where it ends, or fewer than 400 bytes follow at the end of the file. A false sync within the last frame length of the file is accepted by that end rule and, when the frame cannot fit, ends the file early; whole-file Helix does the same there, so the test records it as parity (M-308), not as a defect.

## Where the contract is wrong or imprecise (CONTRACT NOTE lines)

- **CN-1, M-407.** "A frame lost to resync shifts every later position by spf in both decoders": the current driver shifts by 2 x spf per damaged header (DEF-11).
- **CN-2, M-602 and the table in section 6.** `ceil(R/p) + 1` is exact for MPEG-1 (measured 9, 10, 8 frames for 44.1 kHz stereo 32 kb/s, 48 kHz stereo 32 kb/s, 44.1 kHz mono 32 kb/s) but ONE FRAME SHORT for LSF (one granule per frame): the first 15 of 18 slots of the target frame also depend on the IMDCT of the frame before the previous one. Measured 11 for 22.05 kHz stereo 16 kb/s (formula 10) and 22 for 22.05 kHz mono 8 kb/s (formula 21; above the cap of 16, so M-603 applies). LSF needs `ceil(R/p) + 2`.
- **CN-3, M-709 and M-711.** "Output length equals Helix's" and "resync within the same byte count as Helix" hold only while a header follows each frame or the file ends within 400 bytes (DEF-4, DEF-11, DEF-12).
- Confirmed from the contract's own section 11: item 12 (untrimmed Xing, DEF-2) and item 14 (VBRI, DEF-3) reproduce; item 11 (channel latch) reproduces and is worse than stated, because the Info frame itself can set it (DEF-9); item 4 (free format) reproduces.

## Expected differences (v2 deliberately differs, not defects of the contract)

- **DIFF-1, M-604 / O2.** Streams that need more pre-roll than `MP3D_WARM` = 5 (measured minimum): 44.1 kHz stereo 32 kb/s 9, 48 kHz stereo 32 kb/s 10, 44.1 kHz mono 32 kb/s 8, 22.05 kHz stereo 16 kb/s 11, 22.05 kHz mono 8 kb/s 22 (capped at 16 by M-603). None of the 19 decodable corpus streams with at least 6 frames needs more than 5 (their `main_data_begin` is at most 163); the six real files and the corpus seek exactly with 5.
- **DIFF-2, M-807.** Helix counts warm-up underflow after a seek as errors (8 errors on a clean 32 kb/s stream after a seek); v2 counts only CONCEALED + DROPPED. A clean file decoded continuously has 0 errors today.
- **DIFF-3, M-406 / M-603.** At the cap the driver's seek delivers fewer pairs than the track holds from the target (3,456 of 5,460 for the 8 kb/s LSF mono stream): refused frames leave a hole. v2's WARMUP frames keep the position.

## Not covered

Free-format decode (Helix could), Layer I/II, bad-CRC and corrupt frames (WP-21), a gapless join between files, and the library's unsynchronised ID3v2.4 tags (the synthetic unsynchronised tag covers the rule). The six-file check needs the owner's test music and `afconvert`; the rest runs from the repository alone.
