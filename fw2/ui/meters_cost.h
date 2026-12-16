// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The per-meter cost profiler (Talos 2 T4 gate, cores/meter_cost_core.h), owned by the meter host: meters_tick.c marks the start of a tick and notes its cost; the Info rows
 * "M ..." (fw2/diagnostics/info_counters.c) read meter_cost[]. The Diagnostic Build only (fw2/diag_features.json): with P2_DIAG=0, fw2/build.sh leaves meters_cost.c out and the
 * two hooks below are empty inline functions, so the normal build carries neither the calls nor the table. */
#ifndef P2_METERS_COST_H
#define P2_METERS_COST_H
#include <stdint.h>
#define METER_COST_SLOTS 8u          /* meters profiled: the size of meter_stats.max_cyc (ui/meter.h); a tick of a higher index is not recorded */
#if P2_DIAG
#include "../cores/meter_cost_core.h"
extern mcost_t meter_cost[METER_COST_SLOTS];   /* per meter (the index of meter_stats.max_cyc): the cost of its ordinary ticks, forced repaints left out; written by meters_cost.c only */
void meter_cost_mark(void);                     /* the tick starts: remember the cycle counter and the engine's stall and fence cycles */
void meter_cost_note(uint32_t meter, uint32_t cmds);   /* the tick of `meter` ended after issuing `cmds` engine commands: add its cost */
#else
static inline void meter_cost_mark(void) { }
static inline void meter_cost_note(uint32_t meter, uint32_t cmds) { (void)meter; (void)cmds; }
#endif
#endif
