// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness of fw2/transport/sleep_resume.c (sim/test_p2_sleep_io.py): the firmware's own service loop against a model of the sleep block (the 64-word record RAM and the control word of
 * src/fpga/core/tau_sleep_ctl.sv) and a fake player. One command per line on stdin, numbers in decimal:
 *   present 0|1            the sleep block is built in (control word bit 31)
 *   lib S B                library state (0 not loaded, 1 loaded, 2 failed) and build id
 *   fake <valid> <20 fields>  what mp3play_sleep_get returns (valid 0: nothing to record)
 *   now <id> <pos> <started> <rate>  what mp3play_sleep_now returns
 *   apply 0|1              what mp3play_sleep_apply answers
 *   t <ms>                 set the clock (milliseconds)
 *   s                      one sleep_service call at the clock
 *   wake <64 words>        the Pocket writes the blob into the RAM and asks for the load (load_pending, load counter + 1)
 *   save                   the Pocket asks for a save (00A0): the save counter + 1
 *   ram                    print the 64 RAM words
 *   stat                   print: present saves loads writes applied skipped rejects reason seq last_seq pos_delta  pending  nwrites_to_ram  applies_called
 *   lastapply              print the record apply was last called with (20 fields) or "-"
 * The 20 fields are those of sim/p2_sleep_harness.c. */
#include <stdio.h>
#include <string.h>
#include <stdint.h>
static uint32_t ram[64], ridx, now_ms, ctl_pending, n_save, n_load, present = 1, nram_writes, applies;
static uint32_t cyc(void) { return (uint32_t)((uint64_t)now_ms * 66667u); }
static uint32_t reg_rd(uint32_t a)
{
    switch (a) {
    case 0x800001F8u: return ridx;
    case 0x800001FCu: { const uint32_t v = ram[ridx & 63u]; ridx++; return v; }
    case 0x80000068u: return (present ? 0x80000000u : 0u) | (n_load << 16) | (n_save << 8) | ctl_pending;
    case 0x8000000Cu: return cyc();
    }
    return 0;
}
static void reg_wr(uint32_t a, uint32_t v)
{
    if (a == 0x800001F8u) ridx = v & 63u;
    else if (a == 0x800001FCu) { ram[ridx & 63u] = v; ridx++; nram_writes++; }
    else if (a == 0x80000068u) { if (v & 1u) ctl_pending = 0; }
}
#define P2_HOST 1
#define REG_RD(a) reg_rd(a)
#define REG_WR(a, v) reg_wr((a), (v))
#include "../fw2/transport/sleep_resume.c"
static uint32_t lib_s = 1, lib_b = 1, fake_valid, apply_ok = 1, now_id, now_pos, now_st, now_rate = 44100, have_apply;
static sleep_rec_t fake, applied_rec;
uint32_t mp3play_library(uint32_t *err, uint32_t *n) { *err = 0; *n = 100; return lib_s; }
uint32_t library_build_id(void) { return lib_s == 1 ? lib_b : 0u; }
uint32_t mp3play_sleep_get(sleep_rec_t *r) { if (!fake_valid) return 0u; *r = fake; return 1u; }
void mp3play_sleep_now(uint32_t *id, uint32_t *pos, uint32_t *st, uint32_t *rate) { *id = now_id; *pos = now_pos; *st = now_st; *rate = now_rate; }
uint32_t mp3play_sleep_apply(const sleep_rec_t *r) { applies++; applied_rec = *r; have_apply = 1; return apply_ok; }
static int rd_rec(sleep_rec_t *r)
{
    unsigned long v[20];
    for (int i = 0; i < 20; i++) if (scanf("%lu", &v[i]) != 1) return 0;
    r->started = v[0]; r->playing = v[1]; r->held = v[2]; r->repeat = v[3]; r->shuffle = v[4]; r->keep = v[5]; r->exact = v[6]; r->kind = v[7]; r->parent = v[8]; r->qpos = v[9]; r->qn = v[10];
    r->seed = v[11]; r->anchor = v[12]; r->id = v[13]; r->pos = v[14]; r->volume = v[15]; r->rg_mode = v[16]; r->rate_mode = v[17]; r->sel_pitch = v[18]; r->sel_stretch = v[19];
    return 1;
}
int main(void)
{
    char c[16]; unsigned a, b, x;
    while (scanf("%15s", c) == 1) {
        if (!strcmp(c, "present")) { scanf("%u", &a); present = a; }
        else if (!strcmp(c, "lib")) { scanf("%u %u", &a, &b); lib_s = a; lib_b = b; }
        else if (!strcmp(c, "fake")) { scanf("%u", &a); fake_valid = a; if (!rd_rec(&fake)) return 2; }
        else if (!strcmp(c, "now")) { scanf("%u %u %u %u", &a, &b, &x, &now_rate); now_id = a; now_pos = b; now_st = x; }
        else if (!strcmp(c, "apply")) { scanf("%u", &a); apply_ok = a; }
        else if (!strcmp(c, "t")) { scanf("%u", &a); now_ms = a; }
        else if (!strcmp(c, "s")) sleep_service(cyc());
        else if (!strcmp(c, "wake")) { for (int i = 0; i < 64; i++) { scanf("%u", &a); ram[i] = a; } ctl_pending = 1; n_load = (n_load + 1) & 255u; }
        else if (!strcmp(c, "save")) n_save = (n_save + 1) & 255u;
        else if (!strcmp(c, "ram")) { for (int i = 0; i < 64; i++) printf("%u%c", ram[i], i == 63 ? '\n' : ' '); }
        else if (!strcmp(c, "stat")) printf("%u %u %u %u %u %u %u %u %u %u %u %u %u %u\n", sleep_stat.present, sleep_stat.saves, sleep_stat.loads, sleep_stat.writes, sleep_stat.applied, sleep_stat.skipped, sleep_stat.rejects,
                                            sleep_stat.reason, sleep_stat.seq, sleep_stat.last_seq, sleep_stat.pos_delta, ctl_pending, nram_writes, applies);
        else if (!strcmp(c, "lastapply")) { if (!have_apply) puts("-"); else { const sleep_rec_t *r = &applied_rec; printf("%u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u\n", r->started, r->playing, r->held, r->repeat, r->shuffle, r->keep, r->exact, r->kind, r->parent, r->qpos, r->qn, r->seed, r->anchor, r->id, r->pos, r->volume, r->rg_mode, r->rate_mode, r->sel_pitch, r->sel_stretch); } }
        else return 2;
    }
    return 0;
}
