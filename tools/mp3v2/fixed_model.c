// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* MP3 decoder v2, WP-12: host C model of the FIXED-POINT pipeline (requantisation, stereo, alias reduction, IMDCT + window + overlap + frequency inversion,
 * DCT32 to the window unit's words). Own code (Tau Alpha, Apache-2.0), written from the formulas of ISO/IEC 11172-3 as transcribed in tools/mp3v2/ref_backend.py and
 * docs/specs/features/mera/MP3_V2_FIXED_POINT_FORMATS.md (the format decisions this model is the executable form of). Tables: fw2/decode/mp3v2/tables.h (WP-09) where they
 * exist; everything else from the formulas at start-up. Host only: __int128 and double are used for the exact references and for wrap detection, never for the
 * modelled fixed-point results themselves.
 *
 * Commands (all print one JSON line on stdout):
 *   fixed_model requant [--frac F] [--tq Q] [--interp 2|3]          exhaustive requantisation test over every reachable (|q|, E4) and eight pre-gains, plus the
 *                                                                    stereo (MS, intensity) arithmetic on random data
 *   fixed_model chain STAGE.bin [--frac F] [--subfrac S] [--imdct-q Q] [--dct-q Q] [--mode p64|mulh] [--sub-out F64] [--words-out I32] [--xr-out F64]
 *                                                                    the back-end chain fed with the oracle's stage dump (spectrum after stereo), fixed vs double
 *   fixed_model random [--frac F] [--subfrac S] [--imdct-q Q] [--dct-q Q] [--mode p64|mulh] [--seed N] [--granules N] [--peak A] [--tq Q] [--interp 2|3]
 *                                                                    the WHOLE chain from (q, E4, MS) through requantisation, stereo, alias, IMDCT, DCT32
 * Formats (defaults, the WP-12 decision): spectrum int32 Q4.28 (F = 28), subband samples int32 Q5.27 (SF = 27), both in the STANDARD's scale (1.0 = 16-bit full scale; minimp3's spectrum is half);
 * pow43 table Q22 (TQ = 22, tables.h), escape |q| >= 129 by cubic interpolation (interp 3) on the same table; alias Q31 (tables.h); IMDCT cos x window
 * Q28 and DCT32 cos Q26 in the direct forms modelled here (both provably wrap-free in int64); words at 2^23 (the unit ABI). Rounding: add half, arithmetic shift (round half up). Saturation: symmetric +-(2^31 - 1), every event counted. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "tables.h"
#include "spectrum.h"   /* the interface formats: the model's defaults are taken from it */
/* WP-17: the chain with the REAL back end in place of this model's direct forms (fw2/decode/mp3v2/imdct.c and dct32.c, linked as separate objects):
 * MERA_REAL_BACKEND = both, or MERA_REAL_IMDCT (alias reduction + IMDCT + overlap + inversion) and MERA_REAL_DCT32 one at a time */
#ifdef MERA_REAL_BACKEND
#define MERA_REAL_IMDCT
#define MERA_REAL_DCT32
#endif
#ifdef MERA_REAL_IMDCT
#include "imdct.h"
#endif
#ifdef MERA_REAL_DCT32
#include "dct32.h"
#endif

typedef __int128 i128;
#define I32MAX 2147483647LL

/* ------------------------------------------------------------------ configuration and counters */
static int F = MP3V2_SPEC_FRAC;            /* fractional bits of the spectrum (requantiser output, stereo, alias): Q4.28 */
static int SF = MP3V2_SUB_FRAC;           /* fractional bits of the subband samples (IMDCT/overlap output, DCT32 input): Q5.27, one guard bit for the IMDCT gain */
static int TQ = MP3V2_POW43_Q;/* fractional bits of the pow43 table */
static int INTERP = 3;        /* escape interpolation order: 3 cubic (the decision), 2 central quadratic (the narrower alternative) */
static int CQ = 28;           /* IMDCT (cos x window) coefficient format Q CQ: 28 makes the direct int64 accumulation wrap-free for every Q4.28 input (31: finer, can wrap) */
static int DQ = 26;           /* DCT32 cos coefficient format Q DQ: 26 makes the direct int64 accumulation wrap-free for every Q5.27 input (30: finer, can wrap) */
static int MULH = 0;
static long PREGAIN = -1;      /* random: -1 = the path without a pre-gain (band_scale_nogain); else the Q15 pre-gain folded into the band scale (D-C04) */          /* 0: 32x32->64 products, 64-bit accumulation, one rounding; 1: mulh (truncating high word) products, 32-bit accumulation */

enum { S_REQ, S_MS, S_IS, S_IN, S_ALIAS, S_IMDCT, S_OVL, S_INV, S_WORD, W_ACC64_IMDCT, W_ACC64_DCT, W_ACC32_MULH, NCNT };
static const char *CNAME[NCNT] = { "sat_requant", "sat_stereo_ms", "sat_stereo_is", "sat_input", "sat_alias", "sat_imdct", "sat_overlap", "sat_inversion", "sat_word",
                                   "wrap_acc64_imdct", "wrap_acc64_dct", "wrap_acc32_mulh" };
static long long CNT[NCNT];

_Static_assert(MP3V2_QMAX == I32MAX, "symmetric saturation limit");
static int32_t sat32(i128 v, int which) {
    if (v > I32MAX) { CNT[which]++; return (int32_t)I32MAX; }
    if (v < -I32MAX) { CNT[which]++; return (int32_t)-I32MAX; }
    return (int32_t)v;
}
static i128 rnd(i128 v, int sh) { return sh > 0 ? (v + ((i128)1 << (sh - 1))) >> sh : v << (-sh); }   /* round half up */
static void chk64(i128 acc, int which) { if (acc >= ((i128)1 << 63) || acc < -((i128)1 << 63)) CNT[which]++; }
static int32_t mulh(int32_t a, int32_t b) { return (int32_t)(((int64_t)a * b) >> 32); }
static int32_t qf(double x, int which) { return sat32((i128)llround(ldexp(x, F)), which); }      /* double -> Q F (input quantisation) */
static double dq(int32_t v) { return ldexp((double)v, -F); }
static int32_t qfs(double x, int which) { return sat32((i128)llround(ldexp(x, SF)), which); }
static double dqs(int32_t v) { return ldexp((double)v, -SF); }

