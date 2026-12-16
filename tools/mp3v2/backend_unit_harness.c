// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-17 host harness (own code, Tau Alpha): the back end from the spectrum interface to PCM, through the REAL firmware glue and driver:
 *   fw2/decode/mp3v2/imdct.c (WP-16) -> dct32.c + unit_glue.c (WP-17) -> fw2/decode/poly_hw.c (the existing driver, built with P2_HOST) -> a register-level model
 *   of the window unit (this file) whose arithmetic is the unit's golden model sim/mp3_poly_model_core.h (unchanged; tables from tools/gen_mp3_poly_rom.py).
 * The register model keeps the RTL protocol of docs/specs/features/mera/MP3_WINDOW_UNIT_ABI_2026-11-25.md section 6: CTL bit 0 clear (busy while it clears), bit 1 go
 * (accepted only with 64 words pending and the unit idle), PUSH ignored while busy and after 64 words, ST bit 1 busy, IDX/OUT {R, L}. Protocol slips are counted.
 *
 *   backend_unit_harness IN.rec [--pcm F.s16] [--wide F.f64] [--selftest] [--absent] [--never N] [--never-clear] [--corrupt] [--busy B] [--randbusy SEED]
 *   backend_unit_harness --dct IN.i32 OUT.i32          the DCT32 alone: slots of 32 int32 (Q5.27) -> 32 words each; prints {"sat": n}
 *
 * IN.rec (little endian), per granule: int32 nch, clear (1: clear the unit before this granule, the standard's V = 0), 0, 0; then per channel the WP-16 record:
 * int32 ch, block_type, flags, n_long_sb, nz_lines, 3 x 0, int32 xr[576] (Q4.28, interface order).
 * --pcm: the glue's output per granule (576 x nch int16). --wide: per accepted go, 64 doubles: the unit's sum before its rounding (sum / 2^26, in LSB), channel 0
 * then channel 1, the wide domain of the review. --never N: the N-th go (from 0) never finishes. --never-clear: the unit's clear never finishes. --corrupt:
 * output sample 5 of channel 0 is off by one (a faulty unit for the self-test). Prints one JSON line. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include TABLES_H
#include "mp3_poly_model_core.h"
#include "imdct.h"
#include "dct32.h"
#include "unit_glue.h"
#include "mp3v2_api.h"
#include "fw2/decode/mp3_poly_hw.h"

/* ---------------------------------------------------------------- the register-level unit model */
static int32_t u_words[64];
static int u_pending, u_idx;
static long u_busy;                 /* polls left until idle; -1 = never */
static short u_out[2][32];
static long u_gos, u_ign_push, u_ign_go, u_read_busy, u_clears, u_never_at = -1, u_busy_len = 3;
static int u_never_clear, u_corrupt;
static uint32_t u_pushsum;          /* checksum of every PUSH write, in order (equal to the rv32 build's, M-1001) */
static unsigned long long u_rng;
static FILE *fwide;

/* the unit's sums before the rounding constant and the shift (the same taps and coefficients as window() of the golden model) */
static void window_wide(int ch, double *o)
{
    int64_t s = 0;
    for (int x = 0; x < 8; x++) { s += (int64_t)word(ch, 0, x) * poly_coef_tab[2 * x]; s += (int64_t)word(ch, 0, 8 + x) * -poly_coef_tab[2 * x + 1]; }
    o[0] = (double)s / 67108864.0;
    s = 0;
    for (int x = 0; x < 8; x++) s += (int64_t)word(ch, 16, x) * poly_coef_tab[256 + x];
    o[16] = (double)s / 67108864.0;
    for (int i = 1; i < 16; i++) {
        int64_t s1 = 0, s2 = 0;
        for (int x = 0; x < 8; x++) {
            int c1 = poly_coef_tab[16 + (i - 1) * 16 + 2 * x], c2 = poly_coef_tab[16 + (i - 1) * 16 + 2 * x + 1];
            int lo = word(ch, i, x), hi = word(ch, i, 8 + x);
            s1 += (int64_t)lo * c1; s2 += (int64_t)lo * c2; s1 += (int64_t)hi * -c2; s2 += (int64_t)hi * c1;
        }
        o[i] = (double)s1 / 67108864.0; o[32 - i] = (double)s2 / 67108864.0;
    }
}

static long next_busy(void)
{
    if (u_rng) { u_rng = u_rng * 6364136223846793005ULL + 1442695040888963407ULL; return (long)((u_rng >> 33) % 301); }
    return u_busy_len;
}

void mera_reg_wr(uint32_t a, uint32_t v)
{
    switch (a) {
    case 0x80000100u:
        if (v & 1u) {                                   /* clear: history zeroed, a pending partial push discarded */
            memset(ring, 0, sizeof ring); head[0] = head[1] = 0; u_pending = 0; u_clears++;
            u_busy = u_never_clear ? -1 : 2;
        }
        if (v & 2u) {
            if (u_pending != 64 || u_busy != 0) { u_ign_go++; break; }
            push(0, u_words); push(1, u_words + 32);
            window(0, u_out[0]); window(1, u_out[1]);
            if (u_corrupt) u_out[0][5]++;
            if (fwide) { double w[64]; window_wide(0, w); window_wide(1, w + 32); fwrite(w, 8, 64, fwide); }
            u_pending = 0;
            u_busy = u_gos == u_never_at ? -1 : next_busy();
            u_gos++;
        }
        break;
    case 0x80000104u:
        u_pushsum = u_pushsum * 31u + v;
        if (u_busy != 0 || u_pending >= 64) { u_ign_push++; break; }
        u_words[u_pending++] = (int32_t)v;
        break;
    case 0x80000108u: u_idx = (int)(v & 31u); break;
    default: fprintf(stderr, "write to unknown register %08x\n", a); exit(3);
    }
}

uint32_t mera_reg_rd(uint32_t a)
{
    switch (a) {
    case 0x80000110u:
        if (u_busy < 0) return 3u;
        if (u_busy > 0) { u_busy--; return 3u; }
        return 1u;
    case 0x8000010Cu:
        if (u_busy != 0) u_read_busy++;
        return (uint32_t)(uint16_t)u_out[0][u_idx] | ((uint32_t)(uint16_t)u_out[1][u_idx] << 16);
    default: fprintf(stderr, "read of unknown register %08x\n", a); exit(3);
    }
}

/* ---------------------------------------------------------------- DCT32 alone */
static int dct_only(const char *in, const char *out)
{
    FILE *fi = fopen(in, "rb"), *fo = fopen(out, "wb");
    if (!fi || !fo) return 2;
    int32_t s[32], w[32];
    unsigned long long sat = 0, n = 0;
    while (fread(s, 4, 32, fi) == 32) { sat += mp3v2_dct32(s, w); fwrite(w, 4, 32, fo); n++; }
    fclose(fi); fclose(fo);
    printf("{\"slots\": %llu, \"sat\": %llu}\n", n, sat);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc >= 4 && !strcmp(argv[1], "--dct")) return dct_only(argv[2], argv[3]);
    if (argc < 2) { fprintf(stderr, "usage: backend_unit_harness IN.rec [options]\n"); return 2; }
    FILE *fp = NULL;
    int selftest = 0, absent = 0;
    for (int i = 2; i < argc; i++) {
        if (!strcmp(argv[i], "--pcm") && i + 1 < argc) fp = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--wide") && i + 1 < argc) fwide = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--selftest")) selftest = 1;
        else if (!strcmp(argv[i], "--absent")) absent = 1;
        else if (!strcmp(argv[i], "--never") && i + 1 < argc) u_never_at = atol(argv[++i]);
        else if (!strcmp(argv[i], "--never-clear")) u_never_clear = 1;
        else if (!strcmp(argv[i], "--corrupt")) u_corrupt = 1;
        else if (!strcmp(argv[i], "--busy") && i + 1 < argc) u_busy_len = atol(argv[++i]);
        else if (!strcmp(argv[i], "--randbusy") && i + 1 < argc) u_rng = (unsigned long long)atoll(argv[++i]) * 2654435761ULL + 1;
        else { fprintf(stderr, "bad option %s\n", argv[i]); return 2; }
    }
    FILE *f = fopen(argv[1], "rb");
    if (!f) { perror("input"); return 2; }
    tau_poly_hw_enable = absent ? 0 : 1;
    static mp3v2_imdct_state_t st[2];
    static int32_t sub[2][18][32], work[64], xr[576];
    static int16_t pcm[1152];
    mp3v2_imdct_reset(&st[0]); mp3v2_imdct_reset(&st[1]);
    mp3v2_unit_cnt_t cnt = { 0, 0 };
    long granules = 0, canary = 0, st_runs = 0, st_pass = 0;
    uint32_t flags = 0;
    int32_t gh[4], h[8];
    while (fread(gh, 4, 4, f) == 4) {
        int nch = gh[0];
        if (nch < 1 || nch > 2) { fprintf(stderr, "bad granule record\n"); return 2; }
        for (int c = 0; c < nch; c++) {
            if (fread(h, 4, 8, f) != 8 || fread(xr, 4, 576, f) != 576) { fprintf(stderr, "short record\n"); return 2; }
            mp3v2_gr_meta_t m = { (uint8_t)h[1], (uint8_t)h[2], (uint8_t)h[3], 0, (uint16_t)h[4], 0 };
            mp3v2_imdct_channel(&st[c], xr, &m, sub[c]);
        }
        if (gh[1] || granules == 0) {                       /* stream start or the oracle's synthesis reset: the decoder clears (and may self-test) */
            if (selftest) { st_runs++; st_pass += mp3v2_unit_selftest(); }
            else tau_poly_hw_clear();
        }
        for (int i = 0; i < 576 * nch; i++) pcm[i] = 0x5A5A;
        flags |= mp3v2_unit_granule(&sub[0][0][0], &sub[1][0][0], nch, work, pcm, &cnt);
        for (int i = 0; i < 576 * nch; i++) canary += pcm[i] == 0x5A5A;
        if (fp) fwrite(pcm, 2, (size_t)(576 * nch), fp);
        granules++;
    }
    fclose(f);
    if (fp) fclose(fp);
    if (fwide) fclose(fwide);
    printf("{\"granules\": %ld, \"gos\": %ld, \"ignored_push\": %ld, \"ignored_go\": %ld, \"read_busy\": %ld, \"clears\": %ld, \"flags\": %u, \"sat_word\": %u, "
           "\"silent_slots\": %u, \"stat_slots\": %u, \"stat_timeout\": %u, \"stat_mismatch\": %u, \"stat_silent\": %u, \"enable\": %d, \"imdct_sat\": %u, "
           "\"selftest_runs\": %ld, \"selftest_pass\": %ld, \"canary\": %ld, \"push_checksum\": %u}\n",
           granules, u_gos, u_ign_push, u_ign_go, u_read_busy, u_clears, flags, cnt.sat_word, cnt.silent_slots, tau_poly_stat_slots, tau_poly_stat_timeout,
           tau_poly_stat_mismatch, tau_poly_stat_silent, tau_poly_hw_enable, st[0].sat + st[1].sat, st_runs, st_pass, canary, u_pushsum);
    return 0;
}
