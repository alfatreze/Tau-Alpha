// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera (MP3 decoder v2), WP-16: alias reduction, IMDCT, windowing, overlap-add, frequency inversion. Own code (Tau Alpha).
 * Derived from the formulas of ISO/IEC 11172-3 Layer III and our float64 model (tools/mp3v2/ref_backend.py); no other decoder's code was read.
 * The derivation, the format of every intermediate, the no-wrap proofs and the error bound: docs/specs/features/mera/MP3_V2_IMDCT_DERIVATION.md (section numbers below).
 *
 * Arithmetic (WP-12, docs/specs/features/mera/MP3_V2_FIXED_POINT_FORMATS.md 3.6; derivation section 6):
 *   - every int32 intermediate is proven wrap-free (section 5) or saturated symmetrically at +-(2^31-1) and counted;
 *   - single products are exact 32x32->64 products rounded once (rh1);
 *   - sums of two products on the hot path (alias butterflies, pre-twiddles, inner twiddles, post-twiddle x window) are, by default, the floor of
 *     one product minus the floor of the other product negated, i.e. floor + ceiling: the two roundings cancel on average (mean error 0, |error| < 1 LSB),
 *     two zero products give exactly 0 and one zero product leaves a lone floor or ceiling (D-C11 follow-up, derivation section 6: the earlier "two
 *     floors + 1" turned zero lines into a bias that is the same in every subband, which the DCT32 sums in phase, and missed the PCM wide gate);
 *     WP-12 3.6 allows a compensated truncation when the stage error is shown (it is, sim/test_mp3v2_imdct.py); MP3V2_IMDCT_EXACT=1 forms every such
 *     sum exactly in 64 bits and rounds once instead (measured in the derivation note, section 8);
 *   - the rare paths (long_sb and short_sb: a block scale s > 0, where every error is multiplied by 2^s, or a wide overlap state; the exact alias pair;
 *     saturation) use exact 64-bit sums rounded once in both builds (long_fast and short_fast, s = 0, use the default pair).
 * A zero subband or a zero alias pair is taken by the zero path (a shortcut: both arithmetics give exactly zero for a zero input anyway).
 * Test-only switch: MP3V2_IMDCT_NO_SKIP=1 ignores nz_lines and the ZERO flag's shortcut (every subband and boundary is computed) so the test can compare the
 * skipping path with the full one bit for bit. */
#include "imdct.h"
#include "imdct_tables.h"
#include "mera_stages.h"

#ifndef MP3V2_IMDCT_NO_SKIP
#define MP3V2_IMDCT_NO_SKIP 0
#endif
#ifndef MP3V2_IMDCT_EXACT
#define MP3V2_IMDCT_EXACT 0
#endif

/* B-1221: long_fast and short_fast are scheduled with GCC's generic-ooo tuning (rv32 builds only). The default (rocket) model lets a mulh result or a load
 * feed the very next instruction, which the VexRiscv pays 2 cycles for (B-1213); generic-ooo's latencies spread the products and loads apart. Scheduling only: the
 * instructions compute the same values, so the output is bit-identical (cycle model: long_fast -12 %; on mp3v2_imdct_channel it turned /18 into a divide, so not
 * there). The other tunings tried (sifive-3/5/7, p400, p600, xiangshan-nanhu, thead-c906, size) did less. */
#if defined(__riscv)
#define MP3V2_TUNE __attribute__((target("tune=generic-ooo")))
#else
#define MP3V2_TUNE
#endif

#define QMAX   MP3V2_QMAX
#define T0BITS 27            /* the unscaled path takes a subband whose inputs are all |x| <= 2^27 (0.5 full scale in Q4.28); section 5.1 */

/* round(a b / 2^32): mul + mulh, the rounding bit is bit 31 of the low word (4 instructions) */
static inline int32_t rh1(int32_t a, int32_t b)
{
    int64_t p = (int64_t)a * b;
    return (int32_t)((uint32_t)(p >> 32) + ((uint32_t)p >> 31));
}

/* round((a b + c d) / 2^32): both products exact, summed in 64 bits, rounded once (10 instructions) */
static inline int32_t rh2(int32_t a, int32_t b, int32_t c, int32_t d)
{
    int64_t p = (int64_t)a * b, q = (int64_t)c * d;
    uint32_t pl = (uint32_t)p, ql = (uint32_t)q, lo = pl + ql;
    return (int32_t)((uint32_t)(p >> 32) + (uint32_t)(q >> 32) + (lo < pl) + (lo >> 31));
}

static inline int32_t mulh(int32_t a, int32_t b) { return (int32_t)(((int64_t)a * b) >> 32); }
static inline int32_t mulhsu(int32_t a, uint32_t b) { return (int32_t)(((int64_t)a * (int64_t)b) >> 32); }

/* (a b + c d) / 2^32 on the hot path: exact-rounded, or floor(a b) - floor(-c d) = floor + ceiling (error in (-1, +1) LSB, mean 0, exactly 0 when both
 * products are 0; section 6). Callers pass c as a value whose negation cannot overflow (every hot-path operand is below 2^31 in magnitude, section 5). */
#if MP3V2_IMDCT_EXACT
#define PAIR(a, b, c, d) rh2((a), (b), (c), (d))
#else
#define PAIR(a, b, c, d) ((int32_t)((uint32_t)mulh((a), (b)) - (uint32_t)mulh(-(c), (d))))
#endif

/* round(v / 2^sh), saturated symmetrically to int32 (counted) */
static inline int32_t rsat(int64_t v, int sh, uint32_t *sat)
{
    v = (v + ((int64_t)1 << (sh - 1))) >> sh;
    if (v > QMAX) { (*sat)++; return QMAX; }
    if (v < -QMAX) { (*sat)++; return -QMAX; }
    return (int32_t)v;
}

static inline int32_t sat64(int64_t v, uint32_t *sat)
{
    if (v > QMAX) { (*sat)++; return QMAX; }
    if (v < -QMAX) { (*sat)++; return -QMAX; }
    return (int32_t)v;
}

static inline int32_t addsat(int32_t a, int32_t b, uint32_t *sat)
{
    int64_t v = (int64_t)a + b;
    if (v > QMAX) { (*sat)++; return QMAX; }
    if (v < -QMAX) { (*sat)++; return -QMAX; }
    return (int32_t)v;
}

void mp3v2_imdct_reset(mp3v2_imdct_state_t *st)
{
    for (int sb = 0; sb < 32; sb++)
        for (int i = 0; i < 18; i++) st->prev[sb][i] = 0;
    st->wide = 0;
}

/* ---- section 1: alias reduction over nb subband boundaries, Q4.28 in place */
MP3V2_SMALL __attribute__((noinline)) static void alias(int32_t *x, int nb, uint32_t *sat)
{
    for (int b = 0; b < nb; b++) {
        int32_t *lo = x + 18 * b + 17, *up = x + 18 * b + 18;
        for (int i = 0; i < 8; i++) {
            int32_t l = lo[-i], u = up[i];
            if ((l | u) == 0) continue;                               /* zero pair: zero out (section 6) */
#if !MP3V2_IMDCT_EXACT
            if ((((uint32_t)l + 0x40000000u) | ((uint32_t)u + 0x40000000u)) < 0x80000000u) {
                /* |l|, |u| < 2^30: lo' = l cs + u |ca| = floor(l cs) - floor(-u |ca|), up' = u cs - l |ca| (floor minus floor): no bias, a zero line exact;
                 * |out| < 1.52 x 2^30 (5.4) */
                uint32_t cs = mp3v2_aa_cs_u32[i], ca = mp3v2_aa_ca_u32[i];
                lo[-i] = (int32_t)((uint32_t)mulhsu(l, cs) - (uint32_t)mulhsu(-u, ca));
                up[i] = (int32_t)((uint32_t)mulhsu(u, cs) - (uint32_t)mulhsu(l, ca));
                continue;
            }
#endif
            int32_t cs = mp3v2_aa_cs[i], ca = mp3v2_aa_ca[i];
            lo[-i] = rsat((int64_t)l * cs - (int64_t)u * ca, 31, sat);
            up[i] = rsat((int64_t)u * cs + (int64_t)l * ca, 31, sat);
        }
    }
}

/* ---- section 3.1: the 3-point DFT in place, (a, b, c) -> (X0, X1, X2), W = exp(-2 pi i / 3). Inputs bounded so that 2(b - c) fits (section 5). */
static inline void dft3(int32_t *re, int32_t *im, int a, int b, int c)
{
    int32_t sr = re[b] + re[c], si = im[b] + im[c], dr = re[b] - re[c], di = im[b] - im[c];
    int32_t mr = re[a] - ((sr + 1) >> 1), mi = im[a] - ((si + 1) >> 1);
    int32_t kr = rh1(2 * dr, mp3v2_k3[0]), ki = rh1(2 * di, mp3v2_k3[0]);
    re[a] += sr; im[a] += si;
    re[b] = mr + ki; im[b] = mi - kr;
    re[c] = mr - ki; im[c] = mi + kr;
}

/* B = A exp(-2 pi i k / 9) for the table entry j (k = 1, 2, 4 for j = 0, 1, 2), output in the same format: products of 2A at 2^32;
 * exact (a constant after inlining): the rare path's exact sums */
static inline void twiddle(int32_t *re, int32_t *im, int idx, int j, int exact)
{
    int32_t c = mp3v2_tw9[2 * j], s = mp3v2_tw9[2 * j + 1], ar = 2 * re[idx], ai = 2 * im[idx];
    re[idx] = exact ? rh2(ar, c, ai, s) : PAIR(ar, c, ai, s);
    im[idx] = exact ? rh2(ai, c, -ar, s) : PAIR(ai, c, -ar, s);
}

/* ---- section 3.2: 9-point complex DFT in place, index m = m1 + 3 m2 in, U[p] at 3 (p mod 3) + p / 3 out */
static inline void dft9(int32_t *re, int32_t *im, int exact)
{
    dft3(re, im, 0, 3, 6); dft3(re, im, 1, 4, 7); dft3(re, im, 2, 5, 8);
    twiddle(re, im, 4, 0, exact); twiddle(re, im, 7, 1, exact); twiddle(re, im, 5, 1, exact); twiddle(re, im, 8, 2, exact);
    dft3(re, im, 0, 1, 2); dft3(re, im, 3, 4, 5); dft3(re, im, 6, 7, 8);
}

/* the zero subband: the IMDCT output is 0, so the subband emits its overlap tail and stores zeros */
MP3V2_HOT("i3") __attribute__((noinline)) static void zero_sb(mp3v2_imdct_state_t *st, int sb, int32_t sub[18][32])
{
    int32_t *pv = st->prev[sb];
    int32_t m = (sb & 1) ? -1 : 0;
    for (int i = 0; i < 18; i += 2) {
        sub[i][sb] = pv[i];
        sub[i + 1][sb] = (pv[i + 1] ^ m) - m;
        pv[i] = 0; pv[i + 1] = 0;
    }
    st->wide &= ~(1u << sb);
}

/* one p of the unscaled post stage (section 4.2): (ur, ui) = U[p] -> outputs q, 17-q (overlap-added into sub) and 18+q, 35-q (stored), q = Q[p];
 * of q and 17-q the odd one is inverted (frequency inversion: odd samples of odd subbands; nm = -1 there, 0 elsewhere). The table holds (A, -B), so
 * ur A + ui B = PAIR(ur, A, -ui, -B) and the fast form needs no negation (floor(ur A) - floor(ui (-B))). */
#define POST_FAST(p, ur_, ui_) do {                                                                       \
        const int32_t *c_ = pc + 8 * (p);                                                                \
        const int q_ = mp3v2_q18[p];                                                                     \
        int32_t o0_ = PAIR(ur_, c_[0], -ui_, c_[1]) + pv[q_], o1_ = PAIR(ur_, c_[2], -ui_, c_[3]) + pv[17 - q_]; \
        if (q_ & 1) o0_ = (o0_ ^ nm) - nm; else o1_ = (o1_ ^ nm) - nm;                                      \
        col[32 * q_] = o0_; col[32 * (17 - q_)] = o1_;                                                    \
        pv[q_] = PAIR(ur_, c_[4], -ui_, c_[5]); pv[17 - q_] = PAIR(ur_, c_[6], -ui_, c_[7]);                \
    } while (0)