/* ------------------------------------------------------------------ tables */
static uint32_t T43[131];      /* pow43 Q TQ, 0..130 (0..128 equal tables.h when TQ = 22, checked) */
static uint32_t EXPF[4];       /* 2^(-k/4) Q30 (tables.h) */
static uint32_t C3[3];         /* 2^(r/3) Q30 (escape exponent thirds) */
static int32_t AA_CS[8], AA_CA[8];
static int32_t CW[4][36][18];  /* long IMDCT x window, Q31: [window type][i][k] (type 2 slot unused) */
static int32_t CS12[12][6];    /* short IMDCT x window, Q31 */
static int32_t CD[32][32];     /* DCT32 X[m] = sum_k S_k cos(m (2k+1) pi / 64), Q30 */
static double WIN[4][36], C36[36][18], C12[12][6], SIN12[12], DCTD[32][32], CSD[8], CAD[8];
static int MORDER[32];         /* push index P -> m (unit ABI) */
static int table_mismatch = 0;

static void init_tables(void) {
    for (int j = 0; j <= 130; j++) {
        double v = ldexp(pow((double)j, 4.0 / 3.0), TQ);
        T43[j] = v >= 4294967295.0 ? 0xFFFFFFFFu : (uint32_t)llround(v);
        if (TQ == MP3V2_POW43_Q && j <= 128 && T43[j] != mp3v2_pow43[j]) table_mismatch++;
    }
    for (int k = 0; k < 4; k++) EXPF[k] = mp3v2_expfrac_q30[k];
    for (int r = 0; r < 3; r++) C3[r] = (uint32_t)llround(ldexp(exp2(r / 3.0), 30));
    const double c[8] = { -0.6, -0.535, -0.33, -0.185, -0.095, -0.041, -0.0142, -0.0037 };
    for (int i = 0; i < 8; i++) {
        CSD[i] = 1.0 / sqrt(1 + c[i] * c[i]); CAD[i] = c[i] / sqrt(1 + c[i] * c[i]);
        AA_CS[i] = mp3v2_alias_cs_q31[i]; AA_CA[i] = mp3v2_alias_ca_q31[i];
        if (llround(ldexp(CSD[i], 31)) != AA_CS[i] || llround(ldexp(CAD[i], 31)) != AA_CA[i]) table_mismatch++;
    }
    for (int i = 0; i < 36; i++) {
        double s36 = sin(M_PI / 36 * (i + 0.5));
        WIN[0][i] = s36;
        WIN[1][i] = i < 18 ? s36 : i < 24 ? 1.0 : i < 30 ? sin(M_PI / 12 * (i - 18 + 0.5)) : 0.0;
        WIN[3][i] = i < 6 ? 0.0 : i < 12 ? sin(M_PI / 12 * (i - 6 + 0.5)) : i < 18 ? 1.0 : s36;
        WIN[2][i] = 0;
        for (int k = 0; k < 18; k++) C36[i][k] = cos(M_PI / 72 * (2 * i + 1 + 18) * (2 * k + 1));
    }
    for (int i = 0; i < 18; i++) if (llround(ldexp(WIN[0][i], 31)) != mp3v2_win_long_q31[i]) table_mismatch++;
    for (int i = 0; i < 12; i++) {
        SIN12[i] = sin(M_PI / 12 * (i + 0.5));
        if (i < 6 && llround(ldexp(SIN12[i], 31)) != mp3v2_win_short_q31[i]) table_mismatch++;
        for (int k = 0; k < 6; k++) { C12[i][k] = cos(M_PI / 24 * (2 * i + 1 + 6) * (2 * k + 1)); CS12[i][k] = (int32_t)llround(ldexp(C12[i][k] * SIN12[i], CQ)); }
    }
    for (int t = 0; t < 4; t++) for (int i = 0; i < 36; i++) for (int k = 0; k < 18; k++) CW[t][i][k] = (int32_t)llround(ldexp(C36[i][k] * WIN[t][i], CQ));
    for (int m = 0; m < 32; m++) for (int k = 0; k < 32; k++) { DCTD[m][k] = cos(m * (2 * k + 1) * M_PI / 64); CD[m][k] = (int32_t)llround(ldexp(DCTD[m][k], DQ)); }
    for (int P = 0; P < 32; P++) MORDER[P] = P == 0 ? 0 : (P <= 16 ? 15 + P : 32 - P);
}

/* ------------------------------------------------------------------ requantisation (the WP-12 method)
 * value = sign * |q|^(4/3) * 2^(E4/4) * g,  E4 = global_gain - 210 - 8 subblock_gain - (2 << scalefac_scale)(scalefac + preflag pretab) - 2 ms   (integer)
 * Per band:  e' = ceil(E4/4), k = 4e' - E4 (0..3);  m = normalise(expfrac_q30[k] * g_q15) in [2^30, 2^31] with exponent e = e' - n   (pre-gain folded here)
 * Per value: B = pow43[|q|] (Q TQ) for |q| <= 128; else s = bitlen(|q|) - 7, j = |q| >> s, u = (|q| mod 2^s) / 2^s, B = interp(T[j-1..j+1], u) * 2^((s mod 3)/3)
 *            (Q TQ-1) and e += s + floor(s/3);   x = round(B * m * 2^(e - 30 - TQb + F)) in Q F, saturated. */
typedef struct { uint32_t m; int e; } bsc_t;

