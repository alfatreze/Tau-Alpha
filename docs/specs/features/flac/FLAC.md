# FLAC on Tau Player 2

What the shipped FLAC decoder does, where its limits come from, what it costs, and how it is tested. Rewritten 2026-12-12 from the current code, the audit trail and the decisions file only (cold-author rewrite, owner decision D-T32 break-away). Facts carry a source; anything not re-checked is marked **unverified**.

Evidence words: **hardware** = a Pocket result recorded in `docs/project/AUDIT_TRAIL.md`; **host** = simulated or measured on the Mac; **estimate** = computed, not measured.

## 1. What it is

The decoder is Tau's own code, written from RFC 9639 and not from any other decoder (`fw2/cores/flac2_core.h`, header comment; D-F02 rejected reusing a third-party decoder). It is in three layers:

| Layer | File | Role |
|---|---|---|
| Core | `fw2/cores/flac2_core.h` | Pure, resumable decoder: bit reader, Rice residuals, predictors, frame header and CRCs, recovery, metadata walker, seek search. No I/O, no malloc, no globals. |
| Track driver | `fw2/cores/flac2_track_core.h` | Open, play, seek, end on top of the stream reader (`fw2/cores/stream_core.h`): ring wrap handling, stage/commit events, silent tail. |
| Firmware unit and glue | `fw2/decode/flac2_unit.c`, `fw2/decode/lpc_hw.c`, `fw2/transport/mp3play.c` (`flac_begin`, `flac_pass`) | `-Os` compilation unit, the LPC unit driver, and the transport loop that feeds the PCM ring. |

Build switches in `fw2/build.sh`: `FLAC=1` (default) compiles it (`P2_FLAC=1 P2_FLAC2=1`); `LPC=1` (default) adds the hardware LPC driver (`TAU_LPC_FW`). The inherited decoder `fw/flac.c` is no longer in the tree.

## 2. How it works

- **Resumable and atomic.** The caller gives a window of bytes; each unit of work either completes or returns "need more" having consumed nothing. Output is identical for any input chunking and any slicing of the work (proved by `sim/test_p2_flac2.py`).
- **Bounded steps.** The transport decodes up to 1,024 pairs per pump pass (about 6 ms, `F2_PASS_PAIRS` in `mp3play.c`), 64 pairs and 512 residuals per core call. Before a pass it waits for room in the PCM ring for one block plus one call.
- **Frame CRC-16 is checked** (`F2_FLAG_CRC16` is set in `flac2_unit.c`), and the header CRC-8. Audio is staged and only committed to the ring when the frame's CRC passes; a failed frame is rolled back (`aout_rollback`) and replaced by silence so the timeline stays exact (D-F01). After 8 consecutive failures the decoder gives up and the track ends with an error.
- **Recovery.** A damaged frame is found again by scanning for a header that passes CRC-8 and matches STREAMINFO and the timeline; a replayed old frame is ignored. Only a verified frame may set an unknown timeline.
- **Positions are 32-bit** (D-F03): a frame claiming a start past 2^32 samples is treated as a false sync, and a STREAMINFO total past 2^32 reads as "unknown".
- **Predictors.** Fixed and LPC, orders up to 32. A 32-bit accumulation tier is used only when a proven bound says it cannot overflow; otherwise a 64-bit tier. With the hardware LPC unit present (`tau_flac_lpc.sv`, MMIO 0x120-0x13C, `fw2/decode/lpc_hw.c`) the 64-bit tier hands reconstruction to the unit; any timeout disables the unit for the session and the core finishes the sample in software (`flac2_core.h`, `lpc_hw.c`).
- **Output.** Samples are rounded or shifted to 16 bits (24-bit: round to nearest, then clip) before they go into the ring (`mp3play.c`, `flac_pass`). There is no 24-bit output path.
- **Seek.** A SEEKTABLE point is used if the file has one (up to 1,024 bytes of table are captured, about 56 points); otherwise an interpolating search with a plausibility filter, 4,096-byte probe windows and bisection every third probe. After landing, pairs before the target are dropped so playback starts on the exact sample.
- **Open.** Skips an ID3v2 tag before `fLaC`, walks the metadata blocks, and repositions the stream instead of reading any block larger than 8,192 bytes (a cover picture).

