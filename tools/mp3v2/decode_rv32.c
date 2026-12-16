// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-18 rv32 harness (own code, Tau Alpha): the whole decoder per frame call on the project's RV32IM simulator (tools/mp3_v2_measure/rvprof.c; the stream by
 * its DMA registers), the window unit stubbed as in WP-17 (tools/mp3v2/backend_rv32_regs.h: registers are RAM, never busy). Frames come from frame_walk.h.
 * Prints per frame call: "T=" the instructions retired by mp3v2_decode_frame, "B=" those inside its back end (IMDCT + DCT32 + glue; MP3V2_DEC_PROFILE),
 * "S=" the status, "C=" channels, "P=" samples per channel, "K=" the model cycles of the call (rvprof's rdcycle: WP-20's cycle model); then "X=" the PUSH checksum and "H=" a hash of statuses, flags and the final stats (the M-1001 build,
 * MERA_RV32_CHECKSUM, compares both with the host harness). The self-test at init fails against the stub and disables the unit; the harness enables it again so
 * every slot is pushed (the counting build measures the decoder with a working unit). */
#include <stdint.h>
#include "mp3v2_api.h"
#include "fw2/decode/mp3_poly_hw.h"
#include "frame_walk.h"

#define IO(a) (*(volatile uint32_t *)(a))
#define FILEBUF ((uint8_t *)0x00400000)
static void pr(const char *s) { while (*s) IO(0xF0000000) = (uint8_t)*s++; }
static void pn(uint32_t v) { char b[12]; int i = 11; b[i] = 0; if (!v) b[--i] = '0'; while (v) { b[--i] = (char)('0' + v % 10); v /= 10; } pr(b + i); }
static inline uint32_t instret(void) { uint32_t v; __asm__ volatile ("rdinstret %0" : "=r"(v)); return v; }
static inline uint32_t cycles(void) { uint32_t v; __asm__ volatile ("rdcycle %0" : "=r"(v)); return v; }

uint32_t mp3v2_prof_back;
uint32_t mp3v2_prof_now(void) { return instret(); }
uint32_t mera_rv32_pushsum;

#define MAXF 4096
static mp3v2_state_t st;
static int16_t pcm[MP3V2_PCM_SAMPLES_MAX];
static uint32_t ct[MAXF], cb[MAXF], ck[MAXF];
static int8_t cs[MAXF];
static uint8_t cc[MAXF];
static uint16_t cp[MAXF];
static void list32(const char *name, const uint32_t *v, unsigned n) { pr(name); for (unsigned i = 0; i < n; i++) { pn(v[i]); pr(","); } pr(" "); }

int main(void)
{
    unsigned size = IO(0xF000001C), done = 0;
    while (done < size) {
        IO(0xF0000010) = (uint32_t)(FILEBUF + done); IO(0xF0000014) = done;
        IO(0xF0000018) = size - done > 65536 ? 65536 : size - done;
        unsigned k = IO(0xF0000018); if (!k) break; done += k;
    }
    uint32_t a, b, p, skipped = 0, len, n = 0, hash = 2166136261u;
    fw_container(FILEBUF, size, &a, &b);
    tau_poly_hw_enable = 1;                                   /* the unit is present: init runs its self-test (it fails against the stub) */
    mp3v2_init(&st);
    uint32_t ps0 = mera_rv32_pushsum;
    tau_poly_hw_enable = 1;
    p = a;
    while ((len = fw_next(FILEBUF, &p, b, &skipped)) && n < MAXF) {
        mp3v2_frame_info_t fi;
        uint32_t fl = (n == 0 && fw_is_tag(FILEBUF + p, len)) ? MP3V2_IN_TAG_FRAME : 0u;
        mp3v2_prof_back = 0;
        uint32_t k0 = cycles(), t0 = instret();
        mp3v2_status_t s = mp3v2_decode_frame(&st, FILEBUF + p, len, fl, pcm, &fi);
        uint32_t t1 = instret(), k1 = cycles();
        ct[n] = t1 - t0 - 1; ck[n] = k1 - k0; cb[n] = mp3v2_prof_back; cs[n] = (int8_t)s; cc[n] = fi.ch; cp[n] = fi.spf;
        hash = (hash ^ (uint32_t)(s + 8)) * 16777619u; hash = (hash ^ fi.flags) * 16777619u; hash = (hash ^ fi.conceal) * 16777619u;
        n++;
        p += len;
    }
    const uint32_t *sw = (const uint32_t *)(const void *)&st.stats;
    for (unsigned i = 0; i < sizeof st.stats / 4; i++) hash = (hash ^ sw[i]) * 16777619u;
    list32("T=", ct, n); list32("B=", cb, n); list32("K=", ck, n);
    pr("S="); for (unsigned i = 0; i < n; i++) { pn((uint32_t)(cs[i] + 8)); pr(","); } pr(" ");
    pr("C="); for (unsigned i = 0; i < n; i++) { pn(cc[i]); pr(","); } pr(" ");
    pr("P="); for (unsigned i = 0; i < n; i++) { pn(cp[i]); pr(","); } pr(" ");
    pr("X="); pn(mera_rv32_pushsum); pr(" H="); pn(hash); pr(" Z="); pn((uint32_t)sizeof st); pr(" Y="); pn(ps0); pr("\n");
    return 0;
}
