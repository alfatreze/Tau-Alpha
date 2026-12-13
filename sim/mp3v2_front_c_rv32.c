// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* WP-15 instruction-count harness for rv32im under tools/mp3_v2_measure/rvprof.c (read-only use). Own code; contains no decoder of its own: it walks the frames of a
 * file (front end A), decodes both channels of every granule with front end B straight into the granule, and then calls mp3v2_fc_finish (unless built with -DNO_C, the control run).
 * The instructions of front end C are the difference of the two runs. Prints: gc=<granules> xs=<checksum of the final spectra> (the checksum loop is built only with -DSUM and is not
 * counted in C: build the control with -DSUM too). Build: see docs/features/MP3_V2_FRONT_C_NOTES.md (riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -O2 [-DNO_C] -ffreestanding -nostdlib ...). */
#include <stdint.h>
#include <stddef.h>
#include "front_c.h"
#define IO(a) (*(volatile uint32_t *)(a))
#define FILEBUF ((unsigned char *)0x00400000)
static void pr(const char *s) { while (*s) IO(0xF0000000) = (uint8_t)*s++; }
static void pn(unsigned v) { char b[12]; int i = 11; b[i] = 0; if (!v) b[--i] = '0'; while (v) { b[--i] = (char)('0' + v % 10); v /= 10; } pr(b + i); }
static uint8_t main_data[MP3V2_MAIN_DATA_BYTES];
static mp3v2_granule_t gr;
static int32_t scratch[MP3V2_FC_SCRATCH_WORDS];
int main(void)
{
    unsigned size = IO(0xF000001C), done = 0, gcs = 0, xs = 0, off, plen, g, c, ngr;
    uint16_t res = 0, since = 0; uint8_t scf[2][MP3V2_SCF_BYTES], ist[2][40]; const uint8_t *d = FILEBUF; unsigned p = 0;
    for (c = 0; c < sizeof scf; c++) ((uint8_t *)scf)[c] = 0;
    while (done < size) {
        IO(0xF0000010) = (uint32_t)(FILEBUF + done); IO(0xF0000014) = done;
        IO(0xF0000018) = size - done > 65536 ? 65536 : size - done;
        unsigned k = IO(0xF0000018); if (!k) break; done += k;
    }
    while (p + 4 <= size) {
        mp3v2_hdr_t h; mp3v2_side_info_t si; uint32_t start = 0, total; int32_t rc;
        if (mp3v2_hdr_parse(d + p, &h) != MP3V2_ST_OK || p + h.frame_bytes > size) break;
        off = 4u + (h.crc ? 2u : 0u);
        { unsigned bo = off + h.side_bytes; const uint8_t *t = d + p + bo;
          if ((t[0] == 'X' && t[1] == 'i') || (t[0] == 'I' && t[1] == 'n') || (d[p + 36] == 'V' && d[p + 37] == 'B')) { mp3v2_fa_reservoir_restart(&res, &since); p += h.frame_bytes; continue; } }
        if (mp3v2_fa_read_side_info(d + p + off, &h, &si) != MP3V2_CONCEAL_NONE) { mp3v2_fa_reservoir_restart(&res, &since); p += h.frame_bytes; continue; }
        plen = h.frame_bytes - off - h.side_bytes; ngr = h.version == 0 ? 2u : 1u;
        rc = mp3v2_fa_main_data_assemble(main_data, res, since, d + p + off + h.side_bytes, plen, si.main_data_begin, &start, &total);
        if (rc == 0 && mp3v2_fa_main_data_check(&si, &h, start, total) == MP3V2_CONCEAL_NONE) {
            mp3v2_bs_t bs; unsigned gstart = start;
            for (g = 0; g < ngr; g++) {
                mp3v2_fa_gr_t gp[2]; mp3v2_fa_bands_t bd[2]; mp3v2_fb_result_t fr[2]; mp3v2_fc_in_t in; unsigned ok = 1;
                for (c = 0; c < 2; c++) { gp[c].block_type = 0; bd[c].n = 0; fr[c].nz_coded = 0; fr[c].sat = 0; }
                for (c = 0; c < h.ch; c++) {
                    const mp3v2_gr_info_t *q = &si.gr[g][c];
                    if (mp3v2_fa_plan_granule(&h, q, gstart, &gp[c]) != MP3V2_CONCEAL_NONE) { ok = 0; }
                    else {
                        mp3v2_bs_init(&bs, main_data, total); bs.pos = gstart;
                        if (mp3v2_fa_read_scalefactors(&bs, &h, q, (g == 1 && h.version == 0) ? si.scfsi[c] : NULL, c, scf[c], ist[c], &gp[c]) != MP3V2_CONCEAL_NONE) ok = 0;
                        else {
                            mp3v2_fa_bands(q, &gp[c], scf[c], &bd[c]);
                            mp3v2_fb_decode(main_data, total, &gp[c], &bd[c], MP3V2_FA_MS(&h) ? 1u : 0u, 32768u, gr.xr[c], &fr[c]);
                        }
                    }
                    gstart += q->part2_3_length;
                }
                if (ok) {
                    gcs++;
#ifndef NO_C
                    in.hdr = &h; in.gp[0] = &gp[0]; in.gp[1] = &gp[1]; in.bd[0] = &bd[0]; in.bd[1] = &bd[1]; in.fr[0] = &fr[0]; in.fr[1] = &fr[1]; in.ist = ist[1];
                    in.is_scale = si.gr[0][1].scalefac_compress & 1u;
                    mp3v2_fc_finish(&gr, &in, scratch);
#else
                    (void)in;
#endif
#ifdef SUM
                    { unsigned i; for (i = 0; i < 1152; i++) xs = xs * 31u + (uint32_t)gr.xr[i / 576][i % 576]; }
#endif
                }
            }
        }
        if (rc >= 0) mp3v2_fa_reservoir_commit(main_data, &res, &since, total, plen, &h);
        p += h.frame_bytes;
    }
    pr("gc="); pn(gcs); pr(" xs="); pn(xs); pr("\n");
    return 0;
}
