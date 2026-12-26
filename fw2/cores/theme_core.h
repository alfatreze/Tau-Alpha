// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/theme_core.h -- the small rules of picking a theme: the accent step wraps over the theme's list and a saved index this build does not have falls back. Pure (sim/test_p2_theme.py).
 * The colours themselves are derived by theme_gen_core.h. */
#ifndef THEME_CORE_H
#define THEME_CORE_H
#include <stdint.h>
/* The pick moved by one (L1/R1): wraps over n entries. */
static inline uint32_t tc_pick_step(uint32_t idx, uint32_t n, int dir)
{
    if (!n) return 0u;
    return dir > 0 ? (idx + 1u < n ? idx + 1u : 0u) : (idx && idx < n ? idx - 1u : n - 1u);
}
/* A saved index that is not a theme, mode or accent of this build falls back to the default. */
static inline uint32_t tc_valid(uint32_t v, uint32_t n, uint32_t def) { return v < n ? v : def; }
#endif