/* ---- the hot path: one long subband with s = 0 and a narrow overlap state (sections 3.3 and 5.2). The 9-point DFT is evaluated column by column
 * (pre-twiddle + first 3-point DFTs + inner twiddles per m1, then second 3-point DFTs + post stage per p2) so few values are live at once. */
MP3V2_HOT("i1") MP3V2_TUNE __attribute__((noinline)) static void long_fast(mp3v2_imdct_state_t *st, const int32_t *x, int t, int sb, int32_t sub[18][32])
{
    int32_t br[9], bi[9];                                            /* B[m1][p2] at 3 p2 + m1 */
    const int32_t *pt = mp3v2_pre18;
#pragma GCC unroll 3
    for (int m1 = 0; m1 < 3; m1++) {
        int32_t r[3], i3[3];
#pragma GCC unroll 3
        for (int n2 = 0; n2 < 3; n2++) {                             /* u_m, m = m1 + 3 n2: (x[2m] + i x[17-2m]) exp(-i pi (m + 1/8)/18), Q28 from 2x */
            int m = m1 + 3 * n2;
            int32_t a = 2 * x[2 * m], b = 2 * x[17 - 2 * m], c = pt[2 * m], sn = pt[2 * m + 1];
            r[n2] = PAIR(a, c, b, sn);
            i3[n2] = PAIR(b, c, -a, sn);
        }
        dft3(r, i3, 0, 1, 2);
        if (m1 == 1) { twiddle(r, i3, 1, 0, 0); twiddle(r, i3, 2, 1, 0); }    /* W9^1, W9^2 */
        if (m1 == 2) { twiddle(r, i3, 1, 1, 0); twiddle(r, i3, 2, 2, 0); }    /* W9^2, W9^4 */
        for (int p2 = 0; p2 < 3; p2++) { br[3 * p2 + m1] = r[p2]; bi[3 * p2 + m1] = i3[p2]; }
    }
    int32_t *pv = st->prev[sb], *col = &sub[0][sb];
    int32_t nm = (sb & 1) ? -1 : 0;
    const int32_t *pc = mp3v2_post18 + 72 * t;
#pragma GCC unroll 3
    for (int p2 = 0; p2 < 3; p2++) {
        int32_t r[3] = { br[3 * p2], br[3 * p2 + 1], br[3 * p2 + 2] }, i3[3] = { bi[3 * p2], bi[3 * p2 + 1], bi[3 * p2 + 2] };
        dft3(r, i3, 0, 1, 2);                                        /* U[p2 + 3 p1] = (r[p1], i3[p1]) */
        POST_FAST(p2, r[0], i3[0]); POST_FAST(p2 + 3, r[1], i3[1]); POST_FAST(p2 + 6, r[2], i3[2]);
    }
    st->wide &= ~(1u << sb);
}

