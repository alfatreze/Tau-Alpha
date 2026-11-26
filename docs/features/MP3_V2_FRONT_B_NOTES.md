# MP3 decoder v2, front end B (WP-14): notes, provenance record and findings (2026-11-26)

Code: `fw2/decode/mp3v2/front_b.c` and `front_b.h` (interface, bit-budget rules and the handoff to WP-15 are documented in the header). Test: `sim/test_mp3v2_front_b.py` with the C harness `sim/mp3v2_front_b_harness.c` (and `sim/mp3v2_front_b_rv32.c` for instruction counts). Evidence: HOST-ONLY. Not included by any firmware build.

## Adapted functions (for the WP-24 provenance close-out)
minimp3 is CC0 1.0 (pinned in `third_party/minimp3/`). The code below was written new in integer form with the structure of the named upstream function; nothing is a verbatim copy. Helix and GPL code were not read.

| Our function | minimp3 function(s) | What changed |
|---|---|---|
| `fb_pairs` (both loops) | the two pair loops of `L3_huffman` (with and without linbits) | one table walk over our own lookup layout (WP-09: first level plus pointer entries with an offset from the table base) instead of minimp3's signed `int16_t` trie; selectors 0, 4, 14 skip the table; the cache is a 32-bit MSB-aligned register refilled from single bytes (minimp3 loads four bytes at once); values are requantised on the spot into Q4.28 (minimp3 multiplies a float scale); the overrun test is per pair against `end_bit` (minimp3 has none in the big-values loops); band walking is in lines, not in `sfb` counters |
| count1 loop in `mp3v2_fb_decode` | the last loop of `L3_huffman` | tables A and B in WP-09's expanded layout; a quadruple is dropped when its code plus its sign bits end past `end_bit` (minimp3 tests the code only, then reads the signs regardless); the loop stops at line 576 by the `l + 4 <= 576` rule of the standard |
| region walk in `mp3v2_fb_decode` | the `region_count[]` loop of `L3_huffman` | regions are line boundaries from `mp3v2_fa_plan_granule` (clamped); the band scale changes at band edges inside a region |
| `fb_mag_esc` (the part that replaces `L3_pow_43`) | `L3_pow_43` | not adapted: minimp3's interpolation (1.31e-6 relative error) is replaced by WP-12's cubic Newton form on the same Q22 table (2^-28.76 relative); only the idea "table up to 128, interpolate beyond" is shared |
| `mp3v2_fb_band_scale`, `_unity`, `fb_bq_init` | `L3_ldexp_q2`, the gain part of `L3_decode_scalefactors` | not adapted: WP-12's integer method (mantissa in [2^30, 2^31], quarter-step exponent) |

