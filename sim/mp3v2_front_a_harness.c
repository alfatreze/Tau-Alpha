// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness for fw2/decode/mp3v2/front_a.c (WP-13), driven by sim/test_mp3v2_front_a.py. Own code (Tau Alpha, MIT).
 *   harness stream <audio.bin>          walk the frames like the future frame loop and print one text line per item (format in the test)
 *   harness hdrscan <out.bin>           parse every header 0xFF b1 b2 b3 (2^21 values: b1 = 0xE0 | 5 bits): 20-byte records
 *   harness same <pairs.bin> <out.bin>  mp3v2_hdr_same_stream over 8-byte records (a[4] b[4]): one byte each
 *   harness si                          stdin lines "<4 hex bytes header> <side info hex>": prints the conceal code and fields
 *   harness res                         stdin script for the reservoir functions
 * The input buffers are copied to a deliberately misaligned address (offset 1) so UBSan's alignment check would fire on any wide load. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "front_a.h"

static uint8_t *slurp(const char *path, size_t *n)
{
    FILE *f = fopen(path, "rb"); long sz; uint8_t *raw, *b;
    if (!f) return NULL;
    fseek(f, 0, SEEK_END); sz = ftell(f); fseek(f, 0, SEEK_SET);
    raw = malloc((size_t)sz + 16); b = raw + 1;                   /* misaligned on purpose */
    if (fread(b, 1, (size_t)sz, f) != (size_t)sz) { fclose(f); return NULL; }
    fclose(f); *n = (size_t)sz; return b;
}

