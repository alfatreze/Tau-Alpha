// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
/* The Diagnostic Build only (fw2/diag_features.json): fw2/build.sh DIAG=0 leaves this file out and the weak no-ops of fw2/ui/meters_tick.c stay. */
#include "meter_cost.h"
#include "../platform/platform.h"
mcost_t meter_cost[8];
extern uint32_t gfx_stall_cyc, gfx_fence_cyc;   /* fw2/gfx/gfx.c, T0 counters */
static uint32_t mc_t0, mc_stall0, mc_fence0;
void meter_cost_mark(void) { mc_t0 = cycles(); mc_stall0 = gfx_stall_cyc; mc_fence0 = gfx_fence_cyc; }                       /* strong: overrides the weak no-op in fw2/ui/meters.c */
void meter_cost_note(uint32_t meter, uint32_t cmds) { if (meter < 8u) mcost_add(&meter_cost[meter], cmds, cycles() - mc_t0, gfx_stall_cyc - mc_stall0, gfx_fence_cyc - mc_fence0); }   /* fw2/gfx/gfx.c, T0 of the Talos plan (not in gfx.h: the wasm meter preview hashes that header) */
