// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/grid_core.h -- the picture grids of Settings > THEME and METERS: three across. Pure; host-tested through menupages_core.h (sim/test_p2_menupages.py). */
#ifndef GRID_CORE_H
#define GRID_CORE_H
#include <stdint.h>
#define MG_COLS 3u
#define MG_VIS_TGRID 12u                                       /* themes: four rows of three */
#define MG_VIS_MGRID 9u                                        /* meters: three rows of three */
/* one step in a grid of n: Left/Right walk every tile, Up/Down keep the column; both wrap, and a short last row takes its last tile */
static inline uint32_t mg_grid_step(uint32_t sel, uint32_t n, int dx, int dy)
{
    if (!n) return 0;
    if (dx) return dx > 0 ? (sel + 1u < n ? sel + 1u : 0u) : (sel ? sel - 1u : n - 1u);
    const uint32_t col = sel % MG_COLS, row = sel / MG_COLS, last = (n - 1u) / MG_COLS;
    const uint32_t to = dy > 0 ? (row < last ? row + 1u : 0u) : (row ? row - 1u : last);
    const uint32_t s = to * MG_COLS + col;
    return s < n ? s : n - 1u;
}
#endif
