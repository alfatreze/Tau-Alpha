// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-16 host harness (own code, Tau Alpha): runs fw2/decode/mp3v2/imdct.c on granule-channel records and compares it with an independent float64
 * DIRECT-FORM back end written from the standard's formulas (O(n^2) IMDCT, the standard's windows, alias butterflies, overlap, inversion; the same formulas
 * as tools/mp3v2/ref_backend.py, which the test cross-checks against this reference).
 *
 *   imdct_harness IN.rec [--sub-out F.i32] [--ref-out F.f64]     -> one JSON line on stdout
 *
 * Record (little endian): int32 ch, block_type, flags, n_long_sb, nz_lines, 3 x pad; int32 xr[576] (Q4.28, interface order).
 * The reference reads xr / 2^28 (zero when the ZERO flag is set: the fixed code must not read xr then, and the test puts garbage there).
 * Errors are in full-scale units (1.0 = 16-bit full scale), output of the fixed code / 2^27 against the reference, both with their own overlap state. */
#include <math.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "imdct.c"

static double CS[8], CA[8], C36[36][18], C12[12][6], WIN[4][36], W12[12];

static void init(void)
{
    static const double c[8] = { -0.6, -0.535, -0.33, -0.185, -0.095, -0.041, -0.0142, -0.0037 };
    for (int i = 0; i < 8; i++) { CS[i] = 1 / sqrt(1 + c[i] * c[i]); CA[i] = c[i] / sqrt(1 + c[i] * c[i]); }
    for (int i = 0; i < 36; i++) {
        double s36 = sin(M_PI / 36 * (i + 0.5));
        WIN[0][i] = s36;
        WIN[1][i] = i < 18 ? s36 : i < 24 ? 1.0 : i < 30 ? sin(M_PI / 12 * (i - 18 + 0.5)) : 0.0;
        WIN[3][i] = i < 6 ? 0.0 : i < 12 ? sin(M_PI / 12 * (i - 6 + 0.5)) : i < 18 ? 1.0 : s36;
        for (int k = 0; k < 18; k++) C36[i][k] = cos(M_PI / 72 * (2 * i + 1 + 18) * (2 * k + 1));
    }
    for (int i = 0; i < 12; i++) {
        W12[i] = sin(M_PI / 12 * (i + 0.5));
        for (int k = 0; k < 6; k++) C12[i][k] = cos(M_PI / 24 * (2 * i + 1 + 6) * (2 * k + 1));
    }
}

static double DPREV[2][32][18];