static bsc_t band_scale(int E4, uint32_t g15) {
    int ep = (E4 + 3) >> 2, k = 4 * ep - E4;          /* arithmetic shift: ceil(E4/4) */
    uint64_t P = (uint64_t)EXPF[k] * g15;              /* Q45 */
    int n = 0;
    while (P < (1ULL << 45)) { P <<= 1; n++; }
    uint64_t m = (P + (1ULL << 14)) >> 15;
    if (m >= (1ULL << 31)) { m >>= 1; n--; }
    bsc_t s = { (uint32_t)m, ep - n };
    return s;
}
static bsc_t band_scale_nogain(int E4) {               /* the path without a pre-gain: must equal band_scale(E4, 32768) bit for bit */
    int ep = (E4 + 3) >> 2, k = 4 * ep - E4;
    bsc_t s = { k ? EXPF[k] << 1 : EXPF[0], k ? ep - 1 : ep };
    return s;
}
static int bitlen(uint32_t v) { int n = 0; while (v) { n++; v >>= 1; } return n; }

/* -> Q F value (saturated, counted); *pre = the exact value before the final rounding (for the relative-error test) */
static int32_t requant(uint32_t q, bsc_t s, double *pre) {
    if (q == 0) { if (pre) *pre = 0; return 0; }
    uint32_t B; int Fb = TQ, E = s.e;
    if (q <= 128) B = T43[q];
    else {
        int sh = bitlen(q) - 7, j = (int)(q >> sh);
        int64_t un = q & ((1u << sh) - 1);
        uint64_t g;
        if (INTERP == 2) {                               /* central quadratic on j-1, j, j+1 (u in [0, 1)) */
            int64_t d1 = (int64_t)T43[j + 1] - T43[j - 1], d2 = (int64_t)T43[j + 1] - 2 * (int64_t)T43[j] + T43[j - 1];
            int64_t N = ((int64_t)T43[j] << (2 * sh + 1)) + un * d1 * (1LL << sh) + un * un * d2;
            g = (uint64_t)((N + (1LL << (2 * sh))) >> (2 * sh + 1));
        } else {                                         /* cubic Newton forward from j-1 (j-2 when j = 127, keeping the nodes inside 0..128); no division:
                                                            g = [2 T0 S^3 + 2 t D1 S^2 + t (t-S) D2 S + (t (t-S) (t-2S) D3) / 3] / 2^(3s+1), the 1/3 as x 21845 >> 16 */
            int b = j == 127 ? j - 2 : j - 1;
            int64_t T0 = T43[b], D1 = (int64_t)T43[b + 1] - T0, D2 = (int64_t)T43[b + 2] - 2 * (int64_t)T43[b + 1] + T0,
                    D3 = (int64_t)T43[b + 3] - 3 * (int64_t)T43[b + 2] + 3 * (int64_t)T43[b + 1] - T0;
            int64_t tn = (int64_t)(q - ((uint32_t)b << sh)), S = 1LL << sh;
            int64_t A = 2 * T0 * S * S * S + 2 * tn * D1 * S * S + tn * (tn - S) * D2 * S;
            int64_t C = tn * (tn - S) * (tn - 2 * S) * D3;
            int64_t N = A + ((C * 21845 + (1LL << 15)) >> 16);
            g = (uint64_t)((N + (1LL << (3 * sh))) >> (3 * sh + 1));
        }
        B = (uint32_t)((g * C3[sh % 3] + (1ULL << 30)) >> 31);   /* Q TQ-1 */
        Fb = TQ - 1; E += sh + sh / 3;
    }
    uint64_t Pq = (uint64_t)B * s.m;
    int sh = 30 + Fb - F - E;
    if (pre) *pre = ldexp((double)Pq, -(30 + Fb - E));
    if (sh >= 100) return 0;
    if (sh < -40) return sat32((i128)1 << 80, S_REQ);
    return sat32(rnd((i128)Pq, sh), S_REQ);
}

/* ------------------------------------------------------------------ JSON helpers */
static void jcounters(void) {
    for (int i = 0; i < NCNT; i++) printf("\"%s\": %lld, ", CNAME[i], CNT[i]);
}

/* ------------------------------------------------------------------ command: requant */
static unsigned long long rng_s = 1;
static uint32_t rng(void) { rng_s = rng_s * 6364136223846793005ULL + 1442695040888963407ULL; return (uint32_t)(rng_s >> 33); }
static double rngu(void) { return (rng() + 0.5) / 2147483648.0; }