static int cmd_stream(const char *path)
{
    size_t n, p = 0; uint8_t *d = slurp(path, &n); uint32_t idx = 0;
    static uint8_t main_data[MP3V2_MAIN_DATA_BYTES];
    uint16_t res = 0, since = 0; uint8_t scf[2][MP3V2_SCF_BYTES], ist[2][40];
    memset(scf, 0, sizeof scf);
    if (!d) return 2;
    while (p + 4 <= n) {
        mp3v2_hdr_t h; mp3v2_side_info_t si; mp3v2_status_t st = mp3v2_hdr_parse(d + p, &h);
        uint32_t off, plen, start = 0, total, g, c, ngr, gstart, k; int32_t rc; mp3v2_conceal_t cr;
        if (st != MP3V2_ST_OK) { printf("X %u %zu %d\n", idx, p, (int)st); break; }
        if (p + h.frame_bytes > n) { printf("X %u %zu trunc\n", idx, p); break; }
        printf("F %u %zu %u %u %u %u %u %u %u %u %u %u %u\n", idx, p, h.version, mp3v2_fa_rate_idx(&h), h.rate_hz, h.kbps, h.frame_bytes, h.spf, h.mode, h.mode_ext, h.crc, h.padding, h.emphasis);
        off = 4u + (h.crc ? 2u : 0u);
        if (off + h.side_bytes > h.frame_bytes) { printf("X %u %zu short\n", idx, p); break; }
        { const uint8_t *b = d + p + off + (h.version == 0 ? 0 : 0); int tag = 0; uint32_t bo = off + h.side_bytes;
          if (!memcmp(d + p + bo, "Xing", 4) || !memcmp(d + p + bo, "Info", 4) || (p + 40 <= n && !memcmp(d + p + 36, "VBRI", 4))) tag = 1;
          (void)b;
          if (tag) { printf("T %u\n", idx); mp3v2_fa_reservoir_restart(&res, &since); memset(scf, 0, sizeof scf); p += h.frame_bytes; idx++; continue; } }
        cr = mp3v2_fa_read_side_info(d + p + off, &h, &si);
        plen = h.frame_bytes - off - h.side_bytes;
        if (cr != MP3V2_CONCEAL_NONE) {
            printf("E %u %d\n", idx, (int)cr);
            mp3v2_fa_reservoir_restart(&res, &since);
            rc = mp3v2_fa_main_data_assemble(main_data, res, since, d + p + off + h.side_bytes, plen, 0, &start, &total);
            if (rc >= 0) mp3v2_fa_reservoir_commit(main_data, &res, &since, total, plen, &h);
            p += h.frame_bytes; idx++; continue;
        }
        printf("S %u %u %u %u %u %u %u\n", idx, si.main_data_begin, si.private_bits,
               (unsigned)(si.scfsi[0][0] << 3 | si.scfsi[0][1] << 2 | si.scfsi[0][2] << 1 | si.scfsi[0][3]),
               (unsigned)(si.scfsi[1][0] << 3 | si.scfsi[1][1] << 2 | si.scfsi[1][2] << 1 | si.scfsi[1][3]), h.ch, 0u);
        ngr = h.version == 0 ? 2u : 1u;
        for (g = 0; g < ngr; g++) for (c = 0; c < h.ch; c++) {
            const mp3v2_gr_info_t *q = &si.gr[g][c];
            printf("I %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u\n", idx, g, c, q->part2_3_length, q->big_values, q->global_gain, q->scalefac_compress, q->window_switching,
                   q->block_type, q->mixed_block, q->preflag, q->scalefac_scale, q->count1table_select, q->table_select[0], q->table_select[1], q->table_select[2],
                   q->subblock_gain[0], q->subblock_gain[1], q->subblock_gain[2], q->region0_count, q->region1_count, 0u);
        }
        rc = mp3v2_fa_main_data_assemble(main_data, res, since, d + p + off + h.side_bytes, plen, si.main_data_begin, &start, &total);
        printf("R %u %d %u %u\n", idx, (int)rc, start, total);
        if (rc == 0 && mp3v2_fa_main_data_check(&si, &h, start, total) != MP3V2_CONCEAL_NONE) { printf("M %u\n", idx); rc = 2; }
        if (rc == 0) {
            mp3v2_bs_t bs; gstart = start;
            for (g = 0; g < ngr; g++) for (c = 0; c < h.ch; c++) {
                mp3v2_fa_gr_t gp; mp3v2_fa_bands_t bd; const mp3v2_gr_info_t *q = &si.gr[g][c];
                mp3v2_conceal_t c1 = mp3v2_fa_plan_granule(&h, q, gstart, &gp), c2 = MP3V2_CONCEAL_NONE;
                mp3v2_bs_init(&bs, main_data, total);
                bs.pos = gstart;
                if (c1 == MP3V2_CONCEAL_NONE) c2 = mp3v2_fa_read_scalefactors(&bs, &h, q, (g == 1 && h.version == 0) ? si.scfsi[c] : NULL, c, scf[c], ist[c], &gp);
                mp3v2_fa_bands(q, &gp, scf[c], &bd);
                printf("G %u %u %u %d %d %u %u %u %u %u %u %u %u %u %u %u %u %u %u", idx, g, c, (int)c1, (int)c2, gp.n_long, gp.n_short, gp.big_end, gp.region1, gp.region2, gp.start_bit, gp.huff_bit,
                       gp.end_bit, gp.flags, gp.block_type, gp.mixed, gp.rate_idx, gp.table_select[0], gp.count1_table);
                printf(" |");
                for (k = 0; k < (uint32_t)gp.n_long + gp.n_short + 3u; k++) printf(" %u", scf[c][k]);
                printf(" |");
                for (k = 0; k < 40u; k++) printf(" %u", ist[c][k]);
                printf(" |");
                for (k = 0; k < bd.n; k++) printf(" %d", bd.e4[k]);
                printf(" |");
                for (k = 0; k < bd.n; k++) printf(" %u", bd.width[k]);
                printf("\n");
                gstart += q->part2_3_length;
            }
        }
        if (rc >= 0) mp3v2_fa_reservoir_commit(main_data, &res, &since, total, plen, &h);
        p += h.frame_bytes; idx++;
    }
    return 0;
}

static int cmd_hdrscan(const char *out)
{
    FILE *f = fopen(out, "wb"); uint32_t v;
    if (!f) return 2;
    for (v = 0; v < (1u << 21); v++) {
        uint8_t b[4] = { 0xFF, (uint8_t)(0xE0u | (v >> 16)), (uint8_t)(v >> 8), (uint8_t)v }, r[20]; mp3v2_hdr_t h; mp3v2_status_t st;
        memset(&h, 0, sizeof h);
        st = mp3v2_hdr_parse(b, &h);
        memset(r, 0, sizeof r);
        r[0] = (uint8_t)(int8_t)st;
        if (st == MP3V2_ST_OK) {
            r[1] = h.version; r[2] = h.ch; r[3] = h.mode; r[4] = h.mode_ext; r[5] = h.crc; r[6] = h.padding; r[7] = h.emphasis;
            r[8] = (uint8_t)h.kbps; r[9] = (uint8_t)(h.kbps >> 8); r[10] = (uint8_t)h.spf; r[11] = (uint8_t)(h.spf >> 8);
            r[12] = (uint8_t)h.frame_bytes; r[13] = (uint8_t)(h.frame_bytes >> 8); r[14] = (uint8_t)h.side_bytes; r[15] = (uint8_t)(h.side_bytes >> 8);
            r[16] = (uint8_t)h.rate_hz; r[17] = (uint8_t)(h.rate_hz >> 8); r[18] = (uint8_t)(h.rate_hz >> 16); r[19] = h.layer;
        }
        fwrite(r, 1, 20, f);
    }
    fclose(f); return 0;
}

