// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness for fw2/decode/mp3v2/front_b.c (WP-14), driven by sim/test_mp3v2_front_b.py. Own code (Tau Alpha, MIT). Built with -DMP3V2_FB_TRACE (the decoded integers q).
 *   harness stream <audio.bin> <out.bin> [pregain_q15]   walk the frames like the future frame loop (front end A -> front end B) and write one fixed-size binary record per
 *                                                        granule-channel (layout in the test: REC_*): see the struct below
 *   harness gr                                           stdin lines: one hand-built granule-channel (see cmd_gr) -> one text result line
 *   harness requant                                      exhaustive requantiser comparison against tools/mp3v2/fixed_model.c (WP-12): every E4 in [-404, 45] x |q| 0..8206 x 8 pre-gains
 *   harness bscale                                       the band scale: general at unity == the multiply-free unity form, every E4 -404..45; and the model's band_scale
 * The input buffers are copied to a deliberately misaligned address (offset 1) so UBSan's alignment check would fire on any wide load. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <math.h>
#include "front_b.h"

static uint8_t *slurp(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb"); long sz; uint8_t *raw, *b;
    if (!f) return NULL;
    fseek(f, 0, SEEK_END); sz = ftell(f); fseek(f, 0, SEEK_SET);
    raw = malloc((size_t)sz + 16); b = raw + 1;                   /* misaligned on purpose */
    if (fread(b, 1, (size_t)sz, f) != (size_t)sz) { fclose(f); return NULL; }
    fclose(f); *n = (size_t)sz; return b;
}

/* one granule-channel record, all int32 little endian (native), 16 header words + q (int32 x 576) + xr (576) + e4 (39) + width (39) */
#define REC_HDR 16
#define REC_WORDS (REC_HDR + 576 + 576 + 39 + 39)

static int cmd_stream(const char *path, const char *outp, uint32_t pregain)
{
    size_t n, p = 0; uint8_t *d = slurp(path, &n); uint32_t idx = 0;
    static uint8_t main_data[MP3V2_MAIN_DATA_BYTES];
    uint16_t res = 0, since = 0; uint8_t scf[2][MP3V2_SCF_BYTES], ist[2][40];
    FILE *out = fopen(outp, "wb");
    memset(scf, 0, sizeof scf);
    if (!d || !out) return 2;
    while (p + 4 <= n) {
        mp3v2_hdr_t h; mp3v2_side_info_t si; mp3v2_status_t st = mp3v2_hdr_parse(d + p, &h);
        uint32_t off, plen, start = 0, total, g, c, ngr, gstart; int32_t rc; mp3v2_conceal_t cr;
        if (st != MP3V2_ST_OK) break;
        if (p + h.frame_bytes > n) break;
        off = 4u + (h.crc ? 2u : 0u);
        if (off + h.side_bytes > h.frame_bytes) break;
        { uint32_t bo = off + h.side_bytes; int tag = 0;
          if (!memcmp(d + p + bo, "Xing", 4) || !memcmp(d + p + bo, "Info", 4) || (p + 40 <= n && !memcmp(d + p + 36, "VBRI", 4))) tag = 1;
          if (tag) { mp3v2_fa_reservoir_restart(&res, &since); memset(scf, 0, sizeof scf); p += h.frame_bytes; idx++; continue; } }
        cr = mp3v2_fa_read_side_info(d + p + off, &h, &si);
        plen = h.frame_bytes - off - h.side_bytes;
        if (cr != MP3V2_CONCEAL_NONE) {
            mp3v2_fa_reservoir_restart(&res, &since);
            rc = mp3v2_fa_main_data_assemble(main_data, res, since, d + p + off + h.side_bytes, plen, 0, &start, &total);
            if (rc >= 0) mp3v2_fa_reservoir_commit(main_data, &res, &since, total, plen, &h);
            p += h.frame_bytes; idx++; continue;
        }
        ngr = h.version == 0 ? 2u : 1u;
        rc = mp3v2_fa_main_data_assemble(main_data, res, since, d + p + off + h.side_bytes, plen, si.main_data_begin, &start, &total);
        if (rc == 0 && mp3v2_fa_main_data_check(&si, &h, start, total) != MP3V2_CONCEAL_NONE) rc = 2;
        if (rc == 0) {
            mp3v2_bs_t bs; gstart = start;
            for (g = 0; g < ngr; g++) for (c = 0; c < h.ch; c++) {
                mp3v2_fa_gr_t gp; mp3v2_fa_bands_t bd; mp3v2_fb_result_t fr; int32_t rec[REC_WORDS]; static int32_t xr[576]; uint32_t k;
                const mp3v2_gr_info_t *q = &si.gr[g][c];
                mp3v2_conceal_t c1 = mp3v2_fa_plan_granule(&h, q, gstart, &gp), c2 = MP3V2_CONCEAL_NONE, c3 = MP3V2_CONCEAL_NONE;
                memset(&bd, 0, sizeof bd); memset(&fr, 0, sizeof fr);
                mp3v2_bs_init(&bs, main_data, total);
                bs.pos = gstart;
                if (c1 == MP3V2_CONCEAL_NONE) c2 = mp3v2_fa_read_scalefactors(&bs, &h, q, (g == 1 && h.version == 0) ? si.scfsi[c] : NULL, c, scf[c], ist[c], &gp);
                mp3v2_fa_bands(q, &gp, scf[c], &bd);
                memset(xr, 0, sizeof xr);
                if (c1 == MP3V2_CONCEAL_NONE && c2 == MP3V2_CONCEAL_NONE)
                    c3 = mp3v2_fb_decode(main_data, total, &gp, &bd, MP3V2_FA_MS(&h) ? 1u : 0u, pregain, xr, &fr);
                memset(rec, 0, sizeof rec);
                rec[0] = (int32_t)idx; rec[1] = (int32_t)g; rec[2] = (int32_t)c; rec[3] = (int32_t)c1 | ((int32_t)c2 << 8) | ((int32_t)c3 << 16);
                rec[4] = fr.flags; rec[5] = fr.nz_coded; rec[6] = fr.nz_lines; rec[7] = fr.sat; rec[8] = fr.lines_dec; rec[9] = fr.bits_left; rec[10] = (int32_t)fr.end_pos;
                rec[11] = (int32_t)gp.end_bit; rec[12] = MP3V2_FA_MS(&h) ? 1 : 0; rec[13] = bd.n; rec[14] = gp.big_end; rec[15] = gp.huff_bit;
                for (k = 0; k < 576; k++) { rec[REC_HDR + k] = mp3v2_fb_trace_q[k]; rec[REC_HDR + 576 + k] = xr[k]; }
                for (k = 0; k < 39; k++) { rec[REC_HDR + 1152 + k] = bd.e4[k]; rec[REC_HDR + 1152 + 39 + k] = bd.width[k]; }
                fwrite(rec, 4, REC_WORDS, out);
                gstart += q->part2_3_length;
            }
        }
        if (rc >= 0) mp3v2_fa_reservoir_commit(main_data, &res, &since, total, plen, &h);
        p += h.frame_bytes; idx++;
    }
    fclose(out);
    return 0;
}