/* the scaled / wide finish (section 5.3): z (36 values, Q27 of x / 2^s, |z| < 2^30) -> z 2^s saturated, overlap-added with saturation,
 * inverted, stored. 32-bit arithmetic only: z <= QMAX >> s shifts without overflow; a wrapped add is detected by the sign rule. */
static inline int32_t shlsat(int32_t v, int s, int32_t lim, uint32_t *sat)
{
    if (v > lim) { (*sat)++; return QMAX; }
    if (v < -lim) { (*sat)++; return -QMAX; }
    return (int32_t)((uint32_t)v << s);
}

static inline int32_t addsat32(int32_t a, int32_t b, uint32_t *sat)
{
    int32_t r = (int32_t)((uint32_t)a + (uint32_t)b);
    if ((((a ^ r) & (b ^ r)) < 0) | (r == -QMAX - 1)) { (*sat)++; r = a < 0 ? -QMAX : QMAX; }
    return r;
}

MP3V2_SMALL __attribute__((noinline)) static void finish(mp3v2_imdct_state_t *st, const int32_t *z, int s, int sb, int32_t sub[18][32])
{
    uint32_t *sat = &st->sat;
    int32_t *pv = st->prev[sb], *col = &sub[0][sb];
    int32_t nm = (sb & 1) ? -1 : 0, lim = QMAX >> s;
    for (int i = 0; i < 18; i++) {
        int32_t o = addsat32(shlsat(z[i], s, lim, sat), pv[i], sat);
        if (i & 1) o = (o ^ nm) - nm;
        col[32 * i] = o;
        pv[i] = shlsat(z[18 + i], s, lim, sat);
    }
    if (s) st->wide |= 1u << sb; else st->wide &= ~(1u << sb);
}

