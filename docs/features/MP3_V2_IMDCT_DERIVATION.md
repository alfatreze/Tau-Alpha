# Mera WP-16: alias reduction, IMDCT, windowing, overlap-add and frequency inversion in fixed point: derivation, formats, error bound (2026-11-26)

**Status: work package WP-16 of `docs/features/MP3_DECODER_V2_PLAN_2026-11-25.md` (row in 5.3), host only.** No firmware image includes this code (`fw2/build.sh` untouched); no RTL, card, VM or fit; nothing ran on a Pocket. **Evidence labels:** **[MEASURED]** run in this session on the host or on the project's RV32IM simulator (`tools/mp3_v2_measure/rvprof.c`); **[DERIVED]** arithmetic from the formulas and stated numbers, checkable by hand; **[READ]** read in the named file; **[INFERENCE]** a judgement not proven by a measurement.

**Provenance (D-C01).** Everything below is derived from the formulas of ISO/IEC 11172-3 Layer III as they are written out in our own float64 model `tools/mp3v2/ref_backend.py` (WP-06, header docstring) and in the WP-12 formats document. The factorisation (sections 2 and 3) is the textbook reduction of an IMDCT to a DCT-IV and of a DCT-IV to a half-length complex DFT, derived here step by step. No existing decoder's back end (Helix, minimp3's `L3_imdct*` / `L3_dct3_9` / `L3_antialias`, or any GPL code) was read. Tables are generated from the formulas by `tools/mp3v2/gen_imdct_tables.py`; the alias coefficients are cross-checked against WP-09's `tables.h` (equal).

**Files.** `fw2/decode/mp3v2/imdct.c`, `imdct.h`, `imdct_tables.h` (generated); `tools/mp3v2/gen_imdct_tables.py`; `tools/mp3v2/imdct_harness.c` (host: the fixed code against an independent float64 direct form); `tools/mp3v2/imdct_rv32.c` (rv32: instructions per call, output checksum); `tools/mp3v2/imdct_check.py` (driver: corpus, random stress, library, rv32); `sim/test_mp3v2_imdct.py` (in `make test-host`, about 35 s).

**API.** `mp3v2_imdct_channel(state, xr[576], meta, sub[18][32])`: one granule of one channel, `xr` as defined by `spectrum.h` (Q4.28, interface order, stereo applied, not alias-reduced; consumed in place), output **subband samples Q5.27 in [slot][subband] layout** (32 contiguous words per time slot, the order the DCT32 reads, plan 3.2). State per channel: `prev[32][18]` Q5.27 plus a 32-bit `wide` mask and a saturation counter (2,312 bytes). `mp3v2_imdct_reset` zeroes it; `MP3V2_GRF_RESET` does the same before the granule.

## 1. Alias reduction

The standard's table `c_i` = -0.6, -0.535, -0.33, -0.185, -0.095, -0.041, -0.0142, -0.0037 gives `cs_i = 1/sqrt(1 + c_i^2)`, `ca_i = c_i/sqrt(1 + c_i^2)` (so `cs_i^2 + ca_i^2 = 1`: each butterfly is a rotation). For every boundary b between subbands b and b+1 and i = 0..7:

    lo = xr[18 b + 17 - i],  up = xr[18 b + 18 + i]
    lo' = lo cs_i - up ca_i,   up' = up cs_i + lo ca_i

Boundaries: all 31 for block types 0, 1, 3; none for pure short blocks; `n_long_sb - 1` for mixed blocks (1, or 3 at MPEG-2.5 8 kHz), as in `ref_backend.py` and WP-12's model. Every `c_i` is negative, so with `|ca_i| = -ca_i`: `lo' = lo cs_i + up |ca_i|`, `up' = up cs_i - lo |ca_i|`. Both magnitudes are below 1, so they are stored as **unsigned Q32** and multiplied by `mulhsu` (signed x unsigned high word, one instruction): section 6.

## 2. The IMDCT is a DCT-IV read with signs