## 3. Supported and refused

Source: `mp3play.c` (`flac_pass`, the check after `F2T_OPENED`), `flac2_track_core.h` (`f2t_open_step`).

| Property | Behaviour |
|---|---|
| Channels | 1 or 2. More than 2 is refused (counted in `flac_refused`). |
| Bit depth | Up to 24. Anything above is refused. 8, 16, 20 and 24-bit files are in the host tests. |
| Sample rate | Up to 48 kHz. Above 48 kHz is refused, unless Settings > Diagnostics > ACCEPT ALL RATES is on (Diagnostic Build): the file is then decoded but plays at 48 kHz speed, a measurement aid and not a feature. Before B-1171 every rate except 44.1 kHz drained the ring at 48 kHz; the output tick now follows the source rate (host-only, nothing played on a Pocket), which matters for FLAC at 32 kHz and below. |
| Block size | Maximum block size up to 5,120 samples (`FLAC_CH0_WORDS`). 4,096 and 4,608 are fine; 8,192 and above are refused. Fixed and variable block size are both decoded. |
| Total length | Taken from STREAMINFO. Unknown (0) or over 2^32 is handled as "unknown"; a file that ends early gets its missing tail as silence when the total is known. |
| Tempo / speed | None. A FLAC track always plays at 1.00x (`mp3play.c`: "MP3 only"). |
| Gapless | Sample-exact end from STREAMINFO; used by the timeline (B-785 reports gapless FLAC on a 1 kHz tone, hardware, owner-reported). |

## 4. Where the limits come from

- **RAM.** The 192 KB link (`fw2/platform/link.ld`: `ram` length 0x30000) shares one decoder arena between Mera (MP3) and FLAC, since only one codec is live at a time. FLAC's channel-0 buffer is 5,120 words (20 KB) from the heap; track state, 1,024 bytes of seek table, 64-pair int32 and int16 output buffers and a 1,024-byte bridge for units that straddle the ring wrap sit in the overlaid union `dv` (`mp3play.c`). The block-size limit follows directly from the 20 KB buffer. The PCM-side stream ring is 24 KB (`RING_SZ` 0x6000). A parked proposal to move FLAC's buffer to PSRAM is recorded as D-C20 (not decided, not measured on a Pocket).
- **CPU.** The cap at 48 kHz is a CPU cap: with the old software decoder, 88.2 and 96 kHz measured 150 to 180 percent of real time (`docs/specs/features/audio/CYMO_AUDIO_ENGINE.md`, section 5, from the old decoder). Whether the LPC unit moves that ceiling for the new decoder has not been measured (**unverified**).
- **SD speed.** A 24-bit stream needs about 200 KB/s, so FLAC reads 8 KB per card command (`FLAC_CHUNK`, B-780). The card's sequential read is about 736 KB/s (`docs/specs/features/flac/FLAC_DECODER_V2_REVIEW.md`, section 2, from an earlier measurement), not the bottleneck.
- **32-bit positions** (D-F03): stream reader and timeline are 32-bit.

## 5. Speed and size numbers

| Number | Value | Evidence |
|---|---|---|
| Core cost, 16-bit stereo, software only, `-Os` | about 173 / 187 cycles per channel-sample (channel 0 / 1) | host, RV32 simulator instruction counts, cycles estimated (B-776) |
| 24-bit without the unit vs with | 345 vs about 201 cycles per channel-sample | host estimate (B-776; "24-bit needs the unit") |
| Old decoder (retired) with its Rice fast path, hardest 48 kHz test file | 45 percent CPU idle, 0 FIFO stalls over 30 s; without the fast path 0 percent idle, 12 stalls | hardware, B-562 (the decoder it measures is gone; it is the gate D-F01 set for the replacement) |
| Hardware LPC unit, worst single LPC call | 11 ms in software, 5 to 6 ms with the unit | hardware, B-386 (old decoder, old player) |
| LPC unit engaged on a Pocket, no fallback timeouts | recorded | hardware, B-380 (old decoder) |
| Unit-fitted image size when first wired | `tau.rom` 121,612 B, 1,120 B spare in that configuration | host build, B-778 (stale: later builds differ; use `tools/check_heap_gap.py`) |
| `PERFORMANCE.md` quotes about 80 percent CPU for a 24-bit 44.1 kHz track | origin: the old decoder | **unverified** for the shipped decoder |

