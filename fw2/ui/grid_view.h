// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Settings > THEME and METERS as a grid (fw2/ui/grid_view.c): three pictures across with the name under each, one look for both. The navigation is cores/menupages_core.h's (mg_grid). */
#ifndef P2_GRID_VIEW_H
#define P2_GRID_VIEW_H
#include <stdint.h>
/* The whole page from tile `top`: `sel` highlighted, `cur` the one in use (its star). */
void grid_themes_draw(const char *title, uint32_t top, uint32_t sel, uint32_t n, uint32_t cur);
void grid_meters_draw(const char *title, uint32_t top, uint32_t sel, uint32_t n, uint32_t cur);
#endif