The standard's IMDCT of n points (n = 36 long, 12 short) from N = n/2 spectral values X_k:

    x_i = sum_{k=0}^{N-1} X_k cos( pi/(2n) (2i + 1 + n/2)(2k + 1) ),   i = 0..n-1

Since pi/(2n)(2i+1+N)(2k+1) = (pi/N)(i + 1/2 + N/2)(k + 1/2), define for any integer m

    y(m) = sum_k X_k cos( (pi/N)(m + 1/2)(k + 1/2) )            (y(0..N-1) is the DCT-IV of X)

so **x_i = y(i + N/2)**. Two identities of the cosine extend y beyond 0..N-1: (pi/N)(2N - 1 - m + 1/2)(k + 1/2) = pi(2k+1) - (pi/N)(m+1/2)(k+1/2) gives **y(2N-1-m) = -y(m)**, and adding 2N to m adds pi(2k+1) to the argument: **y(m + 2N) = -y(m)**. Hence [DERIVED, checked by the test for every i]:

- N = 18: x_i = y(i+9) for i = 0..8; x_i = -y(26-i) for i = 9..26; x_i = -y(i-27) for i = 27..35.
- N = 6: x_i = y(i+3) for i = 0..2; x_i = -y(8-i) for i = 3..8; x_i = -y(i-9) for i = 9..11.

Consequence used by the output stage: the first half (overlap-added now) uses only y(N/2..N-1), each value twice (x_i and x_{N-1-i} = -x_i); the second half (stored) uses only y(0..N/2-1), each twice (x_{N+j} = x_{2N-1-j}).

## 3. The DCT-IV through an N/2-point complex DFT

Let M = N/2. Split k into even k = 2m and odd k = N-1-2m (m = 0..M-1), write a_m = X_{2m}, b_m = X_{N-1-2m} and alpha_m(n) = (pi/N)(n + 1/2)(2m + 1/2). For the odd k, (pi/N)(n+1/2)(N - (2m+1/2)) = pi(n+1/2) - alpha_m(n), and cos(pi(n+1/2) - alpha) = (-1)^n sin(alpha) because cos(pi(n+1/2)) = 0 and sin(pi(n+1/2)) = (-1)^n. So

    y(n) = sum_m [ a_m cos alpha_m(n) + (-1)^n b_m sin alpha_m(n) ].

**Even outputs n = 2p:** y(2p) = sum_m (a_m cos beta + b_m sin beta) = Re sum_m v_m e^{-i beta}, with v_m = a_m + i b_m and beta = alpha_m(2p) = (pi/N)(2p+1/2)(2m+1/2) = 2 pi p m / M + (pi/N)(p + m + 1/4).
**Odd outputs n = N-1-2p:** alpha_m(N-1-2p) = pi(2m+1/2) - beta, whose cosine is sin(beta) and sine is cos(beta), and (-1)^n = -1: y(N-1-2p) = sum_m (a_m sin beta - b_m cos beta) = -Im sum_m v_m e^{-i beta}.
Splitting the phase pi(p + m + 1/4)/N as pi(m + 1/8)/N + pi(p + 1/8)/N:

    u_m = v_m e^{-i pi (m + 1/8)/N}                     (pre-twiddle, M complex products)
    U_p = sum_m u_m W_M^{p m},  W_M = e^{-2 pi i/M}      (M-point complex DFT)
    Z_p = U_p e^{-i pi (p + 1/8)/N}                     (post-twiddle)
    y(2p) = Re Z_p,   y(N-1-2p) = -Im Z_p.

With t_p = cos th_p - i sin th_p, th_p = pi(p + 1/8)/N: **y(2p) = Ur cos th_p + Ui sin th_p**, **y(N-1-2p) = Ur sin th_p - Ui cos th_p** (Ur, Ui the parts of U_p). The test checks the whole chain against the direct DCT-IV in float64 (N = 18 and 6, error below 1e-12).

### 3.1 The 3-point DFT