static int cmd_requant(void) {
    /* 1. reachable E4: every legal combination (superset: scalefac up to 31 covers LSF slen up to 5 bits; pretab 0..3; subblock_gain 0..7; MS fold) */
    int emin = 1 << 30, emax = -(1 << 30); long long ncomb = 0;
    for (int gg = 0; gg < 256; gg++) for (int sbg = 0; sbg < 8; sbg++) for (int sfs = 0; sfs < 2; sfs++) for (int sf = 0; sf < 32; sf++)
        for (int pt = 0; pt < 4; pt++) for (int ms = 0; ms < 2; ms++) {
            int E4 = gg - 210 - 8 * sbg - (2 << sfs) * (sf + pt) - 2 * ms;
            if (E4 < emin) emin = E4; if (E4 > emax) emax = E4; ncomb++;
        }
    const double lim = (double)I32MAX / ldexp(1.0, F);
    const uint32_t gains[8] = { 32768, 32767, 27554, 23170, 16384, 10362, 3277, 1 };   /* 0, -0.0003, -1.5, -3, -6, -10, -20 dB, minimum */
    double max_abs = 0, max_abs_lib = 0, max_rel_tab = 0, max_rel_esc = 0; int at_q = 0, at_e = 0, at_g = 0;
    long long n = 0, nsat = 0, sat_wrong = 0, nzero = 0, unity_diff = 0;
    for (int gi = 0; gi < 8; gi++) {
        double gf = gains[gi] / 32768.0;
        for (int E4 = emin; E4 <= emax; E4++) {
            bsc_t s = band_scale(E4, gains[gi]);
            bsc_t s0 = band_scale_nogain(E4);
            double sc = exp2(E4 / 4.0) * gf;
            for (uint32_t q = 1; q <= 8206; q++) {
                double pre, ref = pow((double)q, 4.0 / 3.0) * sc;
                long long before = CNT[S_REQ];
                int32_t x = requant(q, s, &pre);
                int sat = CNT[S_REQ] != before;
                n++;
                if (gi == 0 && requant(q, s0, NULL) != x) unity_diff++;
                double rel = fabs(pre - ref) / ref;
                if (q <= 128) { if (rel > max_rel_tab) max_rel_tab = rel; } else if (rel > max_rel_esc) max_rel_esc = rel;
                if (sat) { nsat++; if (ref < lim * (1 - 1e-6)) sat_wrong++; continue; }
                if (ref > lim * (1 + 1e-6)) { sat_wrong++; continue; }
                if (x == 0) nzero++;
                double e = fabs(dq(x) - ref);
                if (e > max_abs) { max_abs = e; at_q = (int)q; at_e = E4; at_g = (int)gains[gi]; }
                if (ref <= 2.0 && e > max_abs_lib) max_abs_lib = e;
            }
        }
    }
    CNT[S_REQ] = 0;
    /* 2. stereo arithmetic on random requantised data: MS (1/sqrt 2 folded as E4 - 2; L = M + S, R = M - S, saturating) and MPEG-1 intensity (Q30 pan, 64-bit
     *    product, one rounding; the MS + intensity variant folds sqrt 2 into the pan factors) */
    double ms_max = 0, is_max = 0, ism_max = 0; rng_s = 12345;
    for (int t = 0; t < 1000000; t++) {
        int E4m = -40 - (int)(rng() % 80), E4s = E4m - (int)(rng() % 24);
        uint32_t qm = rng() % 16, qs = rng() % 16;
        if (rng() % 16 == 0) qm = 16 + rng() % 8191;
        int sgm = rng() & 1 ? -1 : 1, sgs = rng() & 1 ? -1 : 1;
        double M = sgm * pow(qm, 4.0 / 3.0) * exp2(E4m / 4.0), S = sgs * pow(qs, 4.0 / 3.0) * exp2(E4s / 4.0);
        if (fabs(M) > 4 || fabs(S) > 4) continue;
        int32_t Mf = sgm * requant(qm, band_scale_nogain(E4m - 2), NULL), Sf = sgs * requant(qs, band_scale_nogain(E4s - 2), NULL);
        int32_t L = sat32((i128)Mf + Sf, S_MS), R = sat32((i128)Mf - Sf, S_MS);
        double eL = fabs(dq(L) - (M + S) / sqrt(2.0)), eR = fabs(dq(R) - (M - S) / sqrt(2.0));
        if (eL > ms_max) ms_max = eL; if (eR > ms_max) ms_max = eR;
        int p = (int)(rng() % 7);
        double tn = tan(p * M_PI / 12), kl = p == 6 ? 1.0 : tn / (1 + tn), kr = p == 6 ? 0.0 : 1 / (1 + tn);
        int32_t l = sgm * requant(qm, band_scale_nogain(E4m), NULL);
        int32_t Lo = sat32(rnd((i128)l * (int32_t)mp3v2_pan_q30[2 * p], 30), S_IS), Ro = sat32(rnd((i128)l * (int32_t)mp3v2_pan_q30[2 * p + 1], 30), S_IS);
        double e1 = fabs(dq(Lo) - M * kl), e2 = fabs(dq(Ro) - M * kr);
        if (e1 > is_max) is_max = e1; if (e2 > is_max) is_max = e2;
        int32_t lm = Mf;                                  /* MS + intensity: the left value carries the folded 1/sqrt 2 */
        int32_t pl = (int32_t)llround(ldexp(kl * sqrt(2.0), 30)), pr = (int32_t)llround(ldexp(kr * sqrt(2.0), 30));
        int32_t Lm = sat32(rnd((i128)lm * pl, 30), S_IS), Rm = sat32(rnd((i128)lm * pr, 30), S_IS);
        double e3 = fabs(dq(Lm) - M * kl), e4 = fabs(dq(Rm) - M * kr);
        if (e3 > ism_max) ism_max = e3; if (e4 > ism_max) ism_max = e4;
    }
    printf("{\"cmd\": \"requant\", \"frac\": %d, \"tq\": %d, \"interp\": %d, \"table_mismatch\": %d, \"e4_min\": %d, \"e4_max\": %d, \"combinations\": %lld, "
           "\"evaluations\": %lld, \"gains\": 8, \"max_abs_err_fs\": %.6e, \"log2_max_abs\": %.3f, \"max_abs_err_lib_range\": %.6e, \"log2_max_abs_lib\": %.3f, "
           "\"worst_q\": %d, \"worst_e4\": %d, \"worst_gain_q15\": %d, \"max_rel_pre_table\": %.6e, \"log2_rel_table\": %.3f, \"max_rel_pre_escape\": %.6e, "
           "\"log2_rel_escape\": %.3f, \"saturated\": %lld, \"saturation_wrong\": %lld, \"flushed_to_zero\": %lld, \"unity_gain_diff\": %lld, "
           "\"ms_max_err\": %.6e, \"is_max_err\": %.6e, \"is_ms_max_err\": %.6e, ",
           F, TQ, INTERP, table_mismatch, emin, emax, ncomb, n, max_abs, log2(max_abs), max_abs_lib, log2(max_abs_lib), at_q, at_e, at_g,
           max_rel_tab, log2(max_rel_tab), max_rel_esc, log2(max_rel_esc), nsat, sat_wrong, nzero, unity_diff, ms_max, is_max, ism_max);
    jcounters(); printf("\"ok\": 1}\n");
    return 0;
}

