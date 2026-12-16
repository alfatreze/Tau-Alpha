// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
/* The meter host: ONE translation unit made of parts (fw2/ui/meters_internal.h says what each part holds and why they are one unit). */
#include "meters_internal.h"
#include "meters_registry.c"
#include "meters_presets.c"
#include "meters_select.c"
#ifdef P2_PACKS
#include "meters_packs.c"                                            /* the meter bin, its TOC and the window a pack runs in */
#else
#include "meters_builtin.c"                                          /* no meter bin: Winamp Bars is the one meter */
#endif
#include "meters_tick.c"
void meters_init(void)
{
    packs_reset();
    meters_presets_reset();
    meters_select_reset();
    cur = 0; meter_count = METER_N;
    act_builtin(); meter_table[0].set_pre(0u);
}
#ifdef P2_HOST
#include "meters_settings.c"          /* a host harness is ONE translation unit: the settings interface (a separate cold object in the firmware, fw2/build.sh) is part of it */
#endif