With W = e^{-2 pi i/3} = -1/2 - i sqrt(3)/2: X0 = a + b + c; X1 = a + bW + cW^2 = m - i k (b - c); X2 = m + i k (b - c), where m = a - (b + c)/2 and k = sqrt(3)/2. Written out with d = b - c: X1 = (m_r + k d_i) + i(m_i - k d_r), X2 = (m_r - k d_i) + i(m_i + k d_r). Two real products per 3-point DFT.

### 3.2 The 9-point DFT as 3 x 3 (long blocks, M = 9)

Index m = m1 + 3 m2 and p = p2 + 3 p1 (all digits 0..2). Then p m = m1 p2 + 3 m1 p1 + 3 m2 p2 + 9 m2 p1, so W_9^{pm} = W_9^{m1 p2} W_3^{m1 p1} W_3^{m2 p2}:

    A[m1][p2] = sum_{m2} u[m1 + 3 m2] W_3^{m2 p2}          three 3-point DFTs (one per m1)
    B[m1][p2] = A[m1][p2] W_9^{m1 p2}                       inner twiddles: only m1, p2 in {1, 2}: W_9^1, W_9^2, W_9^2, W_9^4
    U[p2 + 3 p1] = sum_{m1} B[m1][p2] W_3^{m1 p1}           three 3-point DFTs (one per p2)

Short blocks (M = 3) need one 3-point DFT. **Real products per long subband:** pre-twiddle 36, 3-point DFTs 12, inner twiddles 16, post-twiddle and window 72 (below) = 136, against 648 for the direct windowed form.

## 4. Windows, overlap-add, frequency inversion, block types

### 4.1 Windows (the standard's, as in `ref_backend.py`)

- block type 0 (normal): w_i = sin(pi/36 (i + 1/2)), i = 0..35;
- 1 (start): sin(pi/36 (i + 1/2)) for i < 18, 1 for 18..23, sin(pi/12 (i - 18 + 1/2)) for 24..29, 0 for 30..35;
- 3 (stop): 0 for i < 6, sin(pi/12 (i - 6 + 1/2)) for 6..11, 1 for 12..17, sin(pi/36 (i + 1/2)) for 18..35;
- 2 (short): w_i = sin(pi/12 (i + 1/2)), i = 0..11, on each of the three 12-point IMDCTs.
- Mixed blocks: subbands below `n_long_sb` are long subbands with the **normal** window (type 0), the rest short.

### 4.2 Post-twiddle and window as one stage (long blocks)

z_i = w_i x_i, and x_i is +-y(n) with y(n) a combination of (Ur, Ui) of one p (sections 2 and 3), so **z_i = Ur_p A_i + Ui_p B_i** with A_i, B_i = sign_i w_i (cos th_p, sin th_p) or sign_i w_i (sin th_p, -cos th_p): two products per output, 72 per subband. Following the two maps, each p feeds exactly four outputs: **q and 17-q** (the half that is overlap-added now, one y value) and **18+q and 35-q** (the stored half, the other y value), with q = Q[p] = 8, 6, 4, 2, 0, 1, 3, 5, 7 for p = 0..8. The table `mp3v2_post18[type][p][4][2]` holds (A, B) in that order for types 0, 1, 3 (864 bytes); the generator asserts that every output index is reached by exactly the p it is filed under.

### 4.3 Short blocks

Window w (0..2) of a short subband takes the six lines x[3k + w] (interface order: index 18 sb + 3 k + w) through the 6-point DCT-IV (section 3, M = 3) and the 12-point output map; its windowed 12 values land at z[6 + 6w .. 17 + 6w], summed where windows overlap. So: z[0..5] = 0; z[6..11] = w0[0..5]; z[12..17] = w0[6..11] + w1[0..5]; z[18..23] = w1[6..11] + w2[0..5]; z[24..29] = w2[6..11]; z[30..35] = 0.

### 4.4 Overlap-add, frequency inversion, state

out_i = z_i + prev_i (i = 0..17), then prev_i = z_{18+i}; in every odd subband every odd sample is negated (out only; prev is stored as computed and negated when it is emitted, which is the same). Output to `sub[i][sb]`. RESET zeroes prev before the granule; ZERO means a zero spectrum (`xr` not read): every subband emits its tail and stores zeros.