The new decoder's per-frame decode time is a Diagnostic Build counter (`MP DEC AVG`, `dec_max_cyc`, `F2 *` and `LPC *` rows on the Info page). No recorded Pocket A/B of the unit against software for the new decoder exists in the audit trail (status note in `docs/specs/features/flac/FLAC_DECODER_V2_REVIEW.md`).

## 6. What is hardware-verified

- Plays 16-bit and 24-bit FLAC (software LPC) correctly after three fixes found from Pocket reports (B-780, DEV 150 to 159): a stream-wait bug that hit only 24-bit files, a meter erase bug, and cover loading.
- DEV 166 and 167: gapless FLAC (1 kHz tone) and FLAC "all good" by the owner (B-785).
- Not verified on a Pocket: seeking in a damaged file, the non-44.1/48 kHz output tick (B-1171 is host-only), mono FLAC (no Pocket result recorded), the unit-versus-software A/B for the new decoder. Check `docs/project/CURRENT_STATUS.md` and the newest handoff before relying on any of these.

## 7. How it is tested

All host tests run under `make test-host` (recipe lines in `Makefile`; `python3 tools/run_host_tests.py` runs the same lines in parallel). Test files are in `sim/`; the independent encoder they use is `sim/flac2_enc.py`.

| Test | What it proves |
|---|---|
| `sim/test_p2_flac2.py` | bit reader and partitioned Rice residuals against an independent encoder; identical output for any chunking and slicing; refusals; mutants |
| `sim/test_p2_flac2_pred.py` | fixed and LPC predictors against exact big-integer arithmetic; the 32-bit tier bound; UBSan/ASan clean on corrupt data |
| `sim/test_p2_flac2_hdr.py` | CRC-8 and CRC-16 tables, STREAMINFO and every frame header form, against an independent RFC 9639 writer |
| `sim/test_p2_flac2_dec.py` | whole frames: every subframe type, wasted bits, stereo modes, mono, 8 to 24 bit, fixed and variable blocks; every single-bit flip detected; real files decode to the MD5 in their STREAMINFO. `make test-host` runs it with `FLAC2_DEC_N=10 FLAC2_DEC_REAL=0` (fewer cases, no large music files); the full proof is run by hand |
| `sim/test_p2_flac2_rec.py` | recovery: output always the right length, never wrong audio, gives up after 8 failures |
| `sim/test_p2_flac2_open.py` | the open walker (ID3v2, metadata blocks, seek table capture) against a Python parse |
| `sim/test_p2_flac2_seek.py` | seek search lands on the frame holding the target; end to end to the sample (`FLAC2_SEEK_REAL=0` in `make test-host`) |
| `sim/test_p2_flac2_track.py` | track driver through the real stream reader and a card model: ring wrap bridge, seeks, damage, cut-off files, dead card (`FLAC2_TRACK_QUICK=1` in `make test-host`) |
| `sim/test_flac_lpc_symmetry.py`, `sim/test_flac_lpc_model.py` | the LPC unit's arithmetic against unbounded integer arithmetic (15.7 million captured samples were used for the accumulator width, B-365) |
| `make test-rtl-flac-lpc`, `make test-rtl-flac-lpc-mutation` | the unit `src/fpga/core/tau_flac_lpc.sv` in simulation (`sim/tb_tau_flac_lpc.v`), mutants must fail |
| `make rtl-lint` | Verilator lint of `tau_flac_lpc` |

Test mutants: the C sources carry `#if BUG == n` switches (for example 40 to 43 in the track driver); each test recompiles with them and must fail. The scripts in `tools/` named `flac_ref.py`, `flac_verify.py` and `flac_make_test.py` were written for the retired decoder and are not in the test recipe (their current usefulness is **unverified**).

See also `docs/specs/features/flac/FLAC_DECODER_V2_REVIEW.md` (design audit), audit entries B-775 to B-780 and B-785, decisions D-F01 to D-F03 and D-C20 in `docs/project/DECISIONS.md`.