/* ------------------------------------------------------------------ the back end: double reference and fixed model, interface order
 * Interface order (the spectrum struct of the formats document): long subbands as coded (index 18 sb + k); short subbands reordered: index 18 sb + 3 k + w
 * (= 3 f + w with the short line f = 6 sb + k, window w). */
typedef struct { double prev[32][18]; } dstate_t;
typedef struct { int32_t prev[32][18]; } fstate_t;

static void alias_d(double *x, int nb) {
    for (int b = 0; b < nb; b++) for (int i = 0; i < 8; i++) {
        int lo = 18 * b + 17 - i, up = 18 * (b + 1) + i; double l = x[lo], u = x[up];
        x[lo] = l * CSD[i] - u * CAD[i]; x[up] = u * CSD[i] + l * CAD[i];
    }
}
static void alias_f(int32_t *x, int nb) {
    for (int b = 0; b < nb; b++) for (int i = 0; i < 8; i++) {
        int lo = 18 * b + 17 - i, up = 18 * (b + 1) + i; int32_t l = x[lo], u = x[up];
        if (!MULH) {
            i128 a = (i128)l * AA_CS[i] - (i128)u * AA_CA[i], c = (i128)u * AA_CS[i] + (i128)l * AA_CA[i];
            x[lo] = sat32(rnd(a, 31), S_ALIAS); x[up] = sat32(rnd(c, 31), S_ALIAS);
        } else {
            i128 a = (i128)mulh(l, AA_CS[i]) - mulh(u, AA_CA[i]), c = (i128)mulh(u, AA_CS[i]) + mulh(l, AA_CA[i]);
            x[lo] = sat32(a * 2, S_ALIAS); x[up] = sat32(c * 2, S_ALIAS);
        }
    }
}
/* one granule-channel: xr (interface order) -> sub[32][18] after IMDCT, window, overlap, inversion */
static void imdct_d(const double *xr, int bt, int nl, dstate_t *st, double sub[32][18]) {
    for (int sb = 0; sb < 32; sb++) {
        double z[36] = { 0 };
        if (sb < nl) {
            int wt = bt == 2 ? 0 : bt;
            for (int i = 0; i < 36; i++) { double a = 0; for (int k = 0; k < 18; k++) a += xr[18 * sb + k] * C36[i][k]; z[i] = a * WIN[wt][i]; }
        } else {
            for (int w = 0; w < 3; w++) for (int i = 0; i < 12; i++) {
                double a = 0; for (int k = 0; k < 6; k++) a += xr[18 * sb + 3 * k + w] * C12[i][k];
                z[6 + 6 * w + i] += a * SIN12[i];
            }
        }
        for (int i = 0; i < 18; i++) { sub[sb][i] = z[i] + st->prev[sb][i]; st->prev[sb][i] = z[18 + i]; }
        if (sb & 1) for (int i = 1; i < 18; i += 2) sub[sb][i] = -sub[sb][i];
    }
}
static void imdct_f(const int32_t *xr, int bt, int nl, fstate_t *st, int32_t sub[32][18]) {
    for (int sb = 0; sb < 32; sb++) {
        int32_t z[36];
        for (int i = 0; i < 36; i++) {
            i128 acc = 0; int64_t a32 = 0;          /* a32: the mulh path's 32-bit accumulator, kept wide to detect a wrap */
            if (sb < nl) {
                int wt = bt == 2 ? 0 : bt;
                for (int k = 0; k < 18; k++) {
                    if (!MULH) acc += (i128)xr[18 * sb + k] * CW[wt][i][k]; else a32 += mulh(xr[18 * sb + k], CW[wt][i][k]);
                }
            } else if (i >= 6 && i < 30) {
                for (int w = 0; w < 3; w++) {
                    int ii = i - 6 - 6 * w; if (ii < 0 || ii >= 12) continue;
                    for (int k = 0; k < 6; k++) {
                        if (!MULH) acc += (i128)xr[18 * sb + 3 * k + w] * CS12[ii][k]; else a32 += mulh(xr[18 * sb + 3 * k + w], CS12[ii][k]);
                    }
                }
            }
            if (!MULH) { chk64(acc + ((i128)1 << (F + CQ - 1 - SF)), W_ACC64_IMDCT); z[i] = sat32(rnd(acc, F + CQ - SF), S_IMDCT); }
            else { if (a32 > I32MAX || a32 < -I32MAX - 1) CNT[W_ACC32_MULH]++; z[i] = sat32(rnd((i128)a32, F + CQ - 32 - SF), S_IMDCT); }
        }
        for (int i = 0; i < 18; i++) { sub[sb][i] = sat32((i128)z[i] + st->prev[sb][i], S_OVL); st->prev[sb][i] = z[18 + i]; }
        if (sb & 1) for (int i = 1; i < 18; i += 2) sub[sb][i] = sat32(-(i128)sub[sb][i], S_INV);
    }
}
/* DCT32 per slot: words in push order (P), scale 2^23 */
static void dct_d(double sub[32][18], double words[18][32]) {
    for (int t = 0; t < 18; t++) for (int P = 0; P < 32; P++) {
        int m = MORDER[P]; double a = 0; for (int k = 0; k < 32; k++) a += sub[k][t] * DCTD[m][k];
        words[t][P] = ldexp(a, MP3V2_WORD_SHIFT);
    }
}
static void dct_f(int32_t sub[32][18], int32_t words[18][32]) {
#ifdef MERA_REAL_DCT32
    for (int t = 0; t < 18; t++) { int32_t sl[32]; for (int k = 0; k < 32; k++) sl[k] = sub[k][t]; CNT[S_WORD] += mp3v2_dct32(sl, words[t]); }
    return;
#endif
    for (int t = 0; t < 18; t++) for (int P = 0; P < 32; P++) {
        int m = MORDER[P]; i128 acc = 0;
        for (int k = 0; k < 32; k++) acc += (i128)sub[k][t] * CD[m][k];
        chk64(acc + ((i128)1 << (SF + DQ - 1 - 23)), W_ACC64_DCT);
        words[t][P] = sat32(rnd(acc, SF + DQ - MP3V2_WORD_SHIFT), S_WORD);
    }
}

