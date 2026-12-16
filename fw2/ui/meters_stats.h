// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The meter host's loader and selection counters (PSRAM state, fw2/ui/meters_packs.c and meters_select.c). Written only by the meter host (fw2/ui/meters*.c, one translation
 * unit); every other module reads them (the Info rows MTOC, MWIN and MSEL). Not in meter.h: the meter sources, their WebAssembly twins and the SDK copy hash that header. */
#ifndef P2_METERS_STATS_H
#define P2_METERS_STATS_H
#include <stdint.h>
extern uint32_t mtoc_state, mtoc_count, mtoc_err, mtoc_bad_row, mtoc_src, mtoc_cyc;                                     /* the pack file's table of contents: 0 none, 1 loaded, 2 refused; rows; error; its bad row; source; load cycles */
extern uint32_t mwin_loads, mwin_last_cyc, mwin_max_cyc, mwin_last_hash, mwin_err, mwin_strikes, mwin_refused;           /* pack window loads, their cost, the last pack's hash, the first error, strikes, refusals */
extern uint32_t mwin_readfail, mwin_readfail_cyc, mwin_q_last, mwin_q_max, mwin_last_row;                                /* failed card reads and their cost, the quiesce wait (last, worst), the last row refused */
extern uint32_t msel_saved;                                                                                               /* the saved selection (the 31-bit hash) */
extern uint32_t msel_commits, msel_aborts, msel_clean_s, msel_pend_hash, msel_skipped, msel_notune, msel_cur_notune, msel_rows;   /* the selection commit rule's counters */
#endif
