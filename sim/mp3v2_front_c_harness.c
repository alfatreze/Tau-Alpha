// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness for fw2/decode/mp3v2/front_c.c (WP-15), driven by sim/test_mp3v2_front_c.py. Own code (Tau Alpha, MIT).
 *   harness stream <audio.bin> <out.bin> [pregain_q15]   the future frame loop for stereo: front end A -> front end B (both channels, straight into the granule) -> front end C; one
 *                                                        fixed-size int32 record per granule (layout in the test: SREC_*)
 *   harness gr <in.bin> <out.bin>                        hand-built granules (records: GIN_*, GOUT_* in the test): the inputs of mp3v2_fc_finish are given directly
 *   harness ops <in.bin> <out.bin>                       records (a, b, q, sh): the saturating butterfly and the Q30 product, one result record each
 *   harness tables                                       prints the two local tables for the test to check against the formulas (none: the test reads them from the source)
 * Input buffers are copied to a misaligned address (offset 1) so UBSan's alignment check would fire on any wide load of stream data. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "front_c.h"

static uint8_t *slurp(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb"); long sz; uint8_t *raw, *b;
    if (!f) return NULL;
    fseek(f, 0, SEEK_END); sz = ftell(f); fseek(f, 0, SEEK_SET);
    raw = malloc((size_t)sz + 16); b = raw + 1;
    if (fread(b, 1, (size_t)sz, f) != (size_t)sz) { fclose(f); return NULL; }
    fclose(f); *n = (size_t)sz; return b;
}

/* stream record: 24 header words + xr[2][576] (after stereo and reorder) + the RIGHT channel's decoded integers q (coded order) + its coded-order spectrum before stereo processing
 * (needs -DMP3V2_FB_TRACE; the test uses them to recognise a q that is nonzero while its Q4.28 value is 0: notes, limit (a)) */
#define SREC_HDR 24
#define SREC_WORDS (SREC_HDR + 1152 + 1152)