/* ---- sections 3 and 4: one long subband (18 lines, window type index t = 0, 1, 2 for block types 0, 1, 3), block scale s (section 5.1); the rare path:
 * exact sums (rh2) in both builds */
MP3V2_SMALL __attribute__((noinline)) static void long_sb(mp3v2_imdct_state_t *st, const int32_t *x, int t, int s, int sb, int32_t sub[18][32])
{
    int32_t re[9], im[9];
    const int32_t *pt = mp3v2_pre18;
    if (s == 0) {
#pragma GCC unroll 9
        for (int m = 0; m < 9; m++) {                               /* u = (x[2m] + i x[17-2m]) exp(-i pi (m + 1/8)/18), Q28 from 2x (Q29) */
            int32_t a = 2 * x[2 * m], b = 2 * x[17 - 2 * m], c = pt[2 * m], sn = pt[2 * m + 1];
            re[m] = rh2(a, c, b, sn);
            im[m] = rh2(b, c, -a, sn);
        }
    } else {
        int sc = s - 1;                                             /* x / 2^s: coefficients scaled by 2^(1-s) (rounded), x used as is (section 5.1) */
        int32_t rb = sc ? 1 << (sc - 1) : 0;
        for (int m = 0; m < 9; m++) {
            int32_t a = x[2 * m], b = x[17 - 2 * m], c = (pt[2 * m] + rb) >> sc, sn = (pt[2 * m + 1] + rb) >> sc;
            re[m] = rh2(a, c, b, sn);
            im[m] = rh2(b, c, -a, sn);
        }
    }
    dft9(re, im, 1);
    const int32_t *pc = mp3v2_post18 + 72 * t;
    {
        int32_t z[36];
        for (int p = 0; p < 9; p++, pc += 8) {
            int k = 3 * (p % 3) + p / 3, q = mp3v2_q18[p];
            int32_t ur = re[k], ui = im[k];
            z[q] = rh2(ur, pc[0], -ui, pc[1]); z[17 - q] = rh2(ur, pc[2], -ui, pc[3]);          /* table (A, -B): see POST_FAST */
            z[18 + q] = rh2(ur, pc[4], -ui, pc[5]); z[35 - q] = rh2(ur, pc[6], -ui, pc[7]);
        }
        finish(st, z, s, sb, sub);
    }
}

