// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The per-meter cost profiler (Talos 2 T4 gate, cores/meter_cost_core.h): the Diagnostic Build's strong meter_cost_mark/meter_cost_note replace the weak no-ops of
 * fw2/ui/meters_tick.c; the Info rows "M ..." read meter_cost[]. */
#ifndef P2_METER_COST_H
#define P2_METER_COST_H
#include "../cores/meter_cost_core.h"
extern mcost_t meter_cost[8];        /* per meter (the index of meter_stats.max_cyc): the cost of its ordinary ticks, forced repaints left out; rows "M ..." */
#endif
