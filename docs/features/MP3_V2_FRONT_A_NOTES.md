# MP3 decoder v2, front end A (WP-13): notes, provenance record and findings (2026-11-26)

Code: `fw2/decode/mp3v2/front_a.c` and `front_a.h` (the handoff structs are defined and documented in the header). Test: `sim/test_mp3v2_front_a.py` with the C harness `sim/mp3v2_front_a_harness.c`. Evidence: HOST-ONLY. Not included by any firmware build.

## Adapted functions (for the WP-24 provenance close-out)
minimp3 is CC0 1.0 (pinned in `third_party/minimp3/`). The code below was written new in integer form with the structure and field handling of the named upstream function; nothing is a verbatim copy. Helix and GPL code were not read.

| Our function | minimp3 function(s) | What changed |
|---|---|---|
| `mp3v2_bs_init`, `mp3v2_bs_get` | `bs_init`, `get_bits` | bit offsets as uint32, byte-wise loop with a sticky error flag instead of returning 0 silently; added `peek` and `skip` |
| `mp3v2_hdr_parse`, `mp3v2_hdr_same_stream`, `mp3v2_fa_rate_idx` | `hdr_valid`, `hdr_compare`, `hdr_bitrate_kbps`, `hdr_sample_rate_hz`, `hdr_frame_samples`, `hdr_frame_bytes`, `hdr_padding` | Layer III only; bitrate and rate from the WP-09 tables; status codes of the contract; frame length by the contract's formula; free format and Layer I/II are UNSUPPORTED instead of accepted |
| `mp3v2_fa_read_side_info` | `L3_read_side_info` | fills the standard's fields (`mp3v2_side_info_t`) instead of minimp3's `L3_gr_info_t`; the band-table selection moved to `mp3v2_fa_plan_granule`; the scfsi bits are read as four flags per channel (minimp3 keeps them in a shifted word) |
| `mp3v2_fa_plan_granule` | the region logic of `L3_read_side_info` and `L3_huffman` | regions as line boundaries, clamped, instead of band counters walked inside the Huffman loop |
| `mp3v2_fa_read_scalefactors` | `L3_read_scalefactors`, the first half of `L3_decode_scalefactors` | tables from WP-09; LSF decomposition kept; intensity marker moved into a separate `ist[]`; scfsi applied only to long granule 1 |
| `mp3v2_fa_bands` | the second half of `L3_decode_scalefactors`, `L3_ldexp_q2` | the float gain (`L3_ldexp_q2`) is replaced by the integer quarter-step exponent e4; the per-band pre-gain is left to WP-14 |
| `mp3v2_fa_main_data_assemble`, `_commit`, `_restart` | `L3_restore_reservoir`, `L3_save_reservoir` | the reservoir keeps the last min(total, cap) bytes (contract M-304/M-307: bytes received since the restart) instead of the bytes after the consumed position; WARMUP rule; overflow guard |

## Unaligned-access audit (plan 3A table row 10, review R3)
- **Upstream** [READ, minimp3.h]: `get_bits` loads single bytes; `L3_huffman` builds its 32-bit cache from four single-byte loads (`bs_next_ptr[0]*256u + ...`); the header macros index bytes; the reservoir uses `memcpy`/`memmove` on `uint8_t`. No 16/32-bit load from stream data. The float and table arrays are statically aligned. So the upstream bit code has no unaligned-access trap on rv32; the decoder's own PCM and state words are aligned struct members.
- **front_a.c**: every stream load is one `uint8_t` load; no cast to a wider pointer type is formed. Checked three ways: the static audit in the test (regex over the comment-stripped source, self-tested), UBSan with the alignment check on, and the harness copies every input to an odd address (`malloc + 1`). A behaviour-neutral mutant that adds a 16-bit load is caught.
- WP-14's Huffman cache must keep the same rule (build it from bytes, or from `mp3v2_bs_peek`).

## Findings against the contract and the formats document
1. **M-306 lists "region counts past 576" as a side-information concealment reason.** They are legal: `region0_count + region1_count + 2` can reach 24 band entries against 22 table entries (LAME-style streams), and the standard's reading is "region ends at the table end, line 576"; minimp3 decodes them. Front end A clamps and sets `MP3V2_FA_GR_REGION_CLAMPED`; the policy (never conceal) is left to WP-18. Recommend deleting that clause from M-306.
2. **M-309 versus M-704 for MPEG-2.5 with `MP3V2_MPEG25 0`.** M-309 says a compiled-out version is UNSUPPORTED at the header; M-704 says the sync is 12 bits as in Helix. With a 12-bit sync an MPEG-2.5 header has no sync, so it is SYNC_BAD. Implemented as M-704 (SYNC_BAD); a `MP3V2_LSF 0` build gives UNSUPPORTED for MPEG-2. Tested exhaustively in all three builds.
3. **M-701 "exhaustive over all 2^20 values of header bytes 1-3"**: with the three sync bits fixed that is 2^21 values (5 free bits in byte 1); the test covers 2^21 in each of three builds. Layer code 0 (reserved) is SYNC_BAD, layer I/II and free format are UNSUPPORTED, checked in that order.
4. **`mp3v2_state_t.res_bytes` comment says "valid reservoir bytes at the end of main_data".** The implementation keeps them at the START of `main_data[]` (reservoir, then the payload appended after it) so the granule bit offsets are plain offsets into the buffer; the header comment is loose, not the size.
5. **MPEG-2.5 8 kHz mixed blocks.** The WP-09 mixed row for 8 kHz (taken from minimp3) has 6 "long" entries that cover 48 lines, while `n_long_sb` is 4 subbands (72 lines) in `spectrum.h`; every other row's long entries cover exactly 36 lines = 2 subbands. The corpus has no mixed block at 8 kHz (stated WP-08 limit). WP-15 must not rely on the width row for the long part at 8 kHz; the geometry here simply mirrors the row (as the oracle does). Not a front-end A defect; flagged for the reorder stage.
6. **minimp3 reads the private bits as scfsi for granule 0** (its shifted scfsi word); a stream with nonzero private bits would decode differently from the standard. Front end A follows the standard (granule 0 never reuses). The corpus uses private bits 0 (WP-08 states it), so the oracle comparison cannot show the difference.
7. minimp3 clears scfsi for a short block with a mask that also clears the next channel's bits (`scfsi &= 0x0F0F`). Front end A ignores scfsi only for the granule's own short block. Corpus streams never set scfsi next to short blocks.

## Not done in WP-13
Huffman, requantisation, stereo, reorder (WP-14/15); `mp3v2_preroll_frames` (WP-18); the instruction bound (WP-21); rv32 compile (no riscv gcc on this host; the code uses only 32-bit integer operations, one `uint32 / uint32` in the frame-length formula and small-modulus divisions in the LSF scale-factor split); the library sample ran only on a corpus copy (no `test music/` in this tree).
