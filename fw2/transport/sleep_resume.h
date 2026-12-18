// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Pocket sleep, the register side (docs/specs/features/playback/SLEEP_RESUME_SPEC.md, decision D-S01). On a bitstream built with TAU_SLEEP (tau_sleep_ctl.sv + the record RAM at bridge 0x40000000)
 * the CPU keeps a resume record (cores/sleep_core.h) current in the RAM, and at a wake (the Pocket's 00A4 load: load_pending) applies the record the Pocket wrote back. Without TAU_SLEEP (the
 * control word reads 0) everything here does nothing. The state lives in the cold image. */
#ifndef P2_SLEEP_RESUME_H
#define P2_SLEEP_RESUME_H
#include <stdint.h>
typedef struct {
    uint32_t present;       /* the sleep block is built in (control word bit 31) */
    uint32_t saves, loads;  /* 00A0 saves and 00A4 loads the Pocket has asked for (the bitstream's 8-bit counters, as seen, wrap-safe totals) */
    uint32_t writes;        /* records written through */
    uint32_t applied;       /* wakes restored */
    uint32_t skipped;       /* wakes where the player was already there (the core never stopped) */
    uint32_t rejects;       /* loads whose record was refused */
    uint32_t reason;        /* the last refusal: 1 no valid generation (torn, foreign bitstream or library), 2 the library does not fit the queue, 3 library not loaded */
    uint32_t seq;           /* sequence number of the last record written */
    uint32_t last_seq;      /* sequence number of the last record loaded */
    uint32_t pos_delta;     /* pairs between the loaded record and the player at the time (when it was already there) */
} sleep_stat_t;
extern sleep_stat_t sleep_stat;
void sleep_service(uint32_t now);      /* called every pass of the main loop, does its work about every 50 ms: apply a wake, write the record through */
#define SLEEP_PERIOD_MS  50u
#endif
