// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness for the MP3 seek plan: the REAL driver (fw2/cores/mp3_frames_core.h over the Mera decoder and the real stream reader) opens a file and decodes up to its first block, so the
 * mp3d_t holds exactly what the firmware knows (Xing/Info fields, TOC, first frame's bitrate, pre-roll, trim). Then, for every target pair read from stdin, the REAL mp3d_plan_seek runs,
 * and the landing is simulated with the driver's own sync search (mp3d_find_sync + mp3d_confirm from the planned byte offset, a failed candidate skipped one byte, as mp3d_step does).
 * Usage: p2_mp3_seek_harness file [table.bin] < targets   (one decimal target per line, in the track's own pair coordinates; table.bin: the file's seek table as the index holds it, 8-byte
 * little-endian entries {byte offset, frame index}, spec section 18: the plan then uses it and the landing walks frame headers up to the plan's walk_to, as mp3d_step does)
 * Output: a header line  H key=value ...  then one line per target:  T target plan_ok byte_off frame_idx skip_before land_off   (land_off = -1: no frame found before the end of the file). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "mp3_frames_core.h"
#include "fw2/decode/mp3_poly_hw.h"
extern long mera_unit_gos, mera_unit_ign;        /* sim/mp3v2_unit_regs.c */
int main(int argc, char **argv)
{
    if (argc < 2) return 2;
    FILE *f = fopen(argv[1], "rb"); if (!f) return 2;
    fseek(f, 0, SEEK_END); uint32_t fsz = (uint32_t)ftell(f); fseek(f, 0, SEEK_SET);
    uint8_t *file = malloc(fsz + 8); if (fread(file, 1, fsz, f) != fsz) return 2; fclose(f);
    static uint8_t ring[65536]; static stream_t s; static mp3d_t d;
    const uint32_t cap = 65536;
    stream_init(&s, cap, 0x7FFFFFFFu); stream_open(&s, 0, fsz, 0);
    tau_poly_hw_enable = 1;
    if (!mp3d_open(&d, mp3d_dec_new())) return 3;
    d.file_size = fsz;
    if (argc > 2) {                                                       /* the seek table, as the library hands it to the transport (little-endian bytes in memory) */
        FILE *tf = fopen(argv[2], "rb"); if (!tf) return 2;
        fseek(tf, 0, SEEK_END); long tn = ftell(tf); fseek(tf, 0, SEEK_SET);
        uint8_t *tb = malloc((size_t)tn + 8); if (fread(tb, 1, (size_t)tn, tf) != (size_t)tn) return 2; fclose(tf);
        d.stab = tb; d.stab_n = (uint32_t)tn / 8u;
    }
    struct { int busy; io_req_t r; uint64_t done_at; } card = {0};
    uint64_t t = 0; int got = 0;
    while (t < 600000000ull && !got) {
        io_result_t res = IO_PENDING;
        if (card.busy && t >= card.done_at) {
            for (uint32_t i = 0; i < card.r.len; i++) ring[(card.r.dst + i) % cap] = file[card.r.off + i];
            res = IO_OK; card.busy = 0;
        }
        io_req_t rq;
        if (stream_pump(&s, (uint32_t)t, res, &rq)) { card.busy = 1; card.r = rq; card.done_at = t + 100; }
        pcm_blk_t b;
        mp3d_step_t st = mp3d_step(&d, &s, ring, &b);
        if (st == MS_BLOCK) got = 1; else if (st == MS_EOF || st == MS_ERROR) break;
        t += 50;
    }
    if (!got) { printf("H open_failed=1\n"); return 4; }
    printf("H first_off=%u file_size=%u tag_bytes=%u xing_frames=%u xing_bytes=%u vbr=%u has_toc=%u spf=%u ch=%u rate=%u kbps=%u warm=%u trimmed=%u trim_S=%u trim_P=%u delay=%u pad=%u\n",
           d.first_off, d.file_size, d.tag_bytes, d.xing_frames, d.xing_bytes, d.vbr, d.has_toc, d.spf, d.ch, d.rate, d.kbps, d.warm, d.trimmed, d.trimmed ? d.trim.S : 0u,
           d.trimmed ? d.trim.P : 0u, d.delay, d.pad);
    unsigned long long tg;
    while (scanf("%llu", &tg) == 1) {
        mp3_seek_t pl = {0, 0, 0, 0};
        int ok = mp3d_plan_seek(&d, (uint32_t)tg, &pl);
        long land = -1;
        if (ok) {
            uint32_t p = pl.byte_off;
            while (p + 4u <= fsz) {
                int off = mp3d_find_sync(file + p, (int)(fsz - p));
                if (off < 0) break;
                p += (uint32_t)off;
                int cf = mp3d_confirm(&d, file + p, fsz - p, 1);        /* at_end: the file is all there is */
                if (cf > 0) { land = (long)p; break; }
                p++;
            }
            for (uint32_t idx = pl.frame_idx; land >= 0 && pl.walk_to && idx < pl.walk_to; idx++) {      /* the header walk of mp3d_step: confirm, step over the frame, find the next */
                mp3v2_hdr_t hw;
                if (mp3v2_hdr_parse(file + land, &hw) != MP3V2_ST_OK) { land = -1; break; }
                uint32_t q = (uint32_t)land + hw.frame_bytes; long nl = -1;
                while (q + 4u <= fsz) {
                    int off = mp3d_find_sync(file + q, (int)(fsz - q));
                    if (off < 0) break;
                    q += (uint32_t)off;
                    if (mp3d_confirm(&d, file + q, fsz - q, 1) > 0) { nl = (long)q; break; }
                    q++;
                }
                land = nl; pl.frame_idx = idx + 1u;
            }
        }
        printf("T %llu %d %u %u %u %ld\n", tg, ok, pl.byte_off, pl.frame_idx, pl.skip_before, land);
    }
    return 0;
}