/* ---- section 4.3: one short subband: three 12-point IMDCTs (6-point DCT-IV each), windowed, placed at 6 + 6 w and summed; the rare path: exact sums */
MP3V2_SMALL __attribute__((noinline)) static void short_sb(mp3v2_imdct_state_t *st, const int32_t *x, int s, int sb, int32_t sub[18][32])
{
    int32_t z[36];
    for (int j = 0; j < 36; j++) z[j] = 0;
    for (int w = 0; w < 3; w++) {
        int32_t re[3], im[3];
        for (int m = 0; m < 3; m++) {                                /* line k of window w is x[3k + w] (interface order) */
            int32_t c = mp3v2_pre6[2 * m], sn = mp3v2_pre6[2 * m + 1];
            if (s == 0) {
                int32_t a = 2 * x[3 * (2 * m) + w], b = 2 * x[3 * (5 - 2 * m) + w];
                re[m] = rh2(a, c, b, sn);
                im[m] = rh2(b, c, -a, sn);
            } else {
                int sc = s - 1;
                int32_t rb = sc ? 1 << (sc - 1) : 0, a = x[3 * (2 * m) + w], b = x[3 * (5 - 2 * m) + w];
                c = (c + rb) >> sc; sn = (sn + rb) >> sc;
                re[m] = rh2(a, c, b, sn);
                im[m] = rh2(b, c, -a, sn);
            }
        }
        dft3(re, im, 0, 1, 2);
        int32_t *zw = z + 6 + 6 * w;
        const int32_t *pc = mp3v2_post6;
        for (int i = 0; i < 12; i++, pc += 2) {
            int p = mp3v2_p6[i];
            zw[i] += rh2(re[p], pc[0], im[p], pc[1]);              /* two windows overlap at 12..23: |sum| < 2^30 (section 5.2) */
        }
    }
    if (s == 0 && !((st->wide >> sb) & 1)) {
        int32_t *pv = st->prev[sb], *col = &sub[0][sb];
        int32_t nm = (sb & 1) ? -1 : 0;
        for (int i = 0; i < 18; i += 2) {
            col[32 * i] = z[i] + pv[i];
            col[32 * (i + 1)] = ((z[i + 1] + pv[i + 1]) ^ nm) - nm;
            pv[i] = z[18 + i]; pv[i + 1] = z[19 + i];
        }
        st->wide &= ~(1u << sb);
    } else
        finish(st, z, s, sb, sub);
}

