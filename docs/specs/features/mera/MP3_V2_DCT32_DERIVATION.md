# Mera WP-17: DCT32, the window-unit glue, mono and pre-gain: derivation, formats, measurements (2026-11-26)

**Status: work package WP-17 of `docs/specs/features/mera/MP3_DECODER_V2_PLAN_2026-11-25.md` (row in 5.3), host only.** No firmware image includes this code (`fw2/build.sh` untouched, `fw2/decode/poly_hw.c` untouched); no RTL, card, VM or fit; nothing ran on a Pocket. **Evidence labels:** **[MEASURED]** run in this session on the host or on the project's RV32IM simulator (`tools/mp3_v2_measure/rvprof.c`); **[DERIVED]** arithmetic from the formulas and stated numbers, checked by the named script; **[READ]** read in the named file; **[INFERENCE]** a judgement not proven by a measurement.

**Provenance (D-C01).** The transform is the definition in the unit ABI (`docs/specs/features/mera/MP3_WINDOW_UNIT_ABI_2026-11-25.md` section 1: `X[m] = sum_k S[k] cos(m (2k+1) pi / 64)`, words `round(2^23 X)` in the push order P). The factorisation below is the textbook even/odd split of a DCT-II plus the DCT-IV-through-a-half-length-complex-DFT reduction that WP-16 derived step by step (`docs/specs/features/mera/MP3_V2_IMDCT_DERIVATION.md` section 3), applied here to N = 16, 8, 4, 2. No decoder's DCT or synthesis code (Helix, minimp3's `mp3d_DCT_II`, any GPL code) was read. The C core is generated from the factorisation by `tools/mp3v2/gen_dct32.py`, which also proves the result equals the DCT-II matrix and proves the no-wrap bound.

**Files.** `fw2/decode/mp3v2/dct32.c`, `dct32.h`, `dct32_core.h` (generated), `unit_glue.c`, `unit_glue.h`; `tools/mp3v2/gen_dct32.py`; `tools/mp3v2/backend_unit_harness.c` (host: IMDCT + DCT32 + glue + the real `poly_hw.c` over a register-level unit model built on `sim/mp3_poly_model_core.h`), `backend_host_regs.h`; `tools/mp3v2/backend_rv32.c`, `backend_rv32_regs.h` (rv32 counts); `tools/mp3v2/backend_check.py` (driver); `sim/test_mp3v2_backend_unit.py` (in `make test-host`). WP-12's model gained a build switch so its chain can run with the real stages: `tools/mp3v2/fixed_model.c` (`MERA_REAL_BACKEND`, `MERA_REAL_IMDCT`, `MERA_REAL_DCT32`, and `--pregain` in `random`), `tools/mp3v2/fixed_model.py` (`real=`); its default build is unchanged.

## 1. API