static int hexv(int c) { return c >= '0' && c <= '9' ? c - '0' : (c | 32) - 'a' + 10; }

/* stdin: "<main_data hex | -> <huff_bit> <end_bit> <big_end> <region1> <region2> <t0> <t1> <t2> <count1_table> <block_type> <mixed> <n_long> <n_short> <rate_idx> <ms> <pregain>
 *         <nbands> <width x nbands> <e4 x nbands>"  ->  "R <conceal> <flags> <nz_coded> <nz_lines> <sat> <lines_dec> <bits_left> <end_pos> | q x 576 | xr x 576" */
static int cmd_gr(void)
{
    static char hex[8192];
    while (scanf("%8191s", hex) == 1) {
        unsigned hb, eb, be, r1, r2, t0, t1, t2, c1, bt, mx, nl, ns, ri, ms, pg, nb, i; uint8_t *buf; size_t nbytes = strlen(hex) / 2; mp3v2_fa_gr_t gp; mp3v2_fa_bands_t bd;
        mp3v2_fb_result_t fr; static int32_t xr[576]; mp3v2_conceal_t rc;
        if (scanf("%u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u", &hb, &eb, &be, &r1, &r2, &t0, &t1, &t2, &c1, &bt, &mx, &nl, &ns, &ri, &ms, &pg, &nb) != 17) return 2;
        buf = malloc(nbytes + 1) + 1;                         /* misaligned, and EXACTLY nbytes long: a read past the data is an ASan trap */
        for (i = 0; i < nbytes; i++) buf[i] = (uint8_t)(hexv(hex[2 * i]) * 16 + hexv(hex[2 * i + 1]));
        memset(&gp, 0, sizeof gp); memset(&bd, 0, sizeof bd);
        gp.huff_bit = (uint16_t)hb; gp.end_bit = (uint16_t)eb; gp.big_end = (uint16_t)be; gp.region1 = (uint16_t)r1; gp.region2 = (uint16_t)r2;
        gp.table_select[0] = (uint8_t)t0; gp.table_select[1] = (uint8_t)t1; gp.table_select[2] = (uint8_t)t2; gp.count1_table = (uint8_t)c1; gp.block_type = (uint8_t)bt;
        gp.mixed = (uint8_t)mx; gp.n_long = (uint8_t)nl; gp.n_short = (uint8_t)ns; gp.rate_idx = (uint8_t)ri;
        bd.n = (uint8_t)nb;
        for (i = 0; i < nb; i++) { unsigned w; if (scanf("%u", &w) != 1) return 2; bd.width[i] = (uint8_t)w; }
        for (i = 0; i < nb; i++) { int e; if (scanf("%d", &e) != 1) return 2; bd.e4[i] = (int16_t)e; }
        /* the caller claims more bytes than exist whenever end_bit lies inside the data: the decoder must still read only below ceil(end_bit / 8) */
        rc = mp3v2_fb_decode(buf, (uint32_t)nbytes + (eb <= nbytes * 8u ? 64u : 0u), &gp, &bd, ms, pg, xr, &fr);
        printf("R %d %u %u %u %u %u %u %u |", (int)rc, fr.flags, fr.nz_coded, fr.nz_lines, fr.sat, fr.lines_dec, fr.bits_left, fr.end_pos);
        for (i = 0; i < 576; i++) printf(" %d", mp3v2_fb_trace_q[i]);
        printf(" |");
        for (i = 0; i < 576; i++) printf(" %d", xr[i]);
        printf("\n");
        free(buf - 1);
    }
    return 0;
}

