// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Firmware-in-the-loop test of the sleep block's CPU side (MMIO SLP_CTL 0x68, SLP_IDX 0x1F8, SLP_DATA 0x1FC of tau_soc.v) run by the real VexRiscv; sim/tb_sleep_soc.v plays the Pocket
 * (the 00A0 save and the blob read, the blob write and the 00A4 load). It runs the REAL record code (fw2/cores/sleep_core.h, compiled for rv32im) and the same register discipline as fw2/transport/sleep_resume.c.
 * MODE 0: the firmware writes a record (two generations, sleep_encode) through the window, back to back, and prints "SLEEP READY"; the bench saves (00A0) and reads the blob over the bridge and decodes it with
 *   its own CRC; then the bench writes a different blob (a record of seq 20 and one of seq 19, made by tools on the host) and asks for the load (00A4); the firmware sees load_pending, picks the newest valid
 *   generation with sleep_pick, checks every field, clears the flag and prints "SLEEP DONE". It also refuses the blob of another bitstream.
 * Every check prints "SLEEP ok n" or "SLEEP FAIL n". */
#include <stdint.h>
#include "../../fw2/cores/sleep_core.h"
#define REG(a) (*(volatile uint32_t *)(a))
#define CONSOLE    0x80000000u
#define R_SLP_CTL  0x80000068u
#define R_SLP_IDX  0x800001F8u
#define R_SLP_DATA 0x800001FCu
#define CV  0x4D50331Bu
#define BID 0x5B106DFDu
static void putc_(char c) { REG(CONSOLE) = (uint32_t)(uint8_t)c; }
static void puts_(const char *s) { while (*s) putc_(*s++); }
static void dec_(uint32_t v) { char t[12]; int n = 0; do { t[n++] = (char)('0' + v % 10u); v /= 10u; } while (v); while (n) putc_(t[--n]); }
static void hex_(uint32_t v) { for (int i = 28; i >= 0; i -= 4) putc_("0123456789abcdef"[(v >> i) & 15u]); }
static void chk(uint32_t n, int ok) { puts_(ok ? "SLEEP ok " : "SLEEP FAIL "); dec_(n); putc_('\n'); }
static void blob_rd(uint32_t *w) { REG(R_SLP_IDX) = 0u; (void)REG(R_SLP_CTL); for (uint32_t i = 0; i < SLEEP_WORDS; i++) w[i] = REG(R_SLP_DATA); }
int main(void)
{
    uint32_t ctl = REG(R_SLP_CTL);
    chk(1, (ctl >> 31) == 1u && (ctl & 1u) == 0u && ((ctl >> 8) & 0xFFFFu) == 0u);          /* the control word: present, nothing pending, no command seen */
    sleep_rec_t r = { 1, 1, 0, 2, 1, 1, 1, 1, 3, 4, 12, 0xC0FFEE11u, 9, 55, 777777u, 80, 1, 2, 3, 4 };
    uint32_t g[SLEEP_GEN_WORDS];
    sleep_encode(&r, 5, CV, BID, g);                                                         /* generation 1 first (sequence 5: the odd one) */
    REG(R_SLP_IDX) = SLEEP_GEN_WORDS; for (uint32_t i = 0; i < SLEEP_GEN_WORDS; i++) REG(R_SLP_DATA) = g[i];
    r.pos = 800000u; sleep_encode(&r, 6, CV, BID, g);                                        /* then generation 0 with the newer record */
    REG(R_SLP_IDX) = 0u; for (uint32_t i = 0; i < SLEEP_GEN_WORDS; i++) REG(R_SLP_DATA) = g[i];
    uint32_t w[SLEEP_WORDS]; sleep_rec_t p; uint32_t seq = 0;
    blob_rd(w);
    chk(2, sleep_pick(w, CV, BID, &p, &seq) && seq == 6u && p.pos == 800000u && p.id == 55u && p.shuffle == 1u && p.seed == 0xC0FFEE11u);     /* what was written reads back and decodes (CRC on the target) */
    puts_("SLEEP READY\n");
    uint32_t t = 0; while (!(REG(R_SLP_CTL) & 1u)) { if (++t > 400000u) { chk(3, 0); for (;;) { } } }       /* the Pocket's save and load: wait for the load */
    ctl = REG(R_SLP_CTL);
    chk(3, ((ctl >> 8) & 0xFFu) == 1u && ((ctl >> 16) & 0xFFu) == 1u);                       /* one save and one load were asked for */
    blob_rd(w);
    chk(4, sleep_pick(w, CV, BID, &p, &seq) && seq == 20u && p.id == 1234u && p.pos == 4000000u && p.held == 1u && p.keep == 0u && p.repeat == 1u && p.qn == 300u && p.volume == 42u);   /* the newest generation of the blob the Pocket wrote */
    chk(5, !sleep_pick(w, CV + 1u, BID, &p, &seq) && !sleep_pick(w, CV, BID ^ 1u, &p, &seq));                                                 /* another bitstream or library is refused */
    REG(R_SLP_CTL) = 1u;                                                                     /* handled */
    for (volatile uint32_t k = 0; k < 400u; k++) { }
    chk(6, (REG(R_SLP_CTL) & 1u) == 0u);
    puts_("SLEEP DONE\n");
    for (;;) { }
}