/* the float64 reference of one granule-channel: x (576, interface order) -> s[32][18] */
static void ref(int ch, int bt, int nl, double *x, double s[32][18])
{
    int nb = bt != 2 ? 31 : (nl > 0 ? nl - 1 : 0);
    for (int b = 0; b < nb; b++)
        for (int i = 0; i < 8; i++) {
            int lo = 18 * b + 17 - i, up = 18 * b + 18 + i; double l = x[lo], u = x[up];
            x[lo] = l * CS[i] - u * CA[i]; x[up] = u * CS[i] + l * CA[i];
        }
    for (int sb = 0; sb < 32; sb++) {
        double z[36] = { 0 };
        if (sb < nl) {
            int wt = bt == 2 ? 0 : bt;
            for (int i = 0; i < 36; i++) { double a = 0; for (int k = 0; k < 18; k++) a += x[18 * sb + k] * C36[i][k]; z[i] = a * WIN[wt][i]; }
        } else
            for (int w = 0; w < 3; w++)
                for (int i = 0; i < 12; i++) { double a = 0; for (int k = 0; k < 6; k++) a += x[18 * sb + 3 * k + w] * C12[i][k]; z[6 + 6 * w + i] += a * W12[i]; }
        for (int i = 0; i < 18; i++) { s[sb][i] = z[i] + DPREV[ch][sb][i]; DPREV[ch][sb][i] = z[18 + i]; }
        if (sb & 1) for (int i = 1; i < 18; i += 2) s[sb][i] = -s[sb][i];
    }
}

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "usage: imdct_harness IN.rec [--sub-out F] [--ref-out F]\n"); return 2; }
    FILE *fs = NULL, *fr = NULL;
    for (int i = 2; i < argc; i++) {
        if (!strcmp(argv[i], "--sub-out") && i + 1 < argc) fs = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--ref-out") && i + 1 < argc) fr = fopen(argv[++i], "wb");
        else { fprintf(stderr, "bad option %s\n", argv[i]); return 2; }
    }
    init();
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror("input"); return 2; }
    static mp3v2_imdct_state_t st[2];
    mp3v2_imdct_reset(&st[0]); mp3v2_imdct_reset(&st[1]); st[0].sat = st[1].sat = 0;
    int32_t h[8], xr[576]; static int32_t sub[18][32];
    double emax = 0, esum2 = 0, esum = 0, esumu = 0, ymax = 0, emax_by_bt[5] = { 0 };
    long long n = 0, recs = 0, types[5] = { 0 };
    while (fread(h, 4, 8, f) == 8 && fread(xr, 4, 576, f) == 576) {
        int ch = h[0] & 1, bt = h[1] & 3, fl = h[2], nl = bt == 2 ? h[3] : 32;
        mp3v2_gr_meta_t m = { (uint8_t)bt, (uint8_t)fl, (uint8_t)h[3], 0, (uint16_t)h[4], 0 };
        double x[576];
        for (int i = 0; i < 576; i++) x[i] = (fl & MP3V2_GRF_ZERO) ? 0.0 : ldexp((double)xr[i], -28);
        if (fl & MP3V2_GRF_RESET) memset(DPREV[ch], 0, sizeof DPREV[ch]);
        double s[32][18];
        ref(ch, bt, nl, x, s);
        mp3v2_imdct_channel(&st[ch], xr, &m, sub);
        int cls = bt == 2 && nl ? 4 : bt;
        types[cls]++; recs++;
        for (int sb = 0; sb < 32; sb++)
            for (int i = 0; i < 18; i++) {
                double es = ldexp((double)sub[i][sb], -27) - s[sb][i], e = fabs(es);
                esum += es; esumu += (sb & i & 1) ? -es : es;          /* the error before the frequency inversion: a bias keeps its sign */
                if (e > emax) emax = e;
                if (e > emax_by_bt[cls]) emax_by_bt[cls] = e;
                if (fabs(s[sb][i]) > ymax) ymax = fabs(s[sb][i]);
                esum2 += e * e; n++;
            }
        if (fs) fwrite(sub, 4, 576, fs);
        if (fr) { double t[18][32]; for (int sb = 0; sb < 32; sb++) for (int i = 0; i < 18; i++) t[i][sb] = s[sb][i]; fwrite(t, 8, 576, fr); }
    }
    fclose(f);
    if (fs) fclose(fs);
    if (fr) fclose(fr);
    printf("{\"records\": %lld, \"types\": [%lld, %lld, %lld, %lld, %lld], \"max_err\": %.6e, \"log2_max_err\": %.3f, \"rms_err\": %.6e, \"mean_err\": %.6e, \"mean_err_uninverted\": %.6e, "
           "\"max_err_by_type\": [%.4e, %.4e, %.4e, %.4e, %.4e], \"max_abs_out\": %.6f, \"sat\": %u}\n",
           recs, types[0], types[1], types[2], types[3], types[4], emax, emax > 0 ? log2(emax) : -999.0, n ? sqrt(esum2 / n) : 0.0, n ? esum / n : 0.0, n ? esumu / n : 0.0,
           emax_by_bt[0], emax_by_bt[1], emax_by_bt[2], emax_by_bt[3], emax_by_bt[4], ymax, st[0].sat + st[1].sat);
    return 0;
}