The requantiser is our own (WP-12's design, `tools/mp3v2/fixed_model.c`); front end B reproduces it bit for bit.

## Requantiser: what was added to WP-12's method
WP-12's per-value step `round(B m 2^(e - 30 - Fb + 28))` is evaluated by one of three exact forms chosen once per band (`fb_bq_init`):
- **mode 0** (shift sh = 24 - e of at least 33, the usual band): `(mulhu(B, m) + 2^(t-1)) >> t` with `t = sh - 32`. Exact, not an approximation: the rounding constant has no bits below 2^32, so the low word of the product cannot change the floor. One `mulhu`, no 64-bit shift, and the result is always below 2^31 (saturation is impossible there). sh >= 64 zeroes the band's mantissa.
- **mode 1** (1 <= sh <= 32, loud bands): the 64-bit product as two words, rounding added with an explicit carry, shifted by sh; saturates when the value reaches 2^31.
- **mode 2** (sh <= 0, E4 beyond any legal stream): every nonzero value saturates.
Escape values (|q| >= 129) use WP-12's cubic form with 64-bit arithmetic (rare). The 3-entry Q30 table `2^(r/3)` (12 bytes) lives in `front_b.c` (not in the generated `tables.h`); the test checks it against the formula.
**Equality with WP-12's model: exact.** `sim/mp3v2_front_b_harness.c requant` includes `fixed_model.c` and compares every E4 in [-404, 45] x |q| 0..8206 x the model's 8 pre-gains (29,545,200 values): 0 differences, the same 5,533,897 saturations, worst error 1.826e-7 = 2^-22.385 (the formats doc's 2^-22.39). Band scales: general form at unity == multiply-free unity form == the model's `band_scale_nogain`, every E4.

## Findings against the contract and the formats document
1. **Huffman "code not in the table" (M-306) cannot occur.** All 29 codebooks and both count1 tables are complete (Kraft sum 1, WP-09), so every bit pattern decodes. The only Huffman concealment reason left is "decoding past `part2_3_length`" (and the scale-factor overrun that front end A reports). Recommend rewording M-306's Huffman clause.
2. **A count1 quadruple that straddles `part2_3_length` is not a concealment.** minimp3 (the oracle) and the WP-08 parser both drop it and stop (their test is on the code only). Front end B drops it and stops, and raises the informational flag `MP3V2_FB_F_COUNT1_TRUNC`; it also drops a quadruple whose code fits but whose sign bits do not (minimp3 would read the signs from beyond the limit). The contract does not say either way; the corpus never produces it. Padding bits left when decoding stops at line 576 are `MP3V2_FB_F_LEFTOVER` (legal).
3. **A big-values pair ending past `end_bit` is the one overrun** (`MP3V2_FB_F_OVERRUN`, `CONCEAL_HUFFMAN`, spectrum all zero). minimp3 has no such test (it decodes into the next granule's bits).
4. **The 8 kHz mixed row** (front A notes, finding 5): front end B walks `width[]` as given. If the band entries run out before the lines do it stops, zeroes the rest and sets `MP3V2_FB_F_BANDS_END`; for that one case `nz_lines` is conservative (576 once a nonzero line lies beyond the first 48). The corpus has no such block.
5. **The WP-08 Python parser rejects a table-0 region that carries pairs** (`selector 0 carries data`), which real encoders produce (24 of 480 sampled library frames). The decoder follows the standard and minimp3: selectors 0, 4, 14 give zeros and read no bits. Those frames are skipped in the library comparison (the oracle comparison for them is WP-15/WP-22's).
6. **The spectrum is in coded order and not stereo processed** (header comment is the handoff). Only the MS exponent fold (E4 - 2, whole channel) is done here, as the formats doc 3.2 says; the butterfly is WP-15's. `nz_lines` is already an interface-order bound (for short blocks 3 x the end of the last band holding a nonzero line).

## Numbers (HOST-ONLY MEASURED)
- Spectrum vs the exact value (double) on the corpus: max 2^-28.0 of full scale (half an LSB; the corpus values are small); the requantiser's worst case over all legal inputs is 2^-22.385.
- Spectrum vs 2 x the oracle (after the MS butterfly done in the test): max 5.96e-8 = 2^-24.0 on 539 granule-channels (38 skipped: intensity with short blocks, covered by the exact check).
- rv32im, `riscv-none-elf-gcc` 15.2 `-O2` (no division, no float): front_b.c code 7,116 B, rodata 4,966 B (tables: 4,106 Huffman + 128 selector + 80 count1 + 516 pow43 + the small tables), stack about 1.3 KB (the 39 prepared band scales). Instruction counts under `tools/mp3_v2_measure/rvprof.c`, Tank! (VBR, MPEG-1 joint, 796 granule-channels = 199 frames, 474 decoded lines per granule-channel on average): front end B adds 19.36 M instructions = 24.3 k per granule-channel = **97 k per stereo frame** (Helix's Huffman + requantisation measured 100.5 k model cycles per frame, plan 2.1). The first version, before the mulhu form, hoisting and one refill per plain pair, was 35 k per granule-channel.

## Not done in WP-14
Stereo, reorder, intensity (WP-15); the back end; instruction bound for the whole call (WP-21); the library comparison against the oracle (stage dumps of the 59 files; the alignment of oracle records with skipped/warm-up frames is not solved for mid-stream cuts; the library sample compares q against the parser and the spectrum against the exact value instead); nothing on a Pocket.