static int cmd_stream(const char *path, const char *outp, uint32_t pregain)
{
    size_t n, p = 0; uint8_t *d = slurp(path, &n); uint32_t idx = 0;
    static uint8_t main_data[MP3V2_MAIN_DATA_BYTES];
    static mp3v2_granule_t gr;
    static int32_t scratch[MP3V2_FC_SCRATCH_WORDS];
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
            for (g = 0; g < ngr; g++) {
                mp3v2_fa_gr_t gp[2]; mp3v2_fa_bands_t bd[2]; mp3v2_fb_result_t fr[2]; mp3v2_fc_in_t in; int32_t rec[SREC_WORDS]; uint32_t k, bad = 0, ccode = 0; int32_t pre1[576]; int16_t q1[576];
                memset(gp, 0, sizeof gp); memset(bd, 0, sizeof bd); memset(fr, 0, sizeof fr);
                for (c = 0; c < h.ch; c++) {
                    const mp3v2_gr_info_t *q = &si.gr[g][c];
                    mp3v2_conceal_t c1 = mp3v2_fa_plan_granule(&h, q, gstart, &gp[c]), c2 = MP3V2_CONCEAL_NONE, c3 = MP3V2_CONCEAL_NONE;
                    mp3v2_bs_init(&bs, main_data, total);
                    bs.pos = gstart;
                    if (c1 == MP3V2_CONCEAL_NONE) c2 = mp3v2_fa_read_scalefactors(&bs, &h, q, (g == 1 && h.version == 0) ? si.scfsi[c] : NULL, c, scf[c], ist[c], &gp[c]);
                    mp3v2_fa_bands(q, &gp[c], scf[c], &bd[c]);
                    memset(gr.xr[c], 0, sizeof gr.xr[c]);
                    if (c1 == MP3V2_CONCEAL_NONE && c2 == MP3V2_CONCEAL_NONE)
                        c3 = mp3v2_fb_decode(main_data, total, &gp[c], &bd[c], MP3V2_FA_MS(&h) ? 1u : 0u, pregain, gr.xr[c], &fr[c]);
                    if (c1 || c2 || c3) bad = 1;
#ifdef MP3V2_FB_TRACE
                    if (c == 1) { memcpy(q1, mp3v2_fb_trace_q, sizeof q1); memcpy(pre1, gr.xr[1], sizeof pre1); }
#else
                    if (c == 1) { memset(q1, 0, sizeof q1); memcpy(pre1, gr.xr[1], sizeof pre1); }
#endif
                    ccode |= ((uint32_t)c1 | ((uint32_t)c2 << 4) | ((uint32_t)c3 << 8)) << (12 * c);
                    gstart += q->part2_3_length;
                }
                memset(&in, 0, sizeof in);
                in.hdr = &h; in.gp[0] = &gp[0]; in.gp[1] = &gp[1]; in.bd[0] = &bd[0]; in.bd[1] = &bd[1]; in.fr[0] = &fr[0]; in.fr[1] = &fr[1];
                in.ist = ist[1]; in.is_scale = si.gr[0][1].scalefac_compress & 1u;
                if (bad) continue;
                memset(rec, 0, sizeof rec);
                { mp3v2_conceal_t cf = mp3v2_fc_finish(&gr, &in, scratch);
                  rec[0] = (int32_t)idx; rec[1] = (int32_t)g; rec[2] = (int32_t)h.ch; rec[3] = (int32_t)cf;
                  rec[4] = MP3V2_FA_MS(&h) ? 1 : 0; rec[5] = MP3V2_FA_IS(&h) ? 1 : 0; rec[6] = (int32_t)ccode; }
                for (c = 0; c < 2; c++) {
                    rec[8 + 5 * c] = gr.meta[c].block_type; rec[9 + 5 * c] = gr.meta[c].flags; rec[10 + 5 * c] = gr.meta[c].n_long_sb; rec[11 + 5 * c] = gr.meta[c].nz_lines; rec[12 + 5 * c] = gr.meta[c].sat;
                }
                rec[18] = gr.nch; rec[19] = fr[0].nz_coded; rec[20] = fr[1].nz_coded; rec[21] = (int32_t)fr[0].sat; rec[22] = (int32_t)fr[1].sat;
                for (k = 0; k < 1152; k++) rec[SREC_HDR + k] = gr.xr[k / 576][k % 576];
                for (k = 0; k < 576; k++) { rec[SREC_HDR + 1152 + k] = q1[k]; rec[SREC_HDR + 1728 + k] = pre1[k]; }
                fwrite(rec, 4, SREC_WORDS, out);
            }
        }
        if (rc >= 0) mp3v2_fa_reservoir_commit(main_data, &res, &since, total, plen, &h);
        p += h.frame_bytes; idx++;
    }
    fclose(out);
    return 0;
}

/* gr input record (int32 words): [0] version (0 MPEG-1, 1 MPEG-2, 2 MPEG-2.5) [1] mode [2] mode_ext [3] nch [4] is_scale [5] rate_idx [6] stereo_only (1: block types are presented as normal, so no reorder)
 * [8 + 48 c ..] per channel: bt mixed n_long n_short n nz_coded sat_in unused, widths[39] (at +8);  [104 ..] xr[2][576];  [1256 ..] ist[40] (right channel)
 * gr output record: [0] conceal [1 + 5 c ..] meta (bt, flags, n_long_sb, nz_lines, sat) [11] nch [16 ..] xr[2][576] */
#define GIN_WORDS 1296
#define GOUT_WORDS (16 + 1152)

