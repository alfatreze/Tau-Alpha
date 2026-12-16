// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 counter registry instance (spec P9, section 12.2): the table that generates the Info page and the report rows. A module adds rows in its own file via
 * CNT_REGISTER-style entries in counters.c (S2 keeps one table; modules contribute fragments from S3 on). */
#ifndef P2_INFO_COUNTERS_H
#define P2_INFO_COUNTERS_H
#include "../cores/counters_core.h"   /* the generic registry logic (cores); this file is the Player 2 INSTANCE of the table, owned by diagnostics */
extern const cnt_t counters_table[];
extern const uint32_t counters_count;
void counters_init(void);
#include "../cores/monoclock_core.h"
extern mc_t counters_up_clk;           /* the uptime clock: the main loop advances it every pass (the only ways it stays exact: mc_update needs a call at least every 64 s, and the Info and Report pages are not open that often) */
extern uint32_t counters_uptime_s;     /* seconds since the player started, written by the main loop from counters_up_clk (read by the Info page, the Report and About) */
extern uint32_t counters_loops, counters_loop_max_cyc, counters_keys, counters_aout_init;   /* the main loop's own measurements, published through the functions below */
/* The main loop publishes through these (the counter registry stays the one writer of its variables; they inline to plain stores). */
static inline void counters_publish_aout_init(uint32_t r) { counters_aout_init = r; }               /* aout_init()'s result: nonzero = no audio output */
static inline void counters_publish_pass(uint32_t loops, uint32_t keys) { counters_loops = loops; counters_keys = keys; }
static inline void counters_publish_loop_max(uint32_t cyc) { counters_loop_max_cyc = cyc; }        /* the slowest pass so far */
static inline uint32_t counters_uptime_tick(uint32_t now, uint32_t hz) { counters_uptime_s = mc_update(&counters_up_clk, now, hz); return counters_uptime_s; }   /* advance the uptime clock */
void counters_refresh(void);           /* updates the shadow values derived from cycles and status words (called a few times a second) */
#endif
