// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#ifndef P2_CHAPTERS_VIEW_H
#define P2_CHAPTERS_VIEW_H
#include <stdint.h>
void chapters_view_enter(void);      /* clear and draw the frame */
void chapters_view_draw(void);       /* redraw the rows when the list changed */
int  chapters_view_input(uint32_t edge);   /* a key edge: VW_STAY, VW_BACK, or V_NOWPLAYING once a chapter was started */
int  chapters_view_open_playing(void);     /* the playing track's CHAPTERS page (Start+Y); 0 when it has none (nothing changes) */
#endif