/* error accumulators */
typedef struct { double max, sum2; long long n; } err_t;
static void eacc(err_t *e, double d) { d = fabs(d); if (d > e->max) e->max = d; e->sum2 += d * d; e->n++; }
static void eprint(const char *name, const err_t *e) {
    printf("\"%s\": {\"max\": %.6e, \"log2_max\": %.3f, \"rms\": %.6e, \"n\": %lld}, ", name, e->max, e->max > 0 ? log2(e->max) : -999.0, e->n ? sqrt(e->sum2 / e->n) : 0.0, e->n);
}

typedef struct {
    err_t ch_sub, ch_word, st_alias, st_imdct, st_dct, in_q;
    double mx_xr, mx_alias, mx_sub, mx_word, mx_word_fix;
    long long grch, types[4], mixed;
} stats_t;
static stats_t ST;

#ifdef MERA_REAL_IMDCT
static mp3v2_imdct_state_t RS[2], RSI[2];
/* the real WP-16 stage (alias reduction included): interface-order Q4.28 input (copied: the stage consumes it), output transposed to this model's [sb][slot] */
static void real_imdct(int ch, int bt, int nl, int ovz, const int32_t *xr, mp3v2_imdct_state_t *st, int32_t sub[32][18]) {
    int32_t x[576]; int nz = 0; static int32_t t[18][32];
    (void)ch;
    for (int i = 0; i < 576; i++) { x[i] = xr[i]; if (x[i]) nz = i + 1; }
    mp3v2_gr_meta_t m = { (uint8_t)bt, (uint8_t)((ovz ? MP3V2_GRF_RESET : 0) | (bt == 2 && nl ? MP3V2_GRF_MIXED : 0)), (uint8_t)nl, 0, (uint16_t)nz, 0 };
    uint32_t s0 = st->sat;
    mp3v2_imdct_channel(st, x, &m, t);
    CNT[S_IMDCT] += st->sat - s0;
    for (int sb = 0; sb < 32; sb++) for (int i = 0; i < 18; i++) sub[sb][i] = t[i][sb];
}
#endif
/* one granule-channel through all paths. xr_d: the input spectrum in interface order (standard scale, double); xr_f: the fixed input (Q F) */
static dstate_t DS[2], DSI[2]; static fstate_t FS[2], FSI[2];
static FILE *fsub, *fwords, *fxr;

static void granule_channel(int ch, int bt, int nl, int ovz, const double *xr_d, const int32_t *xr_f) {
    if (ovz) { memset(&DS[ch], 0, sizeof DS[ch]); memset(&DSI[ch], 0, sizeof DSI[ch]); memset(&FS[ch], 0, sizeof FS[ch]); memset(&FSI[ch], 0, sizeof FSI[ch]); }
    int nb = bt == 2 ? (nl > 0 ? nl - 1 : 0) : 31;
    ST.grch++; ST.types[bt & 3]++; if (bt == 2 && nl) ST.mixed++;
    for (int i = 0; i < 576; i++) { eacc(&ST.in_q, dq(xr_f[i]) - xr_d[i]); if (fabs(xr_d[i]) > ST.mx_xr) ST.mx_xr = fabs(xr_d[i]); }
    /* chain: double all the way vs fixed all the way */
    double a_d[576]; int32_t a_f[576]; memcpy(a_d, xr_d, sizeof a_d); memcpy(a_f, xr_f, sizeof a_f);
    alias_d(a_d, nb); alias_f(a_f, nb);
    for (int i = 0; i < 576; i++) if (fabs(a_d[i]) > ST.mx_alias) ST.mx_alias = fabs(a_d[i]);
    /* stage isolation, alias: the fixed stage against the double stage fed with the SAME (dequantised) input */
    { double t[576]; for (int i = 0; i < 576; i++) t[i] = dq(xr_f[i]); alias_d(t, nb); for (int i = 0; i < 576; i++) eacc(&ST.st_alias, dq(a_f[i]) - t[i]); }
    double s_d[32][18]; int32_t s_f[32][18];
#ifdef MERA_REAL_IMDCT
    imdct_d(a_d, bt, nl, &DS[ch], s_d); real_imdct(ch, bt, nl, ovz, xr_f, &RS[ch], s_f);
#else
    imdct_d(a_d, bt, nl, &DS[ch], s_d); imdct_f(a_f, bt, nl, &FS[ch], s_f);
#endif
    /* stage isolation, IMDCT + window + overlap + inversion: fixed fed with Q(double alias output), double fed with its dequantised value; own states */
    {
        int32_t qi[576]; double di[576]; int32_t so[32][18]; double sd[32][18];
        long long keep[NCNT]; memcpy(keep, CNT, sizeof keep);
#ifdef MERA_REAL_IMDCT                                /* the real stage includes the alias reduction: fed with the requantised input, double with its dequantised value */
        for (int i = 0; i < 576; i++) { qi[i] = xr_f[i]; di[i] = dq(qi[i]); }
        alias_d(di, nb); real_imdct(ch, bt, nl, ovz, qi, &RSI[ch], so); imdct_d(di, bt, nl, &DSI[ch], sd);
#else
        for (int i = 0; i < 576; i++) { qi[i] = qf(a_d[i], S_IN); di[i] = dq(qi[i]); }
        imdct_f(qi, bt, nl, &FSI[ch], so); imdct_d(di, bt, nl, &DSI[ch], sd);
#endif
        memcpy(CNT, keep, sizeof keep);                 /* isolation runs do not count saturations twice */
        for (int sb = 0; sb < 32; sb++) for (int i = 0; i < 18; i++) eacc(&ST.st_imdct, dqs(so[sb][i]) - sd[sb][i]);
    }
    for (int sb = 0; sb < 32; sb++) for (int i = 0; i < 18; i++) { eacc(&ST.ch_sub, dqs(s_f[sb][i]) - s_d[sb][i]); if (fabs(s_d[sb][i]) > ST.mx_sub) ST.mx_sub = fabs(s_d[sb][i]); }
    double w_d[18][32]; int32_t w_f[18][32];
    dct_d(s_d, w_d); dct_f(s_f, w_f);
    for (int t = 0; t < 18; t++) for (int P = 0; P < 32; P++) {
        eacc(&ST.ch_word, ldexp((double)w_f[t][P] - w_d[t][P], -MP3V2_WORD_SHIFT));
        if (fabs(w_d[t][P]) > ST.mx_word) ST.mx_word = fabs(w_d[t][P]);
        if (fabs((double)w_f[t][P]) > ST.mx_word_fix) ST.mx_word_fix = fabs((double)w_f[t][P]);
    }
    /* stage isolation, DCT32: fixed fed with Q(double subband samples), against the exact DCT of the dequantised input (unrounded words) */
    {
        int32_t qs[32][18]; double ds[32][18]; int32_t wo[18][32]; double wd[18][32];
        long long keep[NCNT]; memcpy(keep, CNT, sizeof keep);
        for (int sb = 0; sb < 32; sb++) for (int i = 0; i < 18; i++) { qs[sb][i] = qfs(s_d[sb][i], S_IN); ds[sb][i] = dqs(qs[sb][i]); }
        dct_f(qs, wo); dct_d(ds, wd);
        memcpy(CNT, keep, sizeof keep);
        for (int t = 0; t < 18; t++) for (int P = 0; P < 32; P++) eacc(&ST.st_dct, ldexp((double)wo[t][P] - wd[t][P], -23));
    }
    if (fsub) fwrite(s_d, sizeof(double), 576, fsub);
    if (fwords) fwrite(w_f, sizeof(int32_t), 576, fwords);
    if (fxr) fwrite(xr_d, sizeof(double), 576, fxr);
}