static int cmd_same(const char *in, const char *out)
{
    size_t n, i; uint8_t *d = slurp(in, &n); FILE *f = fopen(out, "wb");
    if (!d || !f) return 2;
    for (i = 0; i + 8 <= n; i += 8) fputc(mp3v2_hdr_same_stream(d + i, d + i + 4) ? 1 : 0, f);
    fclose(f); return 0;
}

static int hexv(int c) { return c >= '0' && c <= '9' ? c - '0' : (c | 32) - 'a' + 10; }

static int cmd_si(void)
{
    char line[256];
    while (fgets(line, sizeof line, stdin)) {
        uint8_t hb[4], sb[40], *buf; mp3v2_hdr_t h; mp3v2_side_info_t si; char *s = line; int i, nb = 0;
        for (i = 0; i < 4; i++) { hb[i] = (uint8_t)(hexv(s[2 * i]) * 16 + hexv(s[2 * i + 1])); }
        s += 9;
        while (s[0] && s[1] && s[0] != '\n') { sb[nb++] = (uint8_t)(hexv(s[0]) * 16 + hexv(s[1])); s += 2; }
        if (mp3v2_hdr_parse(hb, &h) != MP3V2_ST_OK) { printf("hdr\n"); continue; }
        buf = malloc(64); memcpy(buf + 1, sb, (size_t)nb);
        i = (int)mp3v2_fa_read_side_info(buf + 1, &h, &si);
        printf("%d %u %u\n", i, si.main_data_begin, si.gr[0][0].big_values);
        free(buf);
    }
    return 0;
}

static int cmd_res(void)
{
    static uint8_t md[MP3V2_MAIN_DATA_BYTES]; uint8_t pay[1500]; char cmd[8];
    uint16_t res = 0, since = 0; mp3v2_hdr_t h;
    memset(&h, 0, sizeof h);
    while (scanf("%7s", cmd) == 1) {
        if (!strcmp(cmd, "ver")) { unsigned v; scanf("%u", &v); h.version = (uint8_t)v; }
        else if (!strcmp(cmd, "frame")) {   /* frame <mdb> <plen> <seed> [conceal]: assemble then commit */
            unsigned mdb, plen, seed, conc, i; uint32_t start, total; int32_t rc; unsigned long sum = 0;
            scanf("%u %u %u %u", &mdb, &plen, &seed, &conc);
            for (i = 0; i < plen; i++) pay[i] = (uint8_t)(seed + i * 7u);
            if (conc) mp3v2_fa_reservoir_restart(&res, &since);
            rc = mp3v2_fa_main_data_assemble(md, res, since, pay, plen, mdb, &start, &total);
            if (rc >= 0) mp3v2_fa_reservoir_commit(md, &res, &since, total, plen, &h);
            for (i = 0; i < res; i++) sum = sum * 31u + md[i];
            printf("%d %u %u %u %u %lu\n", (int)rc, start, total, (unsigned)res, (unsigned)since, sum);
        }
    }
    return 0;
}

int main(int argc, char **argv)
{
    if (argc >= 3 && !strcmp(argv[1], "stream")) return cmd_stream(argv[2]);
    if (argc >= 3 && !strcmp(argv[1], "hdrscan")) return cmd_hdrscan(argv[2]);
    if (argc >= 4 && !strcmp(argv[1], "same")) return cmd_same(argv[2], argv[3]);
    if (argc >= 2 && !strcmp(argv[1], "si")) return cmd_si();
    if (argc >= 2 && !strcmp(argv[1], "res")) return cmd_res();
    return 2;
}
