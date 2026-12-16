// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera B-1214: the player's timed region on the project's RV32IM simulator (tools/mp3_v2_measure/rvprof.c). Own code, Tau Alpha. HOST MODEL ONLY.
 *
 * decode_rv32.c times mp3v2_decode_frame alone, on a frame that sits in the uncached stream RAM. On the Pocket fw2/transport/mp3play.c times mp3d_step (dec_us): the window
 * refill (compaction of MP3D_WIN, stream_take from the 24 KB ring read through the 0xC0000000 alias), the sync search and confirmation, the frame decode out of the WINDOW
 * (cached BRAM), and the trim bookkeeping. This harness runs exactly that: fw2/cores/mp3_frames_core.h (the shipped driver, whatever the tree holds) over a
 * 0x6000-byte ring placed at RING_ADDR (inside the range cycle_model.py gives rvprof as --uc, so every CPU read of the ring costs the measured alias load). The stream pump
 * (stream_pump + the DMA copy) runs OUTSIDE the timed region, as it does on the device (the APF DMA fills the ring; the pump is not part of dec_us). One mp3d_step per frame is
 * timed with rdcycle; output keys T K S C P as decode_rv32.c (cycle_model.run_mera parses them). The window unit is the RAM stub (tools/mp3v2/backend_rv32_regs.h).
 * -DMERA_STAGES=1 (B-1219, sim/test_mera_stages.py): the Diagnostic Build's stage counters are compiled in; Q= prints their sums over every step (FB, FC, ALIAS,
 * IMDCT gross, DCT, FRAME of fw2/decode/mp3v2/mera_stages.h, then the cycles of every mp3d_step) and V= the same split for the steps that returned a 1152-sample block. */
#include <stdint.h>
#include "mp3_frames_core.h"
#include "mera_stages.h"
#include "fw2/decode/mp3_poly_hw.h"

#define IO(a) (*(volatile uint32_t *)(a))
#define RING_ADDR 0x00500000u
#define RING_SZ   0x6000u
static void pr(const char *s) { while (*s) IO(0xF0000000) = (uint8_t)*s++; }
static void pn(uint32_t v) { char b[12]; int i = 11; b[i] = 0; if (!v) b[--i] = '0'; while (v) { b[--i] = (char)('0' + v % 10); v /= 10; } pr(b + i); }
static inline uint32_t instret(void) { uint32_t v; __asm__ volatile ("rdinstret %0" : "=r"(v)); return v; }
static inline uint32_t cycles(void) { uint32_t v; __asm__ volatile ("rdcycle %0" : "=r"(v)); return v; }

uint32_t mp3v2_prof_back;
uint32_t mp3v2_prof_now(void) { return instret(); }
uint32_t mera_rv32_pushsum;

#define MAXF 4096
static mp3v2_state_t st;
static mp3d_t D;
static stream_t S;
static uint32_t ct[MAXF], ck[MAXF];
static uint8_t cc[MAXF], cs[MAXF];
static uint16_t cp[MAXF];
static void list32(const char *name, const uint32_t *v, unsigned n) { pr(name); for (unsigned i = 0; i < n; i++) { pn(v[i]); pr(","); } pr(" "); }

static uint32_t now_t;
#if MERA_STAGES
static uint32_t q_all[MERA_ST_N + 1], q_ok[MERA_ST_N + 1];
#endif
static void pump(void)                       /* the platform side: the APF DMA copy (not timed, not in dec_us) */
{
    io_result_t res = IO_PENDING; io_req_t r;
    for (;;) {
        if (!stream_pump(&S, now_t += 1000u, res, &r)) break;
        IO(0xF0000010) = RING_ADDR + r.dst; IO(0xF0000014) = r.off; IO(0xF0000018) = r.len;
        res = IO(0xF0000018) == r.len ? IO_OK : IO_FAIL;
    }
}

int main(void)
{
    unsigned size = IO(0xF000001C), n = 0;
    tau_poly_hw_enable = 1;
    mp3v2_init(&st);
    tau_poly_hw_enable = 1;
    mp3d_open(&D, &st);
    stream_init(&S, RING_SZ, 0x7FFFFFFFu);
    stream_open(&S, 0, size, 0);
    const uint8_t *ring = (const uint8_t *)RING_ADDR;
    unsigned guard = 0;
    while (n < MAXF && guard++ < 20u * MAXF) {
        pump();
        pcm_blk_t b;
        uint32_t k0 = cycles(), t0 = instret();
        mp3d_step_t r = mp3d_step(&D, &S, ring, &b);
        uint32_t t1 = instret(), k1 = cycles();
#if MERA_STAGES
        for (unsigned i = 0; i < MERA_ST_N; i++) { q_all[i] += mera_st_cyc[i]; if (r == MS_BLOCK && b.spf == 1152u) q_ok[i] += mera_st_cyc[i]; }
        q_all[MERA_ST_N] += k1 - k0; if (r == MS_BLOCK && b.spf == 1152u) q_ok[MERA_ST_N] += k1 - k0;
        for (unsigned i = 0; i < MERA_ST_N; i++) mera_st_cyc[i] = 0;
#endif
        if (r == MS_EOF || r == MS_ERROR) break;
        if (r != MS_BLOCK) continue;
        ct[n] = t1 - t0 - 1; ck[n] = k1 - k0; cs[n] = 8; cc[n] = (uint8_t)b.ch; cp[n] = (uint16_t)b.spf;
        n++;
    }
    list32("T=", ct, n); list32("K=", ck, n);
    pr("S="); for (unsigned i = 0; i < n; i++) { pn(cs[i]); pr(","); } pr(" ");
    pr("C="); for (unsigned i = 0; i < n; i++) { pn(cc[i]); pr(","); } pr(" ");
    pr("P="); for (unsigned i = 0; i < n; i++) { pn(cp[i]); pr(","); } pr(" ");
    pr("B="); for (unsigned i = 0; i < n; i++) pr("0,");
#if MERA_STAGES
    list32(" Q=", q_all, MERA_ST_N + 1); list32("V=", q_ok, MERA_ST_N + 1);
#endif
    pr(" X="); pn(mera_rv32_pushsum); pr(" H=0 Z="); pn((uint32_t)sizeof st); pr(" Y=0\n");
    return 0;
}