static void print_stats(const char *cmd) {
    printf("{\"cmd\": \"%s\", \"frac\": %d, \"subfrac\": %d, \"imdct_q\": %d, \"dct_q\": %d, \"mode\": \"%s\", \"tq\": %d, \"interp\": %d, \"table_mismatch\": %d, \"granule_channels\": %lld, "
           "\"types\": [%lld, %lld, %lld, %lld], \"mixed\": %lld, ", cmd, F, SF, CQ, DQ, MULH ? "mulh" : "p64", TQ, INTERP, table_mismatch, ST.grch,
           ST.types[0], ST.types[1], ST.types[2], ST.types[3], ST.mixed);
    eprint("input_quantisation", &ST.in_q); eprint("stage_alias", &ST.st_alias); eprint("stage_imdct", &ST.st_imdct); eprint("stage_dct32", &ST.st_dct);
    eprint("chain_subband", &ST.ch_sub); eprint("chain_word", &ST.ch_word);
    printf("\"max_abs_xr\": %.6f, \"max_abs_alias\": %.6f, \"max_abs_subband\": %.6f, \"max_word\": %.1f, \"log2_max_word\": %.3f, \"max_word_fixed\": %.0f, ",
           ST.mx_xr, ST.mx_alias, ST.mx_sub, ST.mx_word, ST.mx_word > 0 ? log2(ST.mx_word) : -999.0, ST.mx_word_fix);
    jcounters(); printf("\"ok\": 1}\n");
}

/* ------------------------------------------------------------------ command: chain (oracle stage dump) */
static int cmd_chain(const char *path) {
    FILE *f = fopen(path, "rb");
    if (!f) { fprintf(stderr, "cannot open %s\n", path); return 2; }
    uint32_t h[3];
    while (fread(h, 4, 3, f) == 3) {
        if (h[0] != 0x4C4E5247u || h[1] < 1 || h[1] > 2) { fprintf(stderr, "bad stage record\n"); return 2; }
        for (uint32_t c = 0; c < h[1]; c++) {
            uint32_t m[5]; uint8_t sfb[40]; float spec[576], sub[576];
            if (fread(m, 4, 5, f) != 5 || fread(sfb, 1, 40, f) != 40 || fread(spec, 4, 576, f) != 576 || fread(sub, 4, 576, f) != 576) { fprintf(stderr, "short record\n"); return 2; }
            int bt = (int)m[0], nlb = (int)m[1], nls = (int)m[2], nss = (int)m[3], ovz = (int)m[4];
            int nl = bt == 2 ? nlb : 32;
            double xr[576]; memset(xr, 0, sizeof xr);
            if (bt != 2) for (int i = 0; i < 576; i++) xr[i] = 2.0 * spec[i];          /* minimp3 unit -> standard (x 2, exact) */
            else {                                                                    /* long part as coded; short part from band order to 3 f + w */
                for (int i = 0; i < 18 * nlb && i < 576; i++) xr[i] = 2.0 * spec[i];
                int p = 18 * nlb, fl = 6 * nlb;
                for (int j = 0; j < nss / 3; j++) {
                    int wd = sfb[nls + 3 * j];
                    for (int w = 0; w < 3; w++) {
                        if (p + wd > 576) break;
                        for (int i = 0; i < wd; i++) if (3 * (fl + i) + w < 576) xr[3 * (fl + i) + w] = 2.0 * spec[p + i];
                        p += wd;
                    }
                    fl += wd;
                }
            }
            int32_t xf[576];
            for (int i = 0; i < 576; i++) xf[i] = qf(xr[i], S_REQ);                 /* the requantiser's output rounding (its arithmetic: cmd requant / random) */
            granule_channel((int)c, bt, nl, ovz, xr, xf);
        }
    }
    fclose(f);
    print_stats("chain");
    return 0;
}

