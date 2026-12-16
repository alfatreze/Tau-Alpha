// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-18 host harness (own code, Tau Alpha): the WHOLE decoder (fw2/decode/mp3v2/mp3v2_decode.c and every stage) over a stream file, through the real
 * fw2/decode/poly_hw.c and a register-level model of the window unit whose arithmetic is the unit's golden model sim/mp3_poly_model_core.h (the same model as
 * tools/mp3v2/backend_unit_harness.c, WP-17; protocol of docs/specs/features/mera/MP3_WINDOW_UNIT_ABI_2026-11-25.md section 6). Frames come from tools/mp3v2/frame_walk.h.
 *
 *   decode_harness IN [--pcm F.s16] [--wide F.f64] [--rec F.i32] [--trace F.bin] [--max N] [--land L] [--prefix K] [--pregain Q] [--pregain-at F Q]
 *                     [--snapshot K] [--second IN2] [--unconfirmed-last] [--no-tag] [--absent] [--calls F.txt] [--badarg]
 * --rec: per frame 8 int32: frame index, status, flags, consumed, conceal, main_data_begin, ch, spf (frames below --land are not decoded and not recorded).
 * --wide: per accepted go 64 doubles, the unit's sums before its rounding (LSB): channel 0 then channel 1. --trace: per decoded granule (MP3V2_DEC_TRACE):
 * int32 nch, then per channel 8 bytes of meta and 576 int32 of the interface spectrum. --land L: decoding starts at frame L (a seek); --prefix K: before that,
 * frames 0..K-1 are decoded and mp3v2_reset is called (reset-then-decode against init-then-decode, M-204). --snapshot K: at frame K the state is byte-copied to
 * another address (with the unit model's history), the rest is decoded by the original and then by the copy (M-103). --second: after the stream, mp3v2_init and
 * a second stream into the same outputs (M-203). Prints one JSON line. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include TABLES_H
#include "mp3_poly_model_core.h"
#include "mp3v2_api.h"
#include "spectrum.h"
#include "fw2/decode/mp3_poly_hw.h"
#include "frame_walk.h"

/* ---------------------------------------------------------------- the register-level unit model (as in backend_unit_harness.c) */
static int32_t u_words[64];
static int u_pending, u_idx;
static long u_busy;
static short u_out[2][32];
static long u_gos, u_ign_push, u_ign_go, u_read_busy, u_clears;
static uint32_t u_pushsum;
static FILE *fwide;
static int in_decode;                /* the wide dump covers frame calls only (not the self-test of init/reset) */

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

void mera_reg_wr(uint32_t a, uint32_t v)
{
    switch (a) {
    case 0x80000100u:
        if (v & 1u) { memset(ring, 0, sizeof ring); head[0] = head[1] = 0; u_pending = 0; u_clears++; u_busy = 2; }
        if (v & 2u) {
            if (u_pending != 64 || u_busy != 0) { u_ign_go++; break; }
            push(0, u_words); push(1, u_words + 32);
            window(0, u_out[0]); window(1, u_out[1]);
            if (fwide && in_decode) { double w[64]; window_wide(0, w); window_wide(1, w + 32); fwrite(w, 8, 64, fwide); }
            u_pending = 0; u_busy = 3; u_gos++;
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
    case 0x80000110u: if (u_busy > 0) { u_busy--; return 3u; } return 1u;
    case 0x8000010Cu: if (u_busy != 0) u_read_busy++; return (uint32_t)(uint16_t)u_out[0][u_idx] | ((uint32_t)(uint16_t)u_out[1][u_idx] << 16);
    default: fprintf(stderr, "read of unknown register %08x\n", a); exit(3);
    }
}

/* the unit model's and poly_hw.c's mutable state, for the snapshot test */
typedef struct { int ring[2][16][32], head[2], pending, idx, enable; long busy; int32_t words[64]; short out[2][32]; } unit_snap_t;
static void unit_save(unit_snap_t *s)
{
    memcpy(s->ring, ring, sizeof ring); memcpy(s->head, head, sizeof head); s->pending = u_pending; s->idx = u_idx; s->busy = u_busy;
    memcpy(s->words, u_words, sizeof u_words); memcpy(s->out, u_out, sizeof u_out); s->enable = tau_poly_hw_enable;
}
static void unit_load(const unit_snap_t *s)
{
    memcpy(ring, s->ring, sizeof ring); memcpy(head, s->head, sizeof head); u_pending = s->pending; u_idx = s->idx; u_busy = s->busy;
    memcpy(u_words, s->words, sizeof u_words); memcpy(u_out, s->out, sizeof u_out); tau_poly_hw_enable = s->enable;
}

/* ---------------------------------------------------------------- the spectrum trace (per-stage golden) */
static FILE *ftrace;
void mp3v2_dec_trace_granule(const mp3v2_granule_t *g)
{
    if (!ftrace) return;
    int32_t n = g->nch;
    fwrite(&n, 4, 1, ftrace);
    for (int c = 0; c < g->nch; c++) { fwrite(&g->meta[c], 8, 1, ftrace); fwrite(g->xr[c], 4, 576, ftrace); }
}

/* ---------------------------------------------------------------- the run */
static uint8_t *slurp(const char *path, uint32_t *n)
{
    FILE *f = fopen(path, "rb");
    if (!f) return NULL;
    fseek(f, 0, SEEK_END); long sz = ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *b = malloc(sz ? (size_t)sz + 64 : 64);
    if (!b || fread(b, 1, (size_t)sz, f) != (size_t)sz) { fclose(f); free(b); return NULL; }
    fclose(f); *n = (uint32_t)sz;
    return b;
}

#define CANARY 0x5A5A
static FILE *fpcm, *frec, *fcalls;
static long n_status[8], canary_bad, consumed_bad, pairs, frames_out, resync_bytes;
static uint32_t pcm_hash = 2166136261u;
static int16_t pcmbuf[MP3V2_PCM_SAMPLES_MAX + 16];

static void call_log(char c) { if (fcalls) fputc(c, fcalls); }

/* decode one frame with the canary check, the records and the outputs; returns the status */
static mp3v2_status_t one(mp3v2_state_t *st, const uint8_t *f, uint32_t len, uint32_t flags, long idx, int out)
{
    mp3v2_frame_info_t fi;
    for (int i = 0; i < (int)(sizeof pcmbuf / 2); i++) pcmbuf[i] = CANARY;
    call_log('D');
    in_decode = out;
    mp3v2_status_t s = mp3v2_decode_frame(st, f, len, flags, pcmbuf, &fi);
    in_decode = 0;
    uint32_t n = (s == MP3V2_ST_OK || s == MP3V2_ST_WARMUP || s == MP3V2_ST_CONCEALED) ? (uint32_t)fi.spf * fi.ch : 0u;
    for (uint32_t i = n; i < sizeof pcmbuf / 2; i++) canary_bad += pcmbuf[i] != CANARY;
    if (s >= 0 && fi.consumed != len) consumed_bad++;
    if (s < 0 && fi.consumed != 0) consumed_bad++;
    if (!out) return s;
    n_status[s + 4]++;
    for (uint32_t i = 0; i < n; i++) { pcm_hash = (pcm_hash ^ (uint16_t)pcmbuf[i]) * 16777619u; }
    if (n) { pairs += fi.spf; if (fpcm) fwrite(pcmbuf, 2, n, fpcm); }
    if (frec) { int32_t r[8] = { (int32_t)idx, s, fi.flags, (int32_t)fi.consumed, fi.conceal, fi.main_data_begin, fi.ch, fi.spf }; fwrite(r, 4, 8, frec); }
    frames_out++;
    return s;
}

typedef struct { uint32_t off, len; } frame_t;
static frame_t *walk(const uint8_t *d, uint32_t n, long *count)
{
    uint32_t a, b, p, skipped = 0, len;
    fw_container(d, n, &a, &b);
    long cap = 1024, k = 0;
    frame_t *fr = malloc(sizeof *fr * (size_t)cap);
    p = a;
    while ((len = fw_next(d, &p, b, &skipped))) {
        if (k == cap) { cap *= 2; fr = realloc(fr, sizeof *fr * (size_t)cap); }
        fr[k].off = p; fr[k].len = len; k++;
        p += len;
    }
    resync_bytes += skipped;
    *count = k;
    return fr;
}

static void print_stats(const char *name, const mp3v2_stats_t *s)
{
    printf("\"%s\": {\"frames\": %u, \"ok\": %u, \"warmup\": %u, \"concealed\": %u, \"dropped\": %u, \"tag_frames\": %u, \"restarts\": %u, \"rate_changes\": %u, "
           "\"sat_requant\": %u, \"sat_imdct\": %u, \"sat_word\": %u, \"unit_silent_slots\": %u, \"rail_samples\": %u, \"pregain_frames\": %u, \"warmup_run_max\": %u, "
           "\"last_conceal\": %u, \"mixed8k\": %u}", name, s->frames, s->ok, s->warmup, s->concealed, s->dropped, s->tag_frames, s->restarts, s->rate_changes,
           s->sat_requant, s->sat_imdct, s->sat_word, s->unit_silent_slots, s->rail_samples, s->pregain_frames, s->warmup_run_max, s->last_conceal, s->mixed8k);
}

static int badarg_checks(void)
{
    static mp3v2_state_t st;
    static const uint8_t junk[4] = { 0xFF, 0xFB, 0x90, 0x00 };
    mp3v2_frame_info_t fi;
    int ok = 1;
    memset(&st, 0x33, sizeof st);
    ok &= mp3v2_decode_frame(&st, junk, 4, 0, pcmbuf, &fi) == MP3V2_ST_BAD_ARG;              /* no init: no magic */
    ok &= mp3v2_init(NULL) == MP3V2_ST_BAD_ARG;
    mp3v2_init(&st);
    ok &= mp3v2_decode_frame(NULL, junk, 4, 0, pcmbuf, &fi) == MP3V2_ST_BAD_ARG;
    ok &= mp3v2_decode_frame(&st, NULL, 4, 0, pcmbuf, &fi) == MP3V2_ST_BAD_ARG;
    ok &= mp3v2_decode_frame(&st, junk, 4, 0, NULL, &fi) == MP3V2_ST_BAD_ARG;
    ok &= mp3v2_decode_frame(&st, junk, 4, 0, pcmbuf, NULL) == MP3V2_ST_BAD_ARG;
    return ok;
}

/* every Layer III header (version, rate, bitrate, mode): mp3v2_preroll_frames for CBR and VBR, one line each "ver ri br mode side kbps rate n_cbr n_vbr" */
static int preroll_table(void)
{
    static const uint8_t vb[3] = { 0xFB, 0xF3, 0xE3 };        /* MPEG-1, MPEG-2, MPEG-2.5; layer III; no CRC */
    for (int v = 0; v < 3; v++)
        for (int ri = 0; ri < 3; ri++)
            for (int br = 1; br < 15; br++)
                for (int mode = 0; mode < 4; mode++) {
                    uint8_t b[4] = { 0xFF, vb[v], (uint8_t)((br << 4) | (ri << 2)), (uint8_t)(mode << 6) };
                    mp3v2_hdr_t h;
                    if (mp3v2_hdr_parse(b, &h) != MP3V2_ST_OK) { printf("bad %d %d %d %d\n", v, ri, br, mode); continue; }
                    printf("%d %d %d %d %u %u %u %u %u\n", v, ri, br, mode, h.side_bytes, h.kbps, h.rate_hz, mp3v2_preroll_frames(&h, 0), mp3v2_preroll_frames(&h, 1));
                }
    printf("null %u\n", mp3v2_preroll_frames(NULL, 0));
    return 0;
}

int main(int argc, char **argv)
{
    if (argc < 2) { fprintf(stderr, "usage: decode_harness IN [options]\n"); return 2; }
    if (!strcmp(argv[1], "--preroll-table")) return preroll_table();
    const char *second = NULL;
    long maxf = -1, land = 0, prefix = 0, pg_at = -1, snapshot = -1;
    uint32_t pregain = 32768, pg_val = 32768;
    int unconf_last = 0, no_tag = 0, absent = 0, badarg = 0;
    for (int i = 2; i < argc; i++) {
        if (!strcmp(argv[i], "--pcm") && i + 1 < argc) fpcm = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--wide") && i + 1 < argc) fwide = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--rec") && i + 1 < argc) frec = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--trace") && i + 1 < argc) ftrace = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--calls") && i + 1 < argc) fcalls = fopen(argv[++i], "wb");
        else if (!strcmp(argv[i], "--max") && i + 1 < argc) maxf = atol(argv[++i]);
        else if (!strcmp(argv[i], "--land") && i + 1 < argc) land = atol(argv[++i]);
        else if (!strcmp(argv[i], "--prefix") && i + 1 < argc) prefix = atol(argv[++i]);
        else if (!strcmp(argv[i], "--pregain") && i + 1 < argc) pregain = (uint32_t)atol(argv[++i]);
        else if (!strcmp(argv[i], "--pregain-at") && i + 2 < argc) { pg_at = atol(argv[++i]); pg_val = (uint32_t)atol(argv[++i]); }
        else if (!strcmp(argv[i], "--snapshot") && i + 1 < argc) snapshot = atol(argv[++i]);
        else if (!strcmp(argv[i], "--second") && i + 1 < argc) second = argv[++i];
        else if (!strcmp(argv[i], "--unconfirmed-last")) unconf_last = 1;
        else if (!strcmp(argv[i], "--no-tag")) no_tag = 1;
        else if (!strcmp(argv[i], "--absent")) absent = 1;
        else if (!strcmp(argv[i], "--badarg")) badarg = 1;
        else { fprintf(stderr, "bad option %s\n", argv[i]); return 2; }
    }
    tau_poly_hw_enable = absent ? 0 : 1;
    static mp3v2_state_t st;
    const char *files[2] = { argv[1], second };
    long nframes_total = 0, snap_equal = -1, selftest_ok = -1;
    uint32_t push_after_init = 0;
    uint32_t snap_hash_a = 0, snap_hash_b = 0;
    mp3v2_stats_t snap_stats_a, snap_stats_b;
    memset(&snap_stats_a, 0, sizeof snap_stats_a); memset(&snap_stats_b, 0, sizeof snap_stats_b);
    for (int fi_ = 0; fi_ < 2 && files[fi_]; fi_++) {
        uint32_t n;
        uint8_t *d = slurp(files[fi_], &n);
        if (!d) { fprintf(stderr, "cannot read %s\n", files[fi_]); return 2; }
        long nf;
        frame_t *fr = walk(d, n, &nf);
        if (maxf >= 0 && nf > maxf) nf = maxf;
        nframes_total += nf;
        call_log('I');
        if (mp3v2_init(&st) != MP3V2_ST_OK) return 4;
        selftest_ok = st.unit_ok;
        if (fi_ == 0) push_after_init = u_pushsum;
        if (pregain != 32768) { call_log('P'); mp3v2_set_pregain(&st, pregain); }
        long start = 0;
        if (fi_ == 0 && land > 0) {
            for (long k = 0; k < prefix && k < nf; k++) one(&st, d + fr[k].off, fr[k].len, 0, k, 0);
            if (prefix > 0) { call_log('R'); mp3v2_reset(&st); }
            start = land;
        }
        for (long k = start; k < nf; k++) {
            uint32_t fl = 0;
            if (k == 0 && !no_tag && fw_is_tag(d + fr[k].off, fr[k].len)) fl |= MP3V2_IN_TAG_FRAME;
            if (unconf_last && k == nf - 1) fl |= MP3V2_IN_UNCONFIRMED;
            if (k == pg_at) { call_log('P'); mp3v2_set_pregain(&st, pg_val); }
            if (fi_ == 0 && k == snapshot) {                                  /* M-103: the copy lives elsewhere and decodes on identically */
                mp3v2_state_t *cp = malloc(sizeof *cp + 64);
                unit_snap_t us; unit_save(&us);
                memcpy((uint8_t *)cp, &st, sizeof st);
                uint32_t keep_hash = pcm_hash;
                pcm_hash = 2166136261u;
                FILE *keep_pcm = fpcm, *keep_rec = frec, *keep_w = fwide, *keep_t = ftrace;
                for (long j = k; j < nf; j++) one(&st, d + fr[j].off, fr[j].len, (unconf_last && j == nf - 1) ? MP3V2_IN_UNCONFIRMED : 0, j, 1);
                snap_hash_a = pcm_hash; snap_stats_a = st.stats;
                long ks[8]; memcpy(ks, n_status, sizeof ks); long kp = pairs, kfo = frames_out; uint32_t keep_a = pcm_hash;
                fpcm = frec = fwide = ftrace = NULL;
                unit_load(&us);
                memset(&st, 0xEE, sizeof st);                                  /* the original is gone: only the copy decodes */
                pcm_hash = 2166136261u;
                for (long j = k; j < nf; j++) one(cp, d + fr[j].off, fr[j].len, (unconf_last && j == nf - 1) ? MP3V2_IN_UNCONFIRMED : 0, j, 1);
                snap_hash_b = pcm_hash; snap_stats_b = cp->stats;
                snap_equal = snap_hash_a == snap_hash_b && !memcmp(&snap_stats_a, &snap_stats_b, sizeof snap_stats_a);
                memcpy(&st, cp, sizeof st);
                free(cp);
                fpcm = keep_pcm; frec = keep_rec; fwide = keep_w; ftrace = keep_t; memcpy(n_status, ks, sizeof ks); pairs = kp; frames_out = kfo;
                pcm_hash = keep_hash ^ keep_a;                                 /* not the whole-stream hash (two segments): only snap_equal is meaningful */
                break;
            }
            one(&st, d + fr[k].off, fr[k].len, fl, k, 1);
        }
        free(fr); free(d);
        if (fi_ == 0 && !second) break;
    }
    if (fpcm) fclose(fpcm);
    if (frec) fclose(frec);
    if (fwide) fclose(fwide);
    if (ftrace) fclose(ftrace);
    if (fcalls) fclose(fcalls);
    printf("{\"frames_found\": %ld, \"frames_out\": %ld, \"ok\": %ld, \"warmup\": %ld, \"concealed\": %ld, \"dropped\": %ld, \"neg\": %ld, \"pairs\": %ld, "
           "\"canary_bad\": %ld, \"consumed_bad\": %ld, \"resync_bytes\": %ld, \"pcm_hash\": %u, \"push_checksum\": %u, \"gos\": %ld, \"protocol\": %ld, \"clears\": %ld, "
           "\"push_after_init\": %u, \"selftest_ok\": %ld, \"snap_equal\": %ld, \"state_bytes\": %u, \"badarg_ok\": %d, ",
           nframes_total, frames_out, n_status[4], n_status[5], n_status[6], n_status[7], n_status[0] + n_status[1] + n_status[2] + n_status[3], pairs,
           canary_bad, consumed_bad, resync_bytes, pcm_hash, u_pushsum, u_gos, u_ign_push + u_ign_go + u_read_busy, u_clears, push_after_init, selftest_ok, snap_equal,
           (unsigned)sizeof(mp3v2_state_t), badarg ? badarg_checks() : -1);
    print_stats("stats", &st.stats);
    printf("}\n");
    return 0;
}