/* ---- the short-block hot path: s = 0 and a narrow overlap state (sections 4.3 and 5.2); the same arithmetic as short_sb, unrolled, the three windows
 * combined in registers: out 0..5 = prev, 6..11 = w0[0..5], 12..17 = w0[6..11] + w1[0..5]; stored 0..5 = w1[6..11] + w2[0..5], 6..11 = w2[6..11], 12..17 = 0 */
MP3V2_HOT("i4") MP3V2_TUNE __attribute__((noinline)) static void short_fast(mp3v2_imdct_state_t *st, const int32_t *x, int sb, int32_t sub[18][32])
{
    int32_t o[3][12];
#pragma GCC unroll 3
    for (int w = 0; w < 3; w++) {
        int32_t re[3], im[3];
#pragma GCC unroll 3
        for (int m = 0; m < 3; m++) {
            int32_t c = mp3v2_pre6[2 * m], sn = mp3v2_pre6[2 * m + 1];
            int32_t a = 2 * x[3 * (2 * m) + w], b = 2 * x[3 * (5 - 2 * m) + w];
            re[m] = PAIR(a, c, b, sn);
            im[m] = PAIR(b, c, -a, sn);
        }
        dft3(re, im, 0, 1, 2);
#pragma GCC unroll 12
        for (int i = 0; i < 12; i++) {
            int p = mp3v2_p6[i];
            o[w][i] = PAIR(re[p], mp3v2_post6[2 * i], im[p], mp3v2_post6[2 * i + 1]);
        }
    }
    int32_t *pv = st->prev[sb], *col = &sub[0][sb];
    int32_t nm = (sb & 1) ? -1 : 0;
#pragma GCC unroll 6
    for (int i = 0; i < 6; i += 2) {
        col[32 * i] = pv[i];
        col[32 * (i + 1)] = (pv[i + 1] ^ nm) - nm;
        col[32 * (i + 6)] = o[0][i] + pv[i + 6];
        col[32 * (i + 7)] = ((o[0][i + 1] + pv[i + 7]) ^ nm) - nm;
        col[32 * (i + 12)] = o[0][i + 6] + o[1][i] + pv[i + 12];
        col[32 * (i + 13)] = ((o[0][i + 7] + o[1][i + 1] + pv[i + 13]) ^ nm) - nm;
    }
#pragma GCC unroll 6
    for (int i = 0; i < 6; i++) { pv[i] = o[1][i + 6] + o[2][i]; pv[i + 6] = o[2][i + 6]; pv[i + 12] = 0; }
    st->wide &= ~(1u << sb);
}