/* ------------------------------------------------------------------ command: random (the whole chain from q, E4, MS) */
static int cmd_random(long long seed, int ngr, double peak) {
    static const int NEXT[4][2] = { { 0, 1 }, { 2, 3 }, { 2, 3 }, { 0, 1 } };
    rng_s = (unsigned long long)seed * 2654435761ULL + 7;
    int bt[2] = { 0, 0 };
    for (int g = 0; g < ngr; g++) {
        int ms = (rng() % 3) != 0;                                                    /* two thirds of the granules joint stereo MS */
        double xd[2][576]; int32_t xf[2][576]; double M[2][576]; int32_t Mf[2][576];
        int nl[2];
        for (int c = 0; c < 2; c++) {
            int nb = rng() % 8 == 0 ? 0 : NEXT[bt[c]][rng() & 1]; bt[c] = nb;
            nl[c] = bt[c] == 2 ? ((rng() % 4 == 0) ? 2 : 0) : 32;
            double A = peak * exp2(-12.0 * rngu() * rngu());                         /* granule loudness, log-weighted toward loud */
            int nz = 576 - (int)(rng() % 400);                                        /* zero top (Huffman count of zero pairs) */
            for (int b = 0; b < 48; b++) {                                            /* 48 groups of 12 lines, one E4 each */
                int boost = rng() % 5 < 3 ? (int)(rng() % 3) : (int)(rng() % 18);     /* finer step: larger q (escapes up to 8206) */
                int E4 = (int)floor(4 * log2(A)) - 4 * boost - (int)(rng() % 4);
                bsc_t s = PREGAIN < 0 ? band_scale_nogain(E4 - 2 * ms) : band_scale(E4 - 2 * ms, (uint32_t)PREGAIN);
                double sc = exp2(E4 / 4.0), gs = PREGAIN < 0 ? 1.0 : PREGAIN / 32768.0;
                for (int i = 12 * b; i < 12 * b + 12; i++) {
                    double r = rngu(); r = r * r * r;
                    double tgt = A * r / sc;
                    uint32_t q = (uint32_t)floor(pow(tgt, 0.75) + rngu());
                    if (q > 8206) q = 8206;
                    if (i >= nz) q = 0;
                    while (q && pow(q, 4.0 / 3.0) * sc > peak * 1.0001) q--;
                    int sg = rng() & 1 ? -1 : 1;
                    M[c][i] = sg * pow(q, 4.0 / 3.0) * sc * gs;
                    Mf[c][i] = sg * requant(q, s, NULL);
                }
            }
        }
        for (int i = 0; i < 576; i++) {
            if (ms) {
                xd[0][i] = (M[0][i] + M[1][i]) / sqrt(2.0); xd[1][i] = (M[0][i] - M[1][i]) / sqrt(2.0);
                xf[0][i] = sat32((i128)Mf[0][i] + Mf[1][i], S_MS); xf[1][i] = sat32((i128)Mf[0][i] - Mf[1][i], S_MS);
            } else { xd[0][i] = M[0][i]; xd[1][i] = M[1][i]; xf[0][i] = Mf[0][i]; xf[1][i] = Mf[1][i]; }
        }
        if (ms && (bt[0] == 2) != (bt[1] == 2)) { bt[1] = bt[0]; nl[1] = nl[0]; }   /* MS needs equal block types (standard) */
        for (int c = 0; c < 2; c++) granule_channel(c, bt[c], nl[c], g == 0, xd[c], xf[c]);
    }
    print_stats("random");
    return 0;
}

int main(int argc, char **argv) {
    if (argc < 2) { fprintf(stderr, "usage: fixed_model requant|chain STAGE|random [options]\n"); return 2; }
    const char *cmd = argv[1], *stage = NULL; long long seed = 1; int ngr = 2000; double peak = 1.6;
    int i = 2;
    if (!strcmp(cmd, "chain")) { if (argc < 3) return 2; stage = argv[2]; i = 3; }
    for (; i < argc; i++) {
        if (!strcmp(argv[i], "--frac") && i + 1 < argc) F = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--subfrac") && i + 1 < argc) SF = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--imdct-q") && i + 1 < argc) CQ = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--dct-q") && i + 1 < argc) DQ = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--tq") && i + 1 < argc) TQ = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--interp") && i + 1 < argc) INTERP = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--mode") && i + 1 < argc) MULH = !strcmp(argv[++i], "mulh");
        else if (!strcmp(argv[i], "--seed") && i + 1 < argc) seed = atoll(argv[++i]);
        else if (!strcmp(argv[i], "--granules") && i + 1 < argc) ngr = atoi(argv[++i]);
        else if (!strcmp(argv[i], "--peak") && i + 1 < argc) peak = atof(argv[++i]);
        else if (!strcmp(argv[i], "--pregain") && i + 1 < argc) PREGAIN = atol(argv[++i]);
        else if (!strcmp(argv[i], "--sub-out") && i + 1 < argc) fsub = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--words-out") && i + 1 < argc) fwords = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--xr-out") && i + 1 < argc) fxr = fopen(argv[++i], "wb");
        else { fprintf(stderr, "unknown option %s\n", argv[i]); return 2; }
    }
    if (PREGAIN > 32768) { fprintf(stderr, "pre-gain above unity\n"); return 2; }
    if (F < 8 || F > 30 || SF < 8 || SF > 30 || CQ < 16 || CQ > 31 || DQ < 16 || DQ > 30 || TQ < 8 || TQ > 22 || (INTERP != 2 && INTERP != 3)) { fprintf(stderr, "bad format parameters\n"); return 2; }
    init_tables();
    int r;
    if (!strcmp(cmd, "requant")) r = cmd_requant();
    else if (!strcmp(cmd, "chain")) r = cmd_chain(stage);
    else if (!strcmp(cmd, "random")) r = cmd_random(seed, ngr, peak);
    else { fprintf(stderr, "unknown command %s\n", cmd); r = 2; }
    if (fsub) fclose(fsub); if (fwords) fclose(fwords); if (fxr) fclose(fxr);
    return r;
}
