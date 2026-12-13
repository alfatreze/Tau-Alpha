// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-16 rv32 harness (own code, Tau Alpha): runs fw2/decode/mp3v2/imdct.c on the records of tools/mp3v2/imdct_harness.c under the project's RV32IM
 * simulator (tools/mp3_v2_measure/rvprof.c; the input file arrives by its DMA registers) and prints the instructions retired by each
 * mp3v2_imdct_channel call (rdinstret before and after), "C=n1,n2,...", plus a checksum of the outputs (equal to the host build's, checked by the test).
 * Built by tools/mp3v2/imdct_check.py with -march=rv32im -mabi=ilp32 -O2. */
#include <stdint.h>
#include "imdct.c"

#define IO(a) (*(volatile uint32_t *)(a))
#define FILEBUF ((unsigned char *)0x00400000)
static void pr(const char *s) { while (*s) IO(0xF0000000) = (uint8_t)*s++; }
static void pn(uint32_t v) { char b[12]; int i = 11; b[i] = 0; if (!v) b[--i] = '0'; while (v) { b[--i] = (char)('0' + v % 10); v /= 10; } pr(b + i); }
static inline uint32_t instret(void) { uint32_t v; __asm__ volatile ("rdinstret %0" : "=r"(v)); return v; }

static mp3v2_imdct_state_t st[2];
static int32_t sub[18][32];
static int32_t xr[576];

int main(void)
{
    unsigned size = IO(0xF000001C), done = 0;
    while (done < size) {
        IO(0xF0000010) = (uint32_t)(FILEBUF + done); IO(0xF0000014) = done;
        IO(0xF0000018) = size - done > 65536 ? 65536 : size - done;
        unsigned k = IO(0xF0000018); if (!k) break; done += k;
    }
    mp3v2_imdct_reset(&st[0]); mp3v2_imdct_reset(&st[1]);
    uint32_t sum = 0, nrec = 0;
    pr("C=");
    for (unsigned off = 0; off + 2336 <= size; off += 2336, nrec++) {
        const int32_t *h = (const int32_t *)(FILEBUF + off);
        for (int i = 0; i < 576; i++) xr[i] = h[8 + i];
        mp3v2_gr_meta_t m = { (uint8_t)h[1], (uint8_t)h[2], (uint8_t)h[3], 0, (uint16_t)h[4], 0 };
        uint32_t t0 = instret();
        mp3v2_imdct_channel(&st[h[0] & 1], xr, &m, sub);
        uint32_t t1 = instret();
        pn(t1 - t0 - 1); pr(",");
        for (int t = 0; t < 18; t++) for (int s = 0; s < 32; s++) sum = sum * 31u + (uint32_t)sub[t][s];
    }
    pr(" records="); pn(nrec); pr(" checksum="); pn(sum); pr("\n");
    return 0;
}