/* ------------------------------------------------------------------ exhaustive comparison with the WP-12 model (its statics are used through #include) */
#define main fixed_model_main
#include "../tools/mp3v2/fixed_model.c"
#undef main

static int h_requant(void)
{
    static const uint32_t gains[8] = { 32768u, 32767u, 27554u, 23170u, 16384u, 10362u, 3277u, 1u };   /* the model's: 0, -0.0003, -1.5, -3, -6, -10, -20 dB, the minimum */
    long long n = 0, mism = 0, scm = 0, sat_model = 0, sat_ours = 0; double max_err = 0.0; int e4, gi; uint32_t q;
    init_tables();
    for (e4 = -404; e4 <= 45; e4++) {
        for (gi = 0; gi < 8; gi++) {
            mp3v2_fb_bsc_t s; bsc_t m = band_scale(e4, gains[gi]);
            mp3v2_fb_band_scale(e4, gains[gi], &s);
            if (s.m != m.m || s.e != m.e) scm++;
            for (q = 0; q <= 8206; q++) {
                uint32_t sa = 0, mag; int32_t mv = requant(q, m, NULL);
                mag = mp3v2_fb_requant(q, &s, &sa);
                if ((int32_t)mag != mv) mism++;
                if (q && mv == 0x7FFFFFFF) sat_model++;
                if (sa) sat_ours++;
                if (q && !sa) {
                    double ex = pow((double)q, 4.0 / 3.0) * exp2(e4 / 4.0) * gains[gi] / 32768.0, er = fabs(ldexp((double)mag, -28) - ex);
                    if (er > max_err) max_err = er;
                }
                n++;
            }
        }
    }
    printf("requant n %lld mismatches %lld scale_mismatches %lld sat_model %lld sat_ours %lld max_err %.6e log2 %.3f\n", n, mism, scm, sat_model, sat_ours, max_err, log2(max_err));
    return mism || scm ? 1 : 0;
}

static int h_bscale(void)
{
    int e4; long long bad = 0, bad_model = 0;
    init_tables();
    for (e4 = -404; e4 <= 45; e4++) {
        mp3v2_fb_bsc_t a, b; bsc_t m = band_scale_nogain(e4);
        mp3v2_fb_band_scale(e4, 32768u, &a); mp3v2_fb_band_scale_unity(e4, &b);
        if (a.m != b.m || a.e != b.e) bad++;
        if (m.m != b.m || m.e != b.e) bad_model++;
        { mp3v2_fb_bsc_t c, d, z, o;                       /* boosts clamp to unity; 0 reads as 1 */
          mp3v2_fb_band_scale(e4, 40000u, &c); mp3v2_fb_band_scale(e4, 0xFFFFFFFFu, &d); mp3v2_fb_band_scale(e4, 0u, &z); mp3v2_fb_band_scale(e4, 1u, &o);
          if (c.m != a.m || c.e != a.e || d.m != a.m || d.e != a.e || z.m != o.m || z.e != o.e) bad++; }
    }
    printf("bscale unity_vs_general_mismatch %lld unity_vs_model_mismatch %lld\n", bad, bad_model);
    return bad || bad_model ? 1 : 0;
}

int main(int argc, char **argv)
{
    if (argc >= 4 && !strcmp(argv[1], "stream")) return cmd_stream(argv[2], argv[3], argc >= 5 ? (uint32_t)strtoul(argv[4], NULL, 10) : 32768u);
    if (argc >= 2 && !strcmp(argv[1], "gr")) return cmd_gr();
    if (argc >= 2 && !strcmp(argv[1], "requant")) return h_requant();
    if (argc >= 2 && !strcmp(argv[1], "bscale")) return h_bscale();
    return 2;
}
