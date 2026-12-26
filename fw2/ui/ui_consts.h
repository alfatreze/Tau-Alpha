// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Named constants of the ui module: the "none" sentinels and the Now Playing layout. Constants only: no code, no data. */
#ifndef P2_UI_CONSTS_H
#define P2_UI_CONSTS_H
#include "../gfx/gfx.h"          /* P2_WIDE, GFX_W */
/* ---- sentinels ----
 * UI_NONE32: a 32-bit index that names nothing (no meter, no row), or a cached signature that matches no real state, so the first comparison
 *            after a reset always differs and the item is drawn. UI_NONE8: the same for a value kept in a byte (a meter row, a small state). */
#define UI_NONE32 0xFFFFFFFFu
#define UI_NONE8  0xFFu

/* ---- Now Playing layout (Figma "now-playing", file rT7ux8u0R7SS3D34J4Idsq, nodes 384:563 playing and 384:1315 no track; 400 x 360; the regions are regions.h's NP_*) ----
 * The cover top left, the pills + title + artist + album beside it, the meter full width, the time row (state, elapsed, track n/m, total) under a progress bar,
 * and a bottom bar with the two button hints on the left and repeat / shuffle / volume on the right. */
#define NP_PILL_H    18u
#define NP_PB_H      6u
#define NP_TIME_W    100u           /* the widest a time text may be */
/* P2_WIDE=0: the one layout. P2_WIDE=1: the same names read the layout in use (np_lay, chosen by nowplaying_enter): the handheld one, which has exactly these values, or one of the three
 * docked ones of Settings > Appearance > DOCKED VIEW (DOCKED_16_9_SPEC.md section 13, D-M34). */
#if !P2_WIDE
#define NP_COV_X     8u
#define NP_COV_Y     8u
#define NP_COV_S     128u
#define NP_META_X    152u           /* the meta block beside the cover */
#define NP_META_W    (GFX_W - 160u)
#define NP_PILL_Y    22u
#define NP_TITLE_Y   58u            /* the 24 px title row of the design, the 16 px text centred in it */
#define NP_ARTIST_Y  84u
#define NP_ALBUM_Y   106u
#define NP_FAULT_Y   130u           /* the decoder-unit fault line, under the album */
#define NP_PB_X      18u            /* the progress bar and the time row */
#define NP_PB_W      (GFX_W - 36u)
#define NP_PB_Y      297u
#define NP_TIME_Y    307u
#define NP_CENTRE_X  (GFX_W / 2u)           /* the screen's centre column: the track n/m text and the fallback screen's address */
#else
typedef struct { uint16_t cov_x, cov_y, cov_s, meta_x, meta_w, pill_y, title_y, artist_y, album_y, fault_y, pb_x, pb_w, pb_y, time_y, centre_x,
                 meter_x, meter_w, meter_y0, meter_y1, head_y0, head_y1, foot_y0; } np_lay_t;
extern const np_lay_t *np_lay;
#define NP_COV_X     ((uint32_t)np_lay->cov_x)
#define NP_COV_Y     ((uint32_t)np_lay->cov_y)
#define NP_COV_S     ((uint32_t)np_lay->cov_s)
#define NP_META_X    ((uint32_t)np_lay->meta_x)
#define NP_META_W    ((uint32_t)np_lay->meta_w)
#define NP_PILL_Y    ((uint32_t)np_lay->pill_y)
#define NP_TITLE_Y   ((uint32_t)np_lay->title_y)
#define NP_ARTIST_Y  ((uint32_t)np_lay->artist_y)
#define NP_ALBUM_Y   ((uint32_t)np_lay->album_y)
#define NP_FAULT_Y   ((uint32_t)np_lay->fault_y)
#define NP_PB_X      ((uint32_t)np_lay->pb_x)
#define NP_PB_W      ((uint32_t)np_lay->pb_w)
#define NP_PB_Y      ((uint32_t)np_lay->pb_y)
#define NP_TIME_Y    ((uint32_t)np_lay->time_y)
#define NP_CENTRE_X  ((uint32_t)np_lay->centre_x)
#endif
#define NP_ICON_S    14u            /* the small icons (state glyph, bottom-bar toggles) */
#define NP_BAR_Y0    332u           /* the bottom bar: 28 px, the height of its button icons */
#define NP_BAR_H     28u
#define NP_BAR_EDGE  12u            /* the bar's left and right margin */
#define NP_BAR_TEXT_DY 6u           /* a hint's text below the bar's top */
#define NP_BAR_ICON_DY 7u           /* a 14 px icon centred in the bar */
#define NP_BAR_R_X   (GFX_W - NP_BAR_R_W)           /* the right side of the bar (repeat, shuffle, volume): the box ... */
#define NP_BAR_R_W   164u
#define NP_BAR_R_X0  (GFX_W - 130u)           /* ... and where its first icon starts */
#define NP_FB_TEXT_X 30u            /* the fallback screen: its text column inside the meter box ... */
#define NP_FB_URL_Y  288u           /* ... and the address box below it */
#define NP_FB_URL_H  32u
#define NP_FB_URL_TY 296u
#endif
