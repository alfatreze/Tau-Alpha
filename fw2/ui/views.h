// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 views: the table of view_t (cores/view_core.h) and its Helios regions. One place a view is left (views_switch); each view's regions are marked dirty when it is entered and as its content changes;
 * views_flush() draws the dirty regions the beam is not in. */
#ifndef P2_VIEWS_H
#define P2_VIEWS_H
#include <stdint.h>
#include "../gfx/gfx.h"                     /* P2_WIDE */
enum { V_NOWPLAYING = 0, V_LIBRARY, V_SETTINGS, V_INFO, V_REPORT, V_HALCYON, V_FULLSCREEN, V_CONFIGURE, V_CHECK, V_CONTROLS, V_HELP, V_ABOUT, V_CHAPTERS, V_THEMEEDIT, VIEW_COUNT };
typedef struct { void (*info_init)(void); void (*info_key)(uint32_t keys); void (*info_draw)(void); void (*report_draw)(void); void (*check_enter)(void);
                 int (*check_key)(uint32_t); void (*check_tick)(void); void (*check_draw)(void); uint32_t (*check_dirty)(void); void (*check_exit)(void); void (*check_repaint)(void);
                 void (*report_payload)(const uint8_t *, uint32_t); void (*about_init)(void); void (*about_key)(uint32_t keys); void (*about_draw)(void); } views_diag_t;
void     views_set_diag(const views_diag_t *d);   /* before views_init: the Info and Report pages (diagnostics) */
void     views_init(void);                  /* registers the regions, enters Now Playing */
void     views_refresh(void);              /* the colours changed: the current view repaints itself in place */
#if P2_WIDE
/* once per loop pass: R_INPUT's docked bit; a change repaints the view for the other width, then widens or narrows the picture (shown = 0: the screen is blanked, black) */
void     views_dock(uint32_t docked, int shown);
#endif
void     views_switch(int to);              /* a view id, or VW_BACK */
void     views_input(uint32_t edge);        /* a key edge to the current view */
void     views_mark(void);                  /* once per loop pass: the current view marks what needs a redraw */
void     views_flush(void);                 /* once per loop pass: draws the dirty regions whose rows are safe */
uint32_t views_cur(void);
void     views_report_payload(const uint8_t *p, uint32_t n);   /* the next report draw shows this meter config, then the report view is entered by the caller */
void     views_report_refresh(void);        /* the report is on screen: draw it again */
#endif
