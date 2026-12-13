# MP3 v2 WP-12: fixed-point formats of the decoder pipeline, and the front-end/back-end interface (2026-11-26)

**Status: decision document with an executable model (work package WP-12 of `docs/specs/features/mera/MP3_DECODER_V2_PLAN_2026-11-25.md`; input to review C2a).** Host only: no firmware build output, RTL, fit, card or VM was touched; nothing ran on a Pocket. **Evidence labels:** **[MEASURED]** run in this session on the host with `tools/mp3v2/fixed_model.c` (driver `tools/mp3v2/fixed_model.py`, test `sim/test_mp3v2_fixed_model.py`); **[DERIVED]** arithmetic from stated numbers; **[READ]** read in the named file; **[EST]** an estimate, not measured; **[INFERENCE]** a judgement not proven by a measurement.

**Files:** `tools/mp3v2/fixed_model.c` (the fixed-point stages plus an exact double reference of every stage, `__int128` for wrap detection), `tools/mp3v2/fixed_model.py` (build, oracle stage dumps, cross-check against `tools/mp3v2/ref_backend.py`, the window unit's two domains, library loop), `sim/test_mp3v2_fixed_model.py` (in `make test-host`, about 5 s), `fw2/decode/mp3v2/spectrum.h` (the interface, header only; included by the model, by nothing in the firmware build yet).

## 1. The decisions

| Stage | Decision | Main evidence |
|---|---|---|
| Spectrum after requantisation (the interface) | **int32 Q4.28, fixed, no block exponent**, in the **standard's** scale (1.0 = 16-bit full scale; minimp3's spectrum is half of it, so the front end drops `BITS_DEQUANTIZER_OUT`) | library max \|xr\| 1.52248 (2.39 bits below the +-8 limit); quiet granules need no relative precision because the output is absolute (Q4.28's LSB is 2^-13 of the output LSB); 0 saturation on the library and the streams [MEASURED] |
| Requantisation | `pow43` table **Q22, 129 entries (WP-09's `mp3v2_pow43`, unchanged)** for \|q\| <= 128; **\|q\| >= 129: cubic interpolation on the same table** (no division, no extra table) times 2^((s mod 3)/3) from a 3-entry Q30 table; gain from `mp3v2_expfrac_q30` normalised per band; one 32x32->64 product per value and one rounding | exhaustive over every reachable (\|q\|, E4) and 8 pre-gains: max error **1.83e-7 = 2^-22.39** of full scale (target 2^-20), relative error before the final rounding 2^-25.30 (table) and 2^-28.76 (escape) [MEASURED] |
| Pre-synthesis gain (D-C04) | **folded into the per-band scale** in the requantiser: `pregain_q15` (the contract's field, 32768 = unity) times `expfrac_q30[k]`, renormalised to a mantissa in [2^30, 2^31]; one multiply per band, none per value; unity is bit-identical to no pre-gain | included in the exhaustive test (gains 0 to -20 dB and the minimum); unity: 0 differences in 3.7 M values [MEASURED] |
| Stereo | MS: **1/sqrt 2 folded as E4 - 2** (no multiply), then L = M + S, R = M - S saturating; intensity (cold): Q30 pan factor, 64-bit product, one rounding; MS + intensity: sqrt 2 folded into the pan factors | MS 6.5e-9, intensity 8.0e-9 max error [MEASURED] |
| Alias reduction | Q4.28 in and out, `mp3v2_alias_cs/ca_q31` (tables.h), two products summed in 64 bits, one rounding | stage error 1.95e-9 (library) [MEASURED] |
| IMDCT, window, overlap, inversion | input Q4.28; **output (subband samples) Q5.27** (one guard bit for the IMDCT gain); products 32x32->64, **accumulated in 64 bits, rounded once per output**; coefficients chosen so that **no accumulator can wrap for any input inside the format** (direct form: cos x window in Q28); **no truncating (mulh-only) products without bias compensation** | chain to the subband samples: **2.88e-8 = 2^-25.05** on the library, 1.40e-7 = 2^-22.77 worst on random stress spectra (target 2^-22) [MEASURED]; truncating mulh direct form fails (below) |
| DCT32 to the unit | Q5.27 in; words `round(2^23 X[m])` int32 in the unit's P order, **saturated at +-(2^31-1), never wrapped** (WP-02 correction); 64-bit accumulation (direct form: cos in Q26, wrap-free) | words within 2.87e-7 (2^-21.73) of full scale of the exact chain on the library; PCM wide domain within the budget (section 6) [MEASURED] |
| Accumulators | rv32im has `mul`, `mulh`, `mulhsu`, `mulhu`: a 32x32->64 product is 2 instructions, a 64-bit accumulate 4 more; this is the default for every product that feeds a sum | section 3.8 |
| Interface | `fw2/decode/mp3v2/spectrum.h`: per granule `int32 xr[2][576]` (Q4.28, interface order: long subbands as coded, short subbands reordered to index 18 sb + 3 k + w) plus 8 bytes of metadata per channel (block type, flags MIXED/RESET/ZERO, n_long_sb, nz_lines, sat) | section 4 |

## 2. Scale conventions (the one place they are defined)

- **The standard's scale.** Every int32 value in the pipeline is a number in the standard's units, where 1.0 is the 16-bit full scale (a subband sample of 1.0 through the synthesis gives a full-scale output; the unit ABI's `w = V x 2^23`). minimp3's float spectrum is **half** of this (`BITS_DEQUANTIZER_OUT` = -1, `minimp3.h` line 80; WP-06 fixed the factor with a known-gain stream). **Front-end comparisons against the oracle therefore compare our Q4.28 value with 2 x the oracle's float.**
- **"Full scale" in every error figure** is 1.0 in this scale (2^-15 of it is one 16-bit LSB). "Relative" means relative to the exact value.
- **Rounding**: add half, arithmetic shift right (round half up), as the unit does. **Saturation**: symmetric, +-(2^31 - 1), so a negation never overflows; every saturation is counted.

## 3. Stage by stage

### 3.1 Spectrum: Q4.28, not a block exponent

**Headroom [MEASURED]:** library maximum \|xr\| after requantisation and stereo **1.52248** (WP-04 found 1.5225 with an independent probe), after alias reduction 1.52248, subband samples **1.371**, window words **11,209,640 = 2^23.42**; the synthetic streams (peaks up to 10 full scale in the loud one) reach \|xr\| 0.177 and subband 1.38. Q4.28 holds +-8: **2.39 bits above the library**.
**Precision:** absolute LSB 2^-28 = 2^-13 of the output LSB. A block exponent would add *relative* precision to quiet granules (0.9 % of the library's granule-channels have a maximum below 2^-20, WP-04), but the output is an absolute 16-bit value and the unit's words have a fixed 2^23 scale: precision below 2^-15 is invisible at the output unless it accumulates, and the measured chain error is 2^-25 (section 6).
**Cost a block exponent would have [DERIVED]:** a maximum search per granule-channel, a shift per value, an exponent that differs between consecutive granules inside the overlap-add (an alignment shift for 576 overlap values per granule), and a shift back to the fixed 2^23 word scale before every push. The review called the exponent the hardest numerics; nothing measured asks for it.
**What Q4.28 cannot do:** hold a legal value above 8 full scale. The largest codable magnitude is 8,206^(4/3) x 2^(45/4) = 2^28.6 full scale: no 32-bit fixed format holds it, and such a value saturates (counted; 5.5 M of the 29.5 M exhaustive evaluations saturate, all exactly above the limit). [INFERENCE] A spectral line above 8 full scale drives the output far beyond full scale, where the unit clips anyway; the counter makes any such stream visible.
**Q3.29 or Q5.27 instead?** [MEASURED, random stress chain] spectrum frac 26 / 27 / 28: chain 2^-22.73 / 2^-23.07 / 2^-23.17; frac 29 halves the headroom for no gain (the requantiser's relative error, 2^-25.3, dominates below frac 28). Q4.28 is the knee.

### 3.2 Requantisation

`xr = sign(q) |q|^(4/3) 2^(E4/4) g`, with the integer quarter-step exponent
`E4 = global_gain - 210 - 8 subblock_gain[w] - (2 << scalefac_scale) (scalefac + preflag pretab[sfb]) - 2 ms`
(ms = 1 in bands where MS applies: the 1/sqrt 2 of MS, as minimp3 also folds it, `minimp3.h` line 732 [READ]).
**Per band:** `e' = ceil(E4/4)`, `k = 4e' - E4` (0..3); `P = expfrac_q30[k] x pregain_q15` (Q45); shift P left until it is at least 2^45 (n shifts), `m = round(P / 2^15)` in [2^30, 2^31] (if it rounds to 2^31, halve it and decrement n); band exponent `e = e' - n`.
**Per value:** \|q\| <= 128: `B = pow43[|q|]` (Q22). \|q\| >= 129 (escape values only): `s = bitlen(|q|) - 7` (1..7), `j = |q| >> s` (64..127), `u = (|q| mod 2^s)`; cubic Newton interpolation on the table nodes j-1..j+2 (j-2..j+1 for j = 127, so every node is inside 0..128), computed as `[2 T0 S^3 + 2 t D1 S^2 + t(t-S) D2 S + (t(t-S)(t-2S) D3 x 21845 >> 16)] / 2^(3s+1)` with S = 2^s, t = \|q\| - (base << s): integer only, no division (the 1/3 of the cubic term is a constant multiply; its error is under 0.002 table LSB [DERIVED]); then `B = round(g x C3[s mod 3] / 2^31)` (Q21) with `C3 = 2^(r/3)` in Q30 (3 entries, 12 B) and `e += s + floor(s/3)`. Then `x = round(B x m x 2^(e - 30 - Fb + 28))` (Fb = 22 or 21): one `mulhu`+`mul` and a 64-bit rounding shift by a per-band constant; saturate.
**Tables:** `mp3v2_pow43[129]` Q22 (516 B, WP-09, **kept as is**: its provisional Q22 is confirmed), `mp3v2_expfrac_q30[4]` (16 B), `C3[3]` (12 B, new, from the formula). No table beyond 128, no second-level table.
**Exhaustive test and why it covers everything [MEASURED, DERIVED]:** the result depends on (\|q\|, E4, g) only. Enumerating every combination of global_gain 0..255, subblock_gain 0..7, scalefac_scale 0..1, scalefac 0..31 (a superset: MPEG-1 slen is at most 4 bits, LSF at most 5), pretab 0..3 and the MS fold gives **1,048,576 combinations and E4 in [-404, 45]**; the test evaluates **every E4 in that range x every \|q\| in 1..8,206 (15 + the 13-bit linbits maximum) x 8 pre-gains = 29,541,600 values**, against `pow(q, 4/3) 2^(E4/4) g` in double.

| Requantisation [MEASURED] | Cubic escape (decided) | Quadratic escape (alternative) | Bound |
|---|---|---|---|
| max error, every non-saturating value | **1.83e-7 = 2^-22.39** (at \|q\| 3, E4 10, -10 dB: 7.7 full scale) | 5.53e-7 = 2^-20.79 (at \|q\| 1,033, E4 -35) | 2^-20 = 9.5e-7 |
| max error, values up to 2 full scale (the library's range) | 4.57e-8 = 2^-24.39 | 1.39e-7 = 2^-22.77 | |
| relative error before the final rounding, \|q\| <= 128 | 2.42e-8 = 2^-25.30 (the Q22 table) | same | 2^-20 |
| relative error before the final rounding, escapes | 2.19e-9 = 2^-28.76 | 7.21e-8 = 2^-23.73 | 2^-20 |
| saturations / wrong saturations / unity-gain differences | 5,533,897 / **0** / **0** | same | |

The quadratic form meets the bound with 0.8 bits of margin; the cubic form costs a few instructions per escape value (rare) and leaves the Q22 table as the only limit, so it is chosen. minimp3's own interpolation (1.31e-6 relative, the known fact) is not used.
**Narrowed formats fail (red cases) [MEASURED]:** spectrum frac 18: 1.91e-6 in the library range; pow43 table Q16: relative 2.25e-6; Q12: 2^-15.2.

### 3.3 Pre-synthesis gain (D-C04)

Where: **in the requantiser's per-band scale** (3.2), before stereo processing, on both channels (intensity bands inherit it from the left channel). Format: the contract's `pregain_q15` (WP-10, plan 3.5), 1..32768, multiplied into `expfrac_q30[k]` and renormalised, so the precision of the band mantissa (2^-31 relative) does not depend on the gain. Cost: one multiply and a short normalisation loop per band (22 long or 39 short bands per granule-channel), against 2,304 word multiplies per stereo frame for the exact-multiply form WP-04 measured [DERIVED]. Equivalence: the chain is linear, so a gain on the spectrum equals a gain on the words up to rounding; the exhaustive test includes 0, -0.0003, -1.5, -3, -6, -10 and -20 dB and the minimum gain, all within the 2^-22.39 figure above. Unity is bit-identical to the path without a gain (0 differences) [MEASURED]. Positive gains are not applied here (D-C04: boosts stay after the clamp).

### 3.4 Stereo

MS as in 3.2 (fold, then a saturating add and subtract: no multiply). Intensity (cold, plan 3A): `round(L x pan_q30 / 2^30)` with `mp3v2_pan_q30` (MPEG-1); in an MS frame the left value carries the folded 1/sqrt 2, so the pan factors are multiplied by sqrt 2 (values up to 1.414 still fit Q30); LSF intensity uses the same arithmetic with its own factors (not modelled separately). Measured on 10^6 random pairs [MEASURED]: MS 6.53e-9, intensity 8.05e-9, MS + intensity 8.04e-9 (all at the requantiser's level).

### 3.5 Alias reduction

`lo' = round((lo cs - up ca) / 2^31)`, `up' = round((up cs + lo ca) / 2^31)`, both sums of two 32x32 products in 64 bits (no wrap: cs + \|ca\| <= 1.372, so \|sum\| < 2^62.5), Q4.28 in place; \|out\| <= 1.372 \|in\|, so saturation needs an input above 5.8 full scale. Stage error [MEASURED]: 1.95e-9 (library), 2.3e-9 (stress). Truncating `mulh` variant: 1.5e-8 (2^-25.99): acceptable for this stage alone, but see 3.6.

### 3.6 IMDCT, window, overlap-add, frequency inversion

- **Formats:** input Q4.28 (after alias reduction); every IMDCT output z[i] is rounded once to **Q5.27**; overlap-add `out = z[i] + prev[i]` saturating in Q5.27; the overlap state (`prev`, 18 values per subband, half storage as the plan says) is Q5.27; inversion is an exact negation (symmetric saturation).
- **Why Q5.27 and not Q4.28 for the subband samples [MEASURED]:** the IMDCT's worst-case gain (max over outputs of the sum of \|cos x window\|) is 11.76 for long blocks (16.2 counting both overlap halves) and 3.80 per short window [DERIVED from the formulas]; random stress spectra with every line up to 1.6 full scale (the library's peak) drive the subband samples to **7.99**. With Q4.28 subband samples the following DCT32 accumulator wrapped on that data; Q5.27 costs nothing measurable (library chain 2^-25.05 in both).
- **Accumulators and the no-wrap rule:** every sum of products is a 64-bit accumulation of exact 32x32 products, rounded once. **No accumulator may wrap for any input inside its input format** (the unit cannot recover from a wrapped word, and C overflow is undefined). For the direct form modelled here that means cos x window in **Q28**: 8 (full Q4.28 range) x 11.76 x 2^(28+28) = 2^62.6 < 2^63. Q31 coefficients are wrap-free only for inputs below 1.36 full scale (the library has 1.52) and **did wrap on stress data** (4 IMDCT and 2 DCT32 events at peak 4, red case); Q28 there saturates (counted) and never wraps. Q28 costs nothing measurable on the library (chain 2^-25.05 either way; stress 2^-22.79 against 2^-22.87). WP-16's own factorisation must state its bound the same way (or saturate int32 intermediates between stages).
- **Truncating products are not allowed without bias compensation [MEASURED]:** the cheapest form (each product by `mulh`, summed in 32 bits) has an IMDCT stage error of 1.9e-7 (2^-22.3), a chain of 2^-21.8 on stress data (fails 2^-22) and, because the truncation bias is the same sign everywhere and adds coherently through the DCT32 and the window, a **PCM error of 0.114 LSB** on a synthetic stream (Q31 coefficients; 0.93 LSB with Q28) against 0.0063 for the exact form; on the whole library the chain with it is 2.27e-7 (2^-22.07, just inside 2^-22, rms 1.0e-7 against 4.3e-9 for the exact form) and the words 4.6e-6 (2^-17.7). A factorisation that uses `mulh` must add the bias back (half an LSB per truncated product) or round, and show its stage error in this model's harness.
- **Stage budget for WP-16:** stage error (alias + IMDCT + window + overlap + inversion, own arithmetic only) at most **2^-24** of full scale; the direct form achieves 1.03e-8 (2^-26.53) on the library, 2.3e-8 on stress data.

### 3.7 DCT32 and the push format into the window unit

`word[P] = sat32(round(2^23 x X[m(P)]))`, `X[m] = sum_k S[k] cos(m (2k+1) pi/64)`, push order P per the unit ABI (P0 = X[0], P1..16 = X[16..31], P17..31 = X[15..1]). From Q5.27 samples: the sum of 32 exact products in 64 bits, rounded once by `27 + Qc - 23` bits. **Saturation point:** \|word\| >= 2^31 - 1 is saturated and counted (V = 256 full scale), never truncated (WP-02's correction: the unit itself cannot wrap). Direct form: cos in **Q26** (32 x 16 x 2^(27+26) = 2^62: wrap-free for every Q5.27 input; Q30 wraps on stress data, red case); its stage error on the library is 6.9e-8 (2^-23.79, the 2^-24 of the word rounding itself plus coefficient rounding), on stress spectra 2.5e-7 (2^-21.9). Headroom: library maximum word 2^23.42, **7.58 bits** below the saturation point. Mono pushes the channel's words twice (ABI).
**Budget for WP-17 [DERIVED from WP-02's bound and the measurements]:** an error of e words in every word moves an output by at most 0.0107 e LSB (WP-02); the wide-domain gate of section 6 allows 0.0156 LSB in total, of which the unit's own word rounding takes 0.0051 (library) and this model's direct-form chain reaches 0.0107 in all; a fast DCT32 has about 0.005 LSB left.

### 3.8 What rv32im gives, and what it costs [READ: `-march=rv32im` in `fw2/build.sh`; EST for counts]

`mul` (low 32 bits), `mulh` (signed high), `mulhsu`, `mulhu` (unsigned high); no FPU, no SIMD, no count-leading-zeros (Zbb is absent: the requantiser's band normalisation is a short loop, once per band). Costs [EST, instruction counts, cycles not measured]: a 32x32->64 product = `mul` + `mulh` (2); adding it to a 64-bit accumulator = `add`, `sltu`, `add`, `add` (4 more, so 6 per term against 2 for `mulh` + `add`); a 64-bit rounding shift by a constant below 32 about 5; the requantiser about 12-14 instructions per nonzero value on the table path (load, `mulhu`, `mul`, rounding shift, sign, store) and about 50 on the escape path. A direct 18-point IMDCT is 324 products per subband and is not the intended implementation; WP-16's fast factorisation decides the instruction count and must keep the no-wrap and no-unbiased-truncation rules of 3.6.

### 3.9 Saturation points (each has a counter in the model; the firmware sums them into its debug counter)

| Point | Format | Can it happen on the library / streams? [MEASURED] |
|---|---|---|
| requantiser output | Q4.28, \|x\| >= 8 | 0 / 0 |
| MS add/subtract, intensity product | Q4.28 | 0 / 0 |
| alias reduction output | Q4.28 | 0 / 0 |
| IMDCT output z | Q5.27, \|z\| >= 16 | 0 / 0 |
| overlap-add | Q5.27 | 0 / 0 |
| frequency inversion | exact (symmetric saturation) | 0 / 0 |
| DCT32 word | int32 words, \|V\| >= 256 | 0 / 0 |
| accumulator wrap (must be impossible) | 64-bit | 0 / 0 (and 0 on the stress data with the decided coefficients) |

## 4. The interface between front end and back end (fixed; `fw2/decode/mp3v2/spectrum.h`)

```c
#define MP3V2_SPEC_FRAC 28   /* xr: Q4.28 */      #define MP3V2_SUB_FRAC 27   /* subband samples: Q5.27 */      #define MP3V2_WORD_SHIFT 23
typedef struct { uint8_t block_type, flags, n_long_sb, reserved; uint16_t nz_lines, sat; } mp3v2_gr_meta_t;              /* 8 bytes */
typedef struct { int32_t xr[2][576]; mp3v2_gr_meta_t meta[2]; uint8_t nch, pad[3]; } mp3v2_granule_t;                  /* 4,628 bytes */
```
- **One granule** per hand-over (both channels). The front end writes it, the back end consumes it **in place** (it may overwrite `xr`), then the front end writes the next granule. Mono: `nch = 1`, only index 0 is valid.
- **xr content:** requantised with the pre-gain folded in (3.2, 3.3), stereo processed (3.4: L and R, never M and S), reordered, **not** alias-reduced (alias reduction is the back end's first stage), saturated Q4.28.
- **Interface order:** long subbands (sb < `n_long_sb`): `xr[18 sb + k]`, the coded order. Short subbands: `xr[18 sb + 3 k + w]` = line k (0..5) of window w (0..2), i.e. index 3f + w for the short line f = 6 sb + k. This is the layout minimp3's `L3_reorder` produces [READ, `minimp3.h` from line 1020], so WP-15 keeps its reorder; the back end never needs scale-factor band widths. (Constraint for WP-15: the plan's no-stack-array-above-256-B rule; a short band is at most 66 lines, so a per-band scratch is at most 792 B in the arena, or the reorder is done in place.) The model checks the layout: its double reference, which reads this order, equals `ref_backend.py` (which reorders from the oracle's band order itself) to 4.4e-16.
- **meta.block_type** 0..3; **n_long_sb** 32 for block types 0, 1, 3; 0 for pure short; for mixed blocks 2, or 4 at MPEG-2.5 8 kHz (`minimp3.h` line 1285 and the `HDR_GET_MY_SAMPLE_RATE` macro, line 76 [READ]); **flags** `MIXED` (with block type 2), `RESET` (zero this channel's overlap before the granule: stream start, seek, discontinuity, start of concealment), `ZERO` (all-zero spectrum: concealment per plan 3.7 or silence; `xr` is not read, `nz_lines` = 0).
- **nz_lines** is an upper bound in interface order: `xr[i] == 0` for every `i >= nz_lines`, per channel after stereo processing (in an MS or intensity frame the right channel's bound can be the left's). The back end derives its subband limit for zero-band skipping: long blocks `min(32, ceil(nz_lines / 18) + 1)` (alias reduction spreads 8 lines into the next subband), short blocks `ceil(nz_lines / 18)`, and must still emit the overlap tails of the skipped subbands; skipping must be bit-identical to not skipping (plan, WP-16 test).
- **meta.sat** counts the front end's saturations in that granule-channel.
- **What the back end produces from it:** subband samples Q5.27 (internal), then 32 words per slot per channel to the unit (3.7).

## 5. Error budget per stage (for WP-13..WP-17; measured in this model's harness, max over the data set, full scale = 1.0)

| Stage (own arithmetic only) | Budget | Direct-form model: library [MEASURED] | Stress spectra [MEASURED] |
|---|---|---|---|
| Requantisation incl. pre-gain (gate) | 2^-20 | 2^-22.39 exhaustive, 2^-24.39 up to 2 full scale | (the exhaustive figure) |
| Stereo | 2^-24 | 6.5e-9 (MS), 8.0e-9 (intensity), random pairs | |
| Alias reduction | 2^-26 | 1.95e-9 (2^-28.94) | 2.3e-9 |
| IMDCT + window + overlap + inversion | 2^-24 | 1.03e-8 (2^-26.53) | 2.3e-8 (2^-25.4) |
| **Chain: requantiser output .. subband samples (gate)** | **2^-22** | **2.88e-8 (2^-25.05)**, rms 4.3e-9 | **1.40e-7 (2^-22.77)** incl. the requantiser |
| DCT32 to words, in full-scale units of V | 2^-21.5 | 6.9e-8 (2^-23.79) | 2.5e-7 (2^-21.94) |
| PCM wide domain (unit before rounding, against the float64 chain) | 2^-21 = 0.0156 LSB (gate) | section 6 | |
| 16-bit output against the rounded float64 reference | never more than 1 LSB | section 6 | |

The library chain figure starts from the oracle's float spectrum rounded to Q4.28 (the requantiser's arithmetic is not inside it: the stage dumps hold no q and E4); the stress figure starts from (q, E4, MS) and includes the requantiser and MS. Their sum of worst cases, 2^-22.39 (requantiser, at 7.7 full scale) amplified by at most the IMDCT gain, is a loose bound; the measured stress chain, 2^-22.77, is the number that includes both.

## 6. Measurements [MEASURED]

**Data sets.** (1) **Exhaustive requantisation** (section 3.2). (2) **Random stress chain** (`fixed_model random`): granules from (q, E4) with escapes up to 8,206, two thirds joint-stereo MS, every block type in legal sequences and mixed blocks, every line up to 1.6 full scale; 3,000 granules x 2 channels per seed. (3) **Synthetic streams**: eight streams of the WP-06 catalog plus a loud one (`tools/mp3_v2/synth_stream.py`: MPEG-1 stereo, MS, mono, MPEG-2 LSF stereo and mono, MPEG-2.5, mixed MPEG-1 and LSF, all block types; output peaks 1.65 to 10.0 full scale) through the float oracle's stage dump. The ISO vectors are not in the repository (D-C03) and WP-08's builder is not used (parallel work). (4) **The owner's library**: all 59 files, full length, 1,890,848 granule-channels (1,768,737 long, 33,128 start, 55,832 short, 33,151 stop, 0 mixed: as WP-06 counted).

| Data set | Chain to subband (max) | IMDCT stage | Words (max, FS of V) | Max \|xr\| / subband / word | Saturations, wraps |
|---|---|---|---|---|---|
| Random stress, seeds 1 / 2 / 3 | 1.24e-7 / 1.40e-7 / 1.28e-7 (2^-22.77 worst) | 2^-25.4 .. 2^-25.6 | 2^-21.1 .. 2^-21.2 | 2.22 / 8.26 / 2^28.3 | 0 / 0 (each seed) |
| Synthetic streams (9) | 2^-26.73 .. 2^-26.01 | 2^-26.98 .. 2^-26.66 | 2^-23.43 .. 2^-22.89 | 0.177 / 1.377 / 2^25.65 | 0 / 0 |
| **Library, 59 files** | **2.88e-8 (2^-25.05)**, rms 4.3e-9 | 1.03e-8 | 2.87e-7 (2^-21.73) | 1.52248 / 1.371 / 2^23.42 | **0 / 0** |

**PCM domains (the unit model fed with the model's fixed words; reference: the float64 chain and synthesis of `ref_backend.py`):**

| Data set | Wide domain max / rms (LSB) | Same unit, ideally rounded words | 16-bit: equal / 1 LSB / more |
|---|---|---|---|
| Synthetic streams (9) | 0.0048 .. 0.0069 / about 0.0016 | 0.0043 .. 0.0047 | 1 LSB on 0.04 .. 0.19 % of samples / **0 more** |
| **Library, 59 files, full length (1,089,128,448 samples)** | **0.0107** / 0.0018 | 0.0051 | 1,087,581,412 / 1,547,036 (0.142 %) / **0** |

So the decoder's own arithmetic adds at most about 0.006 LSB (2^-22.5 of full scale) to the unit's word rounding in the wide domain (largest fixed-minus-ideal-word difference 0.0103 LSB, where the two roundings fall on opposite sides), and never moves a 16-bit sample by more than 1 LSB from the correctly rounded float64 result.

**Cross-check:** the model's double reference equals `tools/mp3v2/ref_backend.py` (WP-06) to 6.7e-16 on every stream and on all 59 library files (full length), so the error figures are against the WP-06 model.

## 7. Targets: what is met, what is not

- **Requantisation <= 2^-20: met** (2^-22.39 over every reachable input, every pre-gain).
- **Whole chain <= 2^-22: met** at the subband samples (the plan's "IMDCT chain"): 2^-25.05 on the library, 2^-22.77 on the stress spectra (0.77 bits of margin; the requantiser's 2^-25.3 relative table error times the stress magnitudes dominates).
- **No saturation on the library and the vectors: met** (0 events, 0 wraps; "vectors" = our synthetic streams; the ISO vectors are not available, D-C03).
- **Not met, and not a WP-12 target as briefed:** the PCM wide domain does not stay under 2^-22 of full scale (0.0078 LSB) everywhere: the unit's own word rounding already uses 0.0048 LSB of it, and the fixed chain reaches 0.0107 LSB (2^-21.6) on the library. The gate is therefore set at 2^-21 (0.0156 LSB). Meeting 2^-22 in that domain would need words finer than the unit's 2^23 scale, i.e. an RTL change (D-C01 keeps the ABI), so it is reported, not chased.
- **Truncating mulh-only arithmetic: does not meet the chain bound** (2^-21.8 stress) and moves the PCM by up to 0.11 LSB; allowed only with bias compensation, measured here.

## 8. Open, inference, and what later packages must check

- [INFERENCE] Saturation at 8 (spectrum) or 16 (subband) full scale only touches streams whose output is far beyond full scale; not proven sample by sample (no legal stream in the data reaches it).
- The frequency of escape values (\|q\| >= 129), and so the real cost of the cubic path, is not measured: the stage dumps have no q (WP-14 counts it).
- Instruction and cycle counts are [EST]; the direct forms here are accuracy references, not implementations; WP-16/WP-17 measure their factorisations in this harness (`fixed_model random` and `streams`, the stage budgets of section 5) and on the rv32 simulator (plan gates).
- LSF intensity factors are not modelled (same arithmetic class as the MPEG-1 pan).
- Mixed blocks next to start/stop blocks: the oracle is not a safe reference there (WP-06); the random stress chain covers mixed blocks against the double model only.

## 9. How to run

```
python3 tools/mp3v2/fixed_model.py requant [--interp 2|3] [--frac F] [--tq Q]
python3 tools/mp3v2/fixed_model.py random [--granules N] [--seed S] [--peak A] [--mode p64|mulh] [--frac F] [--subfrac S] [--imdct-q Q] [--dct-q Q]
python3 tools/mp3v2/fixed_model.py streams [--mode p64|mulh]
python3 tools/mp3v2/fixed_model.py library ["test music" folder] [--frames N] [--domains] [--mode p64|mulh]      (skips when the folder is absent)
python3 sim/test_mp3v2_fixed_model.py          (red cases first, then the gates; 77 checks, about 5 s; in make test-host)
```
Host C needs the known-good SDK on this Mac (`SDKROOT=/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk`, taken automatically as `tools/mp3_v2/oracle.py` does).
