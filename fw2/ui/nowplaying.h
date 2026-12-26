// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 Now Playing view (spec section 11): draws the heard track's text, the clock and the bar from np_info_t (the transport's view of what is HEARD), only the fields that changed.
 * It owns pixels and nothing else: it never touches transport state. */
#ifndef P2_NOWPLAYING_H
#define P2_NOWPLAYING_H
#include <stdint.h>
#include "../gfx/gfx.h"             /* P2_WIDE */
void nowplaying_enter(void);     /* clear the screen and forget what was drawn */
void nowplaying_draw_head(void);    /* rows 0..210: the heard track's text, clock, bar and cover; cheap when nothing changed */
void nowplaying_draw_meter(void);   /* rows 212..292 */
void nowplaying_draw_foot(void);    /* rows 296..360: volume, tempo, repeat, shuffle, the key hint */
uint32_t nowplaying_fallback(void);   /* FB_* (cores/help_core.h): which fallback screen is up, 0 = the normal player */
int  nowplaying_input(uint32_t edge);   /* the plain key edges; returns VW_STAY (-1) */
uint32_t nowplaying_lr(uint32_t keys, uint32_t edge, uint32_t rel, uint32_t now, uint32_t active);
/* Left/Right keys of Now Playing, once per loop pass (`now` in CPU cycles): KEY_LEFT / KEY_RIGHT for a tap (change track), else 0.
 * A hold of 0.4 s steps by SEEK STEP, a longer one scrubs; ONE seek goes out at the release. */
void nowplaying_mark(void);         /* once per loop pass: marks the three regions (their ids are views.h NP_REGIONS) */
int  nowplaying_cover_small(int *loaded);   /* the library: 1 = art_tiny_draw shows the playing track's cover (loads it when needed; *loaded = a load was tried) */
#if P2_WIDE
extern uint8_t np_dock_view;        /* the docked layout (Settings > Appearance > DOCKED VIEW, saved): 0 side by side, 1 big cover, 2 full width */
#endif
extern uint8_t np_art_on;           /* Album art on/off (Settings > Appearance) */
#endif
