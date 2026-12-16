// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
/* The Diagnostic Build only (fw2/diag_features.json): fw2/build.sh DIAG=0 leaves this file out and meters_cost.h turns the hooks into empty inline functions. */
#include "meters_cost.h"
#include "meter.h"
#include "../gfx/gfx_engine.h"
#include "../platform/platform.h"
_Static_assert(sizeof(((meter_stats_t *)0)->max_cyc) / sizeof(uint32_t) == METER_COST_SLOTS, "METER_COST_SLOTS must follow meter_stats.max_cyc");
mcost_t meter_cost[METER_COST_SLOTS];
static uint32_t mc_t0, mc_stall0, mc_fence0;
void meter_cost_mark(void) { mc_t0 = cycles(); mc_stall0 = gfx_stall_cyc; mc_fence0 = gfx_fence_cyc; }
void meter_cost_note(uint32_t meter, uint32_t cmds)
{
    if (meter < METER_COST_SLOTS) mcost_add(&meter_cost[meter], cmds, cycles() - mc_t0, gfx_stall_cyc - mc_stall0, gfx_fence_cyc - mc_fence0);
}