### 4.5 Zero-band skipping, and why it is exact

`nz_lines` is an upper bound (spectrum.h). With sbz = ceil(nz_lines / 18) subbands holding lines below the bound, a boundary b < nb is a no-op unless subband b holds a nonzero line (b < sbz), so nb := min(nb, sbz); the boundary nb-1 can carry energy into subband nb, so the IMDCT runs on subbands < lim = max(sbz, nb + 1 if nb > 0); every subband from lim up is all zero after alias reduction. **A subband whose 18 inputs are all zero is always routed to the zero path** (emit prev, store zeros), in both builds, and so is a zero alias pair. On a zero input the full computation gives z = 0 exactly in the exact arithmetic; in the default arithmetic the +1 bias compensation (section 6) would turn 0 into 1 LSB, which is why the zero routing is part of the algorithm and not an optimisation. Then skipping a subband or a boundary above the bound is the same operation as computing it: **the test compares the skipping build with `MP3V2_IMDCT_NO_SKIP=1` (no nz_lines limit, ZERO flag computed as an explicit zero spectrum) bit for bit** on all corpus streams and 6,000 random granule-channels with loose bounds, ZERO granules carrying garbage in `xr`, and RESET granules: equal, for both arithmetics [MEASURED].

## 5. Number formats and the no-wrap proofs

### 5.1 Block scale per subband

Every intermediate is a fixed linear function of the subband's 18 inputs; its largest magnitude for |x_k| <= L is L times the L1 norm of its row. **Exact L1 norms (per unit input bound) [DERIVED: computed in float64 by probing each stage of the factorisation with unit inputs]:**

| Intermediate | long (N = 18) | short (N = 6) |
|---|---|---|
| pre-twiddled u (each part) | 1.411 | 1.387 |
| first 3-point DFT outputs A | 3.883 | (U below) |
| b - c inside the first / second 3-point DFTs | 2.731 / 7.696 | 2.726 |
| twiddled B | 3.855 | |
| DFT outputs U | 11.449 | 3.790 |
| DCT-IV outputs y (and windowed z, |w| <= 1) | 11.759 | 3.920 |

The scan `m = OR over the subband of (x ^ (x >> 31))` (at least |x| - 1 for every line, 4 instructions per line unrolled) gives the **block scale s**: the smallest s with m >> s < 2^27, i.e. every |x| / 2^s <= 0.5 full scale; m = 0 routes to the zero path, s <= 4 always (|x| < 2^31). **s = 0 on all but 1 of 91,548 nonzero subbands** sampled from the library (10 of the 59 files x 100 frames; pre-alias magnitudes) [MEASURED].

### 5.2 s = 0: every value in Q28, with a plain overlap add

All intermediates are integers v 2^28 of the exact value v (inputs |x| <= 0.5). Each Q31-coefficient product is taken as the **high word** (a 32-bit shift), so a product keeps Q28 only if its multiplicand is doubled first: the pre-twiddle multiplies 2x (Q29 integers, |2x| <= 2^28), the inner twiddles 2A, the 3-point DFT's k-product 2d. The largest doubled value is 2 x 7.696 x 0.5 = 7.70 < 8 (the second DFT's b - c), so **every int32 intermediate is below 2^31 by at least 0.3 x 2^28 integer units**, far more than the accumulated rounding (at most a few tens of units, 5.3) [DERIVED]. U <= 5.73. The post stage multiplies U (Q28) by the Q31 coefficient and keeps the high word: **z in Q27 directly**, |z| <= 11.76 x 0.5 = 5.88 < 2^29.56 / 2^27 [DERIVED]. A stored prev from the same path obeys the same bound, so **out = z + prev < 2^30.6 cannot wrap**: the hot path uses a plain add, no saturation. Short blocks: two windows overlap, |z| <= 2 x 3.92 x 0.5 = 3.92 [DERIVED].

### 5.3 s > 0 (loud subbands) and the `wide` state

