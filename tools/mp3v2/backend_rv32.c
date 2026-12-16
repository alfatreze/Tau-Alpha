// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-17 rv32 harness (own code, Tau Alpha): the back end per granule on the project's RV32IM simulator (tools/mp3_v2_measure/rvprof.c; input by its DMA
 * registers): mp3v2_imdct_channel for each channel (WP-16), then mp3v2_unit_granule (WP-17: 18 slots of DCT32 per channel, the pushes, the reads, through the
 * real fw2/decode/poly_hw.c with the unit stubbed, tools/mp3v2/backend_rv32_regs.h). Prints the instructions retired (rdinstret) per granule:
 * "I=" the IMDCT stage (all channels), "G=" DCT32 + glue, "N=" channels; then "D0=" one DCT32 call on a quiet slot and "D1=" on a loud slot (the scaled path).
 * Input: the granule records of tools/mp3v2/backend_unit_harness.c. Built by tools/mp3v2/backend_check.py with the firmware's flags (-march=rv32im -O2). */
#include <stdint.h>
#include "imdct.h"
#include "dct32.h"
#include "unit_glue.h"
#include "fw2/decode/mp3_poly_hw.h"

#define IO(a) (*(volatile uint32_t *)(a))
#define FILEBUF ((unsigned char *)0x00400000)
static void pr(const char *s) { while (*s) IO(0xF0000000) = (uint8_t)*s++; }
static void pn(uint32_t v) { char b[12]; int i = 11; b[i] = 0; if (!v) b[--i] = '0'; while (v) { b[--i] = (char)('0' + v % 10); v /= 10; } pr(b + i); }
static inline uint32_t instret(void) { uint32_t v; __asm__ volatile ("rdinstret %0" : "=r"(v)); return v; }

static mp3v2_imdct_state_t st[2];
static int32_t sub[2][18][32], work[64], xr[2][576];
static int16_t pcm[1152];
static uint32_t ci[4096], cg[4096], cn[4096];
uint32_t mera_rv32_pushsum;

static void list(const char *name, const uint32_t *v, unsigned n) { pr(name); for (unsigned i = 0; i < n; i++) { pn(v[i]); pr(","); } pr(" "); }

int main(void)
{
    unsigned size = IO(0xF000001C), done = 0;
    while (done < size) {
        IO(0xF0000010) = (uint32_t)(FILEBUF + done); IO(0xF0000014) = done;
        IO(0xF0000018) = size - done > 65536 ? 65536 : size - done;
        unsigned k = IO(0xF0000018); if (!k) break; done += k;
    }
    tau_poly_hw_enable = 1;
    mp3v2_imdct_reset(&st[0]); mp3v2_imdct_reset(&st[1]);
    mp3v2_unit_cnt_t cnt = { 0, 0 };
    unsigned off = 0, ng = 0;
    while (off + 16 <= size && ng < 4096) {
        const int32_t *gh = (const int32_t *)(FILEBUF + off); off += 16;
        int nch = gh[0];
        mp3v2_gr_meta_t m[2];
        for (int c = 0; c < nch; c++) {                       /* the input copy is outside the counted region (the front end writes xr in place) */
            const int32_t *h = (const int32_t *)(FILEBUF + off); off += 32 + 2304;
            for (int i = 0; i < 576; i++) xr[c][i] = h[8 + i];
            m[c] = (mp3v2_gr_meta_t){ (uint8_t)h[1], (uint8_t)h[2], (uint8_t)h[3], 0, (uint16_t)h[4], 0 };
        }
        uint32_t t0 = instret();
        for (int c = 0; c < nch; c++) mp3v2_imdct_channel(&st[c], xr[c], &m[c], sub[c]);
        uint32_t t1 = instret();
        mp3v2_unit_granule(&sub[0][0][0], &sub[1][0][0], nch, work, pcm, &cnt);
        uint32_t t2 = instret();
        ci[ng] = t1 - t0; cg[ng] = t2 - t1; cn[ng] = (uint32_t)nch; ng++;
    }
    list("I=", ci, ng); list("G=", cg, ng); list("N=", cn, ng);
    static int32_t s[32], w[32];
    for (int i = 0; i < 32; i++) s[i] = (int32_t)((i * 2654435761u) >> 8) - (1 << 23);       /* |s| < 2^24: the hot path */
    uint32_t a = instret(); mp3v2_dct32(s, w); uint32_t b = instret();
    pr("D0="); pn(b - a - 1); pr(" ");
    s[3] = 3 << 26;                                                                         /* 1.5 full scale: the scaled path */
    a = instret(); mp3v2_dct32(s, w); b = instret();
    pr("D1="); pn(b - a - 1); pr(" sat="); pn(cnt.sat_word); pr(" silent="); pn(cnt.silent_slots); pr(" S="); pn(mera_rv32_pushsum); pr("\n");
    return 0;
}