MP3V2_HOT("i2") void mp3v2_imdct_channel(mp3v2_imdct_state_t *st, int32_t xr[576], const mp3v2_gr_meta_t *meta, int32_t sub[18][32])
{
    if (meta->flags & MP3V2_GRF_RESET) mp3v2_imdct_reset(st);
    int bt = meta->block_type & 3;
    int nl = bt == MP3V2_BT_SHORT ? meta->n_long_sb : 32;
    if (nl > 32) nl = 32;
    int nb = bt != MP3V2_BT_SHORT ? 31 : (nl > 0 ? nl - 1 : 0);    /* alias-reduced boundaries: all long, or inside the long part of a mixed block */
    int t = bt == MP3V2_BT_START ? 1 : bt == MP3V2_BT_STOP ? 2 : 0;   /* long window: the mixed block's long part uses the normal window */
#if MP3V2_IMDCT_NO_SKIP
    if (meta->flags & MP3V2_GRF_ZERO) for (int i = 0; i < 576; i++) xr[i] = 0;
    int lim = 32;
#else
    int nz = (meta->flags & MP3V2_GRF_ZERO) ? 0 : meta->nz_lines;
    if (nz > 576) nz = 576;
    int sbz = (nz + 17) / 18;                                        /* subbands holding a line below nz */
    if (nb > sbz) nb = sbz;                                          /* a boundary between two zero subbands is a no-op */
    int lim = nb > 0 && nb + 1 > sbz ? nb + 1 : sbz;                 /* boundary nb-1 carries energy into subband nb; nb <= 31 */
#endif
    { MERA_T(ta); alias(xr, nb, &st->sat); MERA_LAP(MERA_ST_ALIAS, ta); }      /* B-1219: Diagnostic Build only (mera_stages.h) */
    for (int sb = 0; sb < lim; sb++) {
        const int32_t *x = xr + 18 * sb;
        uint32_t m = 0;
#pragma GCC unroll 18
        for (int k = 0; k < 18; k++) m |= (uint32_t)(x[k] ^ (x[k] >> 31));   /* >= every |x| - 1, < 2^31 */
        if (m == 0) { zero_sb(st, sb, sub); continue; }
        int s = 0;
        while ((m >> s) >= (1u << T0BITS)) s++;                      /* block scale: |x| / 2^s <= 0.5 full scale (s <= 4) */
        if (sb < nl) {
            if (s == 0 && !((st->wide >> sb) & 1)) long_fast(st, x, t, sb, sub);
            else long_sb(st, x, t, s, sb, sub);
        }
        else if (s == 0 && !((st->wide >> sb) & 1)) short_fast(st, x, sb, sub);
        else short_sb(st, x, s, sb, sub);
    }
    for (int sb = lim; sb < 32; sb++) zero_sb(st, sb, sub);
}