- `uint32_t mp3v2_dct32(const int32_t s[32], int32_t w[32])`: one slot, Q5.27 subband samples in subband order (one row of the IMDCT's `[slot][subband]` output) to 32 words in the unit's push order; returns the number of saturated words.
- `uint32_t mp3v2_unit_granule(sub0, sub1, nch, work[64], pcm, cnt)`: one granule through the unit (18 slots, both channels or mono), PCM written in full (stereo interleaved, mono one value per sample, contract M-202), returns `MP3V2_F_UNIT_SILENT` / `MP3V2_F_SATURATED`; counters `sat_word`, `silent_slots` for WP-18 to add to `mp3v2_stats_t`.
- `int mp3v2_unit_selftest(void)`: the ABI's self-test (M-209), for WP-18 to call at init and reset.

## 2. The factorisation

**Even/odd split.** For the DCT-II of n points, `X[m] = sum_k x_k cos(pi m (2k+1) / (2n))`, with `a_k = x_k + x_{n-1-k}` and `b_k = x_k - x_{n-1-k}` (k < n/2): the even outputs are the DCT-II of a, `X[2r] = sum_k a_k cos(pi r (2k+1) / n)`, and the odd outputs are the DCT-IV of b, `X[2r+1] = sum_k b_k cos(pi (2r+1)(2k+1) / (2n))` [DERIVED: cos(pi m (2(n-1-k)+1)/(2n)) = cos(pi m - pi m (2k+1)/(2n)) = (-1)^m cos(pi m (2k+1)/(2n))]. Recursion 32 -> 16 -> 8 -> 4 -> 2; the 2-point DCT-II is `X0 = x0 + x1`, `X1 = (x0 - x1) cos(pi/4)`.

**DCT-IV of M points through an M/2-point complex DFT:** exactly the reduction of the IMDCT note section 3 with N := M: `v_m = b_{2m} + i b_{M-1-2m}`, pre-twiddle `u_m = v_m e^{-i pi (m + 1/8)/M}`, `U = DFT_{M/2}(u)`, post-twiddle `Z_p = U_p e^{-i pi (p + 1/8)/M}`, `Y[2p] = Re Z_p`, `Y[M-1-2p] = -Im Z_p`. For M = 2 the DFT is the identity and the two twiddles merge into one rotation by pi/8. The DFTs (8, 4, 2 points) are radix 2, decimation in time; their twiddles are 1, -i (free) and (1 -+ i)/sqrt 2 (two products each).

**Count [DERIVED, gen_dct32.py --stats]:** 121 products (58 sums of two products, 5 single products), 134 sums of +-1 terms; the generator checks every output against the DCT-II matrix in float64 (below 1e-12).

## 3. Arithmetic

- **Products.** Every coefficient has 0 < |c| < 1 and is stored as an unsigned Q32 magnitude (31 distinct values, 124 B); the sign is in the code. A product is one `mulhsu` (floor of a c / 2^32, Q27 in, Q27 out).
- **Default (D-C11's rule, WP-12 section 3.6):** a sum of two truncated products gets the bias constant `(n_plus - n_minus) / 2` (+1 for two added floors, 0 for a difference, -1 for two subtracted): error in (-1, 1] LSB, mean 0. A single product is rounded half up (`mul`, `mulhsu`, bit 31 of the low word). **Exact build** `MP3V2_DCT32_EXACT=1`: every product rounded. The two builds differ by less than 0.1 word unit in their maxima [MEASURED, section 6]: the word rounding dominates, so the default stays.
- **Words.** `w = (X + 8) >> 4` (Q27 to 2^23, round half up, as the unit and WP-12 round). The mean of this rounding on a 1/16 grid is +1/32 word (+2^-28 of full scale) [DERIVED; measured +0.0316]; it moves a PCM sample by at most 0.0003 LSB (0.0107 LSB per word unit, ABI section 5) [DERIVED].
- **Live values.** The generator orders the graph so that each level's odd half (the DCT-IV) is built first and its outputs are stored at once, and the 32 inputs are loaded again for the even half instead of kept in registers: 5 spill operations remain besides the 24 saves and restores of callee-saved registers (270 stack accesses in a first, input-order version) [MEASURED, rv32 assembly].

## 4. Number formats and the no-wrap proof

- **Input** Q5.27 (spectrum.h). The core works on Q27 integers of x / 2^s.
- **Range check (in the core, before anything is computed from them):** the 32 first-stage values a_k, b_k (computed as unsigned sums, so an input of any size cannot overflow) must lie in [-2^27, 2^27): one add and one OR each, the OR over (v + 2^27) as unsigned is below 2^28 exactly when every v is in range. A wrapped unsigned sum can look in range (all inputs 2^31 - 1 gave a_k = -2 in a first version), so the b group's check also ORs (x_k + 2^30) >> 3 over the 32 inputs: it fails for any |x| of 8 full scale or more. The check passes whenever every |x| < 2^26 (half full scale), and also for many louder slots (a loud subband paired with a quiet one).
- **Bound [DERIVED, asserted by the generator for both builds]:** every later node is a fixed linear form in (a, b); its L1 norm over (a, b) is at most 16 (the largest, X[0] = sum a_k and the node a4_0 - a4_1 of the innermost level, are sums of +-1 terms with no arithmetic error and reach at most 2^31 - 8 or exactly -2^31); every node with arithmetic error has L1 norm x 2^27 + its worst error below 2^31 - 1. So no int32 node can wrap for any input that passes the check (the worst-case output error bound is 15.2 LSB of Q27 = 0.95 word units; measured maxima are below it, section 6).
- **Scaled path (a failed check: some sample of half full scale or more):** s = 1..5, the smallest with every |x| < 2^(26+s) (the OR of magnitudes gives only the bit length, so this is a power-of-two test); the core on x / 2^s **rounded half to even** and capped at 2^26 - 1; words `(X + 2^(3-s)) >> (4 - s)`, or for s = 5 (a sample of 8 full scale or more) `2X` with symmetric saturation at +-(2^31 - 1), counted. Below s = 5 a word cannot leave int32. **Red case [MEASURED]:** with round half UP on the inputs, every odd input at s = 1 is a tie, the inputs carry +1/4 LSB of bias each and X[0] (their sum) +1 word unit on average (at 0.9 full scale: mean error 0.093 instead of 0.062 words, maximum 2.13 instead of 1.54); half to even removes it (a mutant of the test).
- **Saturation:** only the s = 5 words (|X| >= 256 full scale); `sat_word` counts them and the frame gets `MP3V2_F_SATURATED` (M-801, M-802, M-805).

## 5. The glue

- **Per granule:** for t = 0..17: DCT32 of slot t into `work` (channel 0 in work[0..31], channel 1 in work[32..63]) while the unit still computes slot t - 1; then `tau_poly_hw_finish` of slot t - 1 (PCM straight into the interleaved output for stereo); then `tau_poly_hw_start` of slot t; after the loop the last finish. One work region of 64 words suffices because the words are pushed before the next slot's DCT32 overwrites them (contract M-208, the state's `work[64]`).
- **Mono (B-1172, D-C06):** the channel's 32 words are pushed as both channels (`start(work, work)`), the unit's left half is read; the right half equals it (checked in the harness on every mono stream).
- **Failure rule (M-208):** `_start` returning 0 (unit absent or disabled) or `_finish` returning 0 (a timeout; poly_hw.c then disables the unit for the session) gives a silent slot: zeros written, `silent_slots` and `tau_poly_stat_silent` counted, `MP3V2_F_UNIT_SILENT` returned. A clear that times out disables the unit in poly_hw.c, so every following slot is counted silence.
- **Self-test (M-209, ABI section 9):** clear, 16 slots of the ABI's LCG stimulus, the 16th slot's 64 PCM values against a constant table (equal to `window_abi_check.py --selftest`, checked by the test), clear again. A mismatch counts `tau_poly_stat_mismatch` and disables the unit.
- **Pre-gain (D-C04):** applied in the requantiser's band scale (WP-12 section 3.3), so the back end never scales; "unity is bit-identical" is a property of the spectrum and is tested end to end with the real back end (section 6).
- **Clip:** the unit's own 16-bit clip is not counted in the normal build (M-806: `rail_samples` is a registered diagnostic feature of WP-19); the word clamp is counted (`sat_word`).

## 6. Measurements

All host figures from `sim/test_mp3v2_backend_unit.py` and `tools/mp3v2/backend_check.py` on 2026-12-02 [MEASURED, host and rv32 simulator; nothing on a Pocket]. Wide = the unit's sum / 2^26 before rounding, in LSB of 16 bits; gate 2^-21 of full scale = 0.0156 LSB.

| What | Result |
|---|---|
| DCT32 alone, s = 0 (random slots up to 0.49 FS) | max 0.82 words (bound 0.95), rms 0.297, mean +0.033 (the +1/32 of the word rounding) |
| DCT32, s = 1..5 | max 1.40 / 2.13 / 4.22 / 7.82 / 15.71 words (<= 0.85 x 2^s); mean at s = 1 +0.062 |
| Exact build (every product rounded) | same gates; maxima within 0.1 word of the default |
| Zero slot | words within +-1 (the bias constants); the unit turns them into exact zeros |
| Limits (inputs +-(2^31 - 1)) | 3 words saturated and counted, never wrapped; UBSan clean |
| WP-08 corpus (27 streams), default build | wide max 0.0093 LSB, 16-bit: 483 samples 1 LSB off of 339,264, none more |
| Loud synthetic stream (peak 10 FS) | clips as the reference; wide 0.0184 default (D-C11 IMDCT), 0.0111 exact IMDCT |
| Library sample, 20 files x 24 frames | 16-bit never more than 1 LSB (1 LSB: 1,350 default, 1,110 exact IMDCT of 1,078,272); wide 0.0083 exact IMDCT, **0.0262 default** |
| Library, 59 files x 60 frames | wide 0.0262 default, 0.0101 exact IMDCT; 16-bit never more than 1 LSB |
| Whole chain requantiser -> subband samples, real IMDCT + DCT32 | stress seeds 2^-22.36 / 2^-22.50 / 2^-22.47; library 59 x 24 frames 2^-23.80 (gate 2^-22, D-C11) |
| Pre-gain | unity: words bit-identical; 16384, 27585, 1 / 32768: chain 2^-23.32, 2^-22.52, 2^-24.17 |
| Failure rule, self-test | absent unit, a never-finishing slot, a never-finishing clear: counted silence, flag set; faulty unit caught by the self-test |
| rv32 | DCT32 747 instructions (hot path), 1,609 (scaled path); hot code 4,008 bytes (<= 4,096) |
| rv32 library, 150 frames, stereo (8,700 frames) | DCT32 + glue mean 75.1k, max 79.4k; whole back end (IMDCT + DCT32 + glue) mean 182.1k, p99 207.6k, max 210.4k |
| rv32 library, 150 frames, mono (150 frames, one file) | DCT32 + glue 55.0k; whole back end mean 113.8k, max 122.4k |
| Remaining budget for WP-18 (200k stereo / 150k mono, mean) | about 18k stereo (p99 already over 200k), about 36k mono |
| Mutants | 16 / 16 killed (a mutant that does not build is not counted) |

## 7. Where this disagrees with WP-12, WP-16 or the contract

- **Resolved 2026-12-02 (D-C11 follow-up, `MP3_V2_IMDCT_DERIVATION.md` section 11):** the miss came from the WP-16 pair's +1 on pairs with a zero product, a bias the DCT32 adds in phase; with the floor + ceiling pair the default build gives 0.0125 LSB on the library (59 x 60), 0.0103 on the test sample, 0.0129 on the loud stream, and the whole back end costs 176.5 k per stereo frame (mean; p99 200.3 k). The test now gates the default build at 0.0156. The paragraph below is the WP-17 state.
- **D-C11 is not met in the PCM wide domain (WP-17 state).** With the default (bias-compensated, D-C11) IMDCT the library reaches 0.0262 LSB against the 0.0156 gate (loud synthetic stream 0.0184); with the exact IMDCT build and this DCT32, 0.0101. The DCT32 and glue meet their share; the gate miss comes from WP-16's fast IMDCT. The whole-chain figure that D-C11 was decided on (2^-22 at the subband samples) still holds (worst 2^-22.36), so the two gates disagree: **D-C11 should be reopened** by the owner (exact IMDCT, or the wide gate restated for the fast build). The test reports the miss and gates the default build against a recorded ceiling (0.035 LSB) so it cannot grow silently.
- **DCT32 error is larger than WP-12's direct form.** The factorised core with truncated pairs gives wide 0.0075 LSB on the library with a direct IMDCT, against 0.0069 for WP-12's direct DCT; the difference is the 121 products' rounding, not a defect.
- **Words have a +1/32 word mean** (round half up from Q27, as WP-12 and the unit round); negligible (0.0003 LSB).
- **Budget:** the whole back end averages 182k instructions per stereo frame on 150 library frames (163k on the first 24), p99 207.6k: over the 200k on the loudest frames before WP-18's loop and stats are added. About 540 of the about 590 instructions of glue per stereo slot are `poly_hw.c`'s push and read loops; unrolling them (WP-19) is the largest saving found.
- **Contract:** no change needed; the mono rule (B-1172), the failure rule (M-208) and the self-test (M-209) are implemented as written.

## 8. Not done, open

- Nothing ran on a Pocket; no firmware build includes this code; the unit's timing (4,691 clocks per stereo slot, ABI section 7) against the CPU time of the next slot's DCT32 is not measured (the rv32 counts are instructions with the unit stubbed; the CPU will wait for the unit in every slot [INFERENCE: two DCT32 calls are about 1,400 instructions, below 4,691 clocks]).
- The granule loop, the status codes, the call of the self-test at init/reset and the copy of the counters into `mp3v2_stats_t` are WP-18; the placement of the hot code and an unrolled push/read in `poly_hw.c` are WP-19 decisions (poly_hw.c is shared with the Helix build and was not touched).
- The cache model per frame (plan 3.3 gate) was not run; only the hot code size is checked.

## 9. How to run

```
python3 tools/mp3v2/gen_dct32.py [--check | --stats]      the generated core (and the no-wrap proof)
python3 tools/mp3v2/backend_check.py corpus               PCM in both domains on the WP-08 corpus
python3 tools/mp3v2/backend_check.py library [--frames N] [--files K]     the owner's library (read-only; skipped when absent)
python3 tools/mp3v2/backend_check.py rv32 [--frames N]    instructions per frame, stereo and mono
python3 sim/test_mp3v2_backend_unit.py                    the gates, the failure rule, the self-test, the chain re-run, rv32, 16 mutants (in make test-host)
```
Host C needs `SDKROOT=/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk` (taken automatically, as `tools/mp3_v2/oracle.py` does).