The pre-twiddle multiplies x itself by the coefficients scaled by 2^(1-s) (rounded; |coefficient error| <= 1/2, i.e. <= 1/4 LSB of the result), which yields u of x / 2^s in Q28: the same bounds hold, and the rest of the computation is unchanged. The z values (Q27 of the scaled input) are then multiplied by 2^s with **symmetric saturation** at +-(2^31-1) (counted), overlap-added with a saturating add, and the subband's bit in `wide` is set: its stored prev may now exceed 2^30, so the next granule of that subband also takes the saturating finish even if it has s = 0. Saturation can happen only where a subband sample exceeds 16 full scale (the Q5.27 range); a symmetric clamp never produces -2^31, so the inversion's negation never overflows [MEASURED with UBSan, trapping, on stress spectra at the format's limit, 8 full scale per line: 901 saturations counted, no undefined behaviour, minimum output -2^31 + 1].

### 5.4 Alias reduction

Default arithmetic: the pair is taken fast only if |lo|, |up| < 2^30 (one add-or-compare on both); then |lo'| <= 2^30 (cs + |ca|) + 1 <= 1.515 x 2^30 < 2^31: no wrap [DERIVED]. Otherwise (a line above 4 full scale) the exact form: both 64-bit products, rounded once by 31 bits, saturated (counted). Formats: Q4.28 in and out, in place.

### 5.5 64-bit accumulators

Every exact sum is of at most two 32 x 32 products: |a b + c d| < 2^63 for any int32 operands. No accumulator can wrap for any input.

## 6. Arithmetic: two products per value, rounded or bias-compensated

- **Single products** (the 3-point DFT's k-products): exact 64-bit product, rounded once at bit 32 (`mul`, `mulh`, take bit 31 of the low word: 4 instructions).
- **Sums of two products on the hot path** (alias butterflies, long and short pre-twiddles, inner twiddles, post-twiddle x window), selected at build time:
  - **default (fast):** two truncating high words plus 1: floor(ab/2^32) + floor(cd/2^32) + 1. Each floor loses [0, 1) LSB, mean 1/2 when the low bits are spread, so the sum's error lies in (-1, +1] LSB with mean 0: **this is WP-12's "mulh with the bias added back"** (formats document 3.6), not the forbidden uncompensated truncation. The alias `up'` is a difference of two floors: no constant needed. 4 instructions per pair.
  - **`MP3V2_IMDCT_EXACT=1`:** both products exact, summed in 64 bits, rounded once (10 instructions per pair).
- **The halving in the 3-point DFT** is (b + c + 1) >> 1 (round half up, 1/2 LSB).
- **Rare paths** (s > 0 finish, the exact alias pair, saturation) use exact sums and symmetric saturation in both builds.
- **Bias measured [MEASURED]:** mean error before the frequency inversion (so a bias cannot cancel between inverted and plain samples) on dense spectra (every line nonzero, 300 granules): **+1.70e-9 = 2^-29.1** default, +8.9e-10 exact; removing the +1 (a mutant) gives -1.08e-8 and fails the gate of 2^-28. 1.7e-9 of full scale is 6e-5 of a 16-bit LSB.

**Analytic worst-case bound, s = 0, default arithmetic [DERIVED, loose: every error at its extreme and aligned]:** pre-twiddle 1 LSB28; first 3-point DFT outputs <= 6.5 LSB28 (sum of three, halving 1/2, k x 4 + 1/2); inner twiddles <= 1.41 x 6.5 + 1 = 10.2; second 3-point DFT <= 35.4 LSB28; post stage (|A| + |B| <= 1, Q28 to Q27) <= 17.7 + 1 = 18.7 LSB27 = 1.39e-7 per z; overlap sum of two: **<= 2.8e-7 = 2^-21.8**, and 2^s times that for scaled subbands. The exact arithmetic halves most terms. The measured maxima (section 7) are 8 to 30 times below this bound; the gate is on the measurements.

## 7. Accuracy [MEASURED]

Stage = alias reduction + IMDCT + window + overlap-add + frequency inversion, the fixed code against the float64 direct form of section 2 (O(n^2), the standard's windows, own overlap state) fed with the same Q4.28 input. The direct form equals `ref_backend.py` to below 1e-12 on 8 corpus streams (all granules). Full scale = 1.0 (the standard's scale).

| Data | default: max (rms) | exact: max | sat |
|---|---|---|---|
| WP-08 corpus, 27 streams (MPEG-1/2/2.5, mono/stereo/joint, all block types, mixed) | **2^-24.14** | 2^-25.19 | 0 |
| Random stress, 3 x 2,000 granule-channels (lines up to 1.6 FS, log-weighted loudness, legal switching, mixed 2 and 4, RESET, ZERO) | **2^-22.86** (1.2e-8) | 2^-23.10 | 0 |
| Dense spectra (every line nonzero, long types 0/1/3) | 2^-24.58 | 2^-25.06 | 0 |
| **The owner's library, 59 files x 150 frames (35,100 granule-channels: 33,554 normal, 403 start, 723 short, 420 stop)** | **2^-23.83** (8.1e-9) | 2^-24.32 (5.2e-9) | 0 |

**Gate 2^-22: met everywhere**, by 0.86 bit on the stress spectra (where loud subbands take s = 1 or 2 and the error scales by 2^s) and by 1.8 to 2.1 bits on the library and corpus.

## 8. Cost on rv32im [MEASURED: `riscv-none-elf-gcc` 15.2, `-march=rv32im -mabi=ilp32 -O2`, the firmware's flags; instructions retired per `mp3v2_imdct_channel` call, rdinstret]

| Case | default | exact |
|---|---|---|
| one full-band long granule-channel (32 nonzero subbands) | 33,909 | 57,734 |
| one full-band short granule-channel | 24,428 | 39,500 |
| one full-band loud long granule-channel (every subband s = 2) | 60,564 | |
| all-zero granule-channel (32 tails) | 4,042 | |
| **library, stereo frame (4 calls; 8,700 frames)** | **mean 106,956, p99 132,452, max 135,300** | mean 177,760, p99 223,293, max 235,584 |
| **library, mono frame (2 calls; 1 file, 150 frames)** | **mean 58,765, max 67,386** | mean 102,634 |

Per active long subband the hot path costs about 830 instructions (136 `mulh`, 159 loads of which 98 coefficients, 59 stores, about 240 adds/shifts) plus the 72-instruction scan; alias reduction about 27 per butterfly (16 per boundary); the library averages 24.3 subbands below the nz bound per granule-channel.
**Budget share for WP-17 [DERIVED]:** the plan's back-end gate is stereo <= 200 k and mono <= 150 k instructions per frame; this stage takes **107 k (stereo mean; 132 k at p99)** and **59 k (mono)**, leaving **about 93 k stereo / 91 k mono on average (68 k stereo at p99)** for the DCT32, the unit glue and the pushes. The review's estimate for this stage was about 62 k per stereo frame (Helix as shipped: 70 k model cycles): this implementation is **1.7 times that estimate**.
**Code and tables [MEASURED]:** 12,261 bytes of `.text` + `.rodata` for the whole file; the hot path (`long_fast` 2,984 + `mp3v2_imdct_channel` 948 + `zero_sb` 116 bytes) is **4,064 bytes, inside the 4 KiB I$ by 32 bytes** (plan 3.3 rule 1; the test fails above 4,096); `alias` 608 B; hot tables 1,016 B (post 864, pre 72, twiddles 24, alias 64). The rare paths (`long_sb`, `short_sb`, `finish`, 3.7 KB) are candidates for the cold image (plan 3.2). Whether two hot functions share an I$ index depends on the final link order (P4; `sim/test_p2_icache.py` method) and is not checked here.

## 9. Where this deviates from WP-12, with the evidence

1. **"Every product 32x32->64, accumulated in 64 bits, rounded once" (the brief's reading of WP-12):** the default build does this only for single products and the rare paths; **sums of two products on the hot path use two high words plus a +1 bias compensation**, which WP-12's own text (formats document 3.6) allows when the stage error is shown in a harness. Reason [MEASURED]: the fully exact form costs **177.8 k instructions per stereo frame for this stage alone** (library mean; 223 k at p99), which leaves **22 k** for the DCT32 and glue under the 200 k gate, i.e. it cannot meet the plan's gate; the bias-compensated form costs 107 k. Cost of the choice: 1.0 to 1.1 bits of stage accuracy (library 2^-23.83 against 2^-24.32; stress 2^-22.86 against 2^-23.10) and a bias of 2^-29.1. **Owner/coordinator decision needed** (the exact build stays available as `MP3V2_IMDCT_EXACT=1`, tested by the same gates).
2. **WP-12's per-stage budget (formats document section 5: alias 2^-26 + IMDCT/window/overlap/inversion 2^-24)** is **not met** by either arithmetic on the stress spectra (2^-22.86 / 2^-23.10) and **not met by the default arithmetic on the library (2^-23.83, 0.17 bit over)**; the exact one meets it on the library (2^-24.32) and the corpus. WP-12's figures came from a direct form with 648 exact products per subband (2^-26.53 on the library), which costs about 4,000 instructions per subband [DERIVED]. **The brief's gate for this package, 2^-22, is met.** [INFERENCE, not measured] For WP-12's whole-chain gate (requantiser output to subband samples <= 2^-22): on the library the chain was 2^-25.05 with the direct form, so with this stage it should stay near 2^-23.5; on WP-12's stress chain (2^-22.77 with the direct form, the requantiser dominating) adding this stage's 2^-22.86 worst case could reach about 2^-21.8 if the two worst cases coincide. This needs WP-12's `fixed_model random` chain re-run with this IMDCT plugged in (not done here: WP-12's tool is not modified by this package).
3. **IMDCT coefficients "Q28, wrap-free" (the direct form's rule):** the factorisation uses **Q31 coefficients** with int32 intermediates; wrap-freedom comes from the block scale s (section 5) instead of from coefficient headroom, and is proven per intermediate (section 5.2) and exercised with UBSan at the format's limit.
4. **Subband samples Q5.27, saturation points, the interface:** unchanged. The output layout is [slot][subband] (plan 3.2), where WP-12's model used [subband][slot] internally.

## 10. Not done, open

- Nothing ran on a Pocket; no firmware build includes this code; no cycle counts with the cache model per frame (the rv32 harness's own copies and checksum pollute the cache figures; WP-05's profiler A/B of the layout is still owed by P3).
- WP-12's chain re-run with this stage (section 9.2) and the PCM wide-domain figure through the unit model: WP-17.
- The rare paths' cost on loud material is measured only on synthetic data (60.6 k per full-band s = 2 granule-channel); the library sample exercises them once in 91,548 nonzero subbands.
- Mixed blocks next to start/stop blocks: covered by the random stress data against the float64 direct form only (the oracle is not a safe reference there, WP-06).
- Further speed: the hot path is compiler output from C; the floor of this factorisation is about 500 instructions per subband [DERIVED: 136 products + about 100 adds + 98 coefficient loads + 72 loads/stores of data and state], so up to 1.6x is left for hand scheduling or a factorisation with fewer coefficient loads, if WP-17 runs short.

## 11. How to run

```
python3 tools/mp3v2/gen_imdct_tables.py [--check]          the coefficient header from the formulas
python3 tools/mp3v2/imdct_check.py corpus                  stage error per WP-08 corpus stream
python3 tools/mp3v2/imdct_check.py random [--seed S] [--granules N] [--peak A]
python3 tools/mp3v2/imdct_check.py library [--granules FRAMES] [--exact]   the owner's library (read-only; skipped if absent): error and rv32 counts per frame
python3 sim/test_mp3v2_imdct.py                            the gates, the rv32 counts and 15 mutants (about 35 s; in make test-host)
```
Host C needs `SDKROOT=/Library/Developer/CommandLineTools/SDKs/MacOSX26.5.sdk` (taken automatically, as `tools/mp3_v2/oracle.py` does).