static int cmd_gr(const char *inp, const char *outp)
{
    size_t n; uint8_t *raw = slurp(inp, &n); FILE *out = fopen(outp, "wb");
    size_t nrec, r;
    if (!raw || !out || n % (4 * GIN_WORDS)) return 2;
    nrec = n / (4 * GIN_WORDS);
    for (r = 0; r < nrec; r++) {
        int32_t in32[GIN_WORDS], o[GOUT_WORDS]; mp3v2_hdr_t h; mp3v2_fa_gr_t gp[2]; mp3v2_fa_bands_t bd[2]; mp3v2_fb_result_t fr[2]; mp3v2_fc_in_t in;
        static mp3v2_granule_t g; static int32_t scratch[MP3V2_FC_SCRATCH_WORDS]; uint8_t ist[40]; uint32_t c, k;
        memcpy(in32, raw + 4 * GIN_WORDS * r, 4 * GIN_WORDS);   /* the record sits at an odd address: copy, never cast */
        memset(&h, 0, sizeof h); memset(gp, 0, sizeof gp); memset(bd, 0, sizeof bd); memset(fr, 0, sizeof fr); memset(&g, 0x5A, sizeof g);
        h.version = (uint8_t)in32[0]; h.mode = (uint8_t)in32[1]; h.mode_ext = (uint8_t)in32[2]; h.ch = (uint8_t)in32[3];
        for (c = 0; c < 2; c++) {
            const int32_t *w = in32 + 8 + 48 * c;
            gp[c].block_type = (uint8_t)w[0]; gp[c].mixed = (uint8_t)w[1]; gp[c].n_long = (uint8_t)w[2]; gp[c].n_short = (uint8_t)w[3]; gp[c].rate_idx = (uint8_t)in32[5];
            bd[c].n = (uint8_t)w[4]; fr[c].nz_coded = (uint16_t)w[5]; fr[c].sat = (uint16_t)w[6];
            for (k = 0; k < 39; k++) bd[c].width[k] = (uint8_t)w[8 + k];
            if (in32[6]) gp[c].block_type = 0;
            for (k = 0; k < 576; k++) g.xr[c][k] = in32[104 + 576 * c + k];
        }
        for (k = 0; k < 40; k++) ist[k] = (uint8_t)in32[1256 + k];
        memset(&in, 0, sizeof in);
        in.hdr = &h; in.gp[0] = &gp[0]; in.gp[1] = &gp[1]; in.bd[0] = &bd[0]; in.bd[1] = &bd[1]; in.fr[0] = &fr[0]; in.fr[1] = &fr[1]; in.ist = ist; in.is_scale = (uint32_t)in32[4];
        memset(o, 0, sizeof o);
        o[0] = (int32_t)mp3v2_fc_finish(&g, &in, scratch);
        for (c = 0; c < 2; c++) { o[1 + 5 * c] = g.meta[c].block_type; o[2 + 5 * c] = g.meta[c].flags; o[3 + 5 * c] = g.meta[c].n_long_sb; o[4 + 5 * c] = g.meta[c].nz_lines; o[5 + 5 * c] = g.meta[c].sat; }
        o[11] = g.nch;
        for (k = 0; k < 1152; k++) o[16 + k] = g.xr[k / 576][k % 576];
        fwrite(o, 4, GOUT_WORDS, out);
    }
    fclose(out);
    return 0;
}

/* ops record: (a, b, q, sh) in; out: (mulq result, mulq sat, sum, difference, sat_l, sat_r) */
static int cmd_ops(const char *inp, const char *outp)
{
    size_t n; uint8_t *raw = slurp(inp, &n); FILE *out = fopen(outp, "wb"); size_t nrec, r;
    if (!raw || !out || n % 16) return 2;
    nrec = n / 16;
    for (r = 0; r < nrec; r++) {
        int32_t v[4], o[6], l, rr; uint32_t s1 = 0, sl = 0, sr = 0;
        memcpy(v, raw + 16 * r, 16);
        o[0] = mp3v2_fc_mulq(v[0], (uint32_t)v[2], (uint32_t)v[3], &s1); o[1] = (int32_t)s1;
        l = v[0]; rr = v[1]; mp3v2_fc_butterfly(&l, &rr, 1, &sl, &sr);
        o[2] = l; o[3] = rr; o[4] = (int32_t)sl; o[5] = (int32_t)sr;
        fwrite(o, 4, 6, out);
    }
    fclose(out);
    return 0;
}

int main(int argc, char **argv)
{
    if (argc >= 4 && !strcmp(argv[1], "stream")) return cmd_stream(argv[2], argv[3], argc >= 5 ? (uint32_t)strtoul(argv[4], NULL, 10) : 32768u);
    if (argc >= 4 && !strcmp(argv[1], "gr")) return cmd_gr(argv[2], argv[3]);
    if (argc >= 4 && !strcmp(argv[1], "ops")) return cmd_ops(argv[2], argv[3]);
    return 2;
}
