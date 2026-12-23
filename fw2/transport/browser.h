// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 library browser state (transport side): the navigation core over the real library, and the rows the view draws. A Play on a track row builds the queue and starts it. */
#ifndef P2_BROWSER_H
#define P2_BROWSER_H
#include <stdint.h>
#include "../cores/keyboard_core.h"
#define BROWSER_ROWS 9u
typedef struct {
    char head[28];                         /* the level's name */
    char rows[BROWSER_ROWS][44]; uint8_t is_track[BROWSER_ROWS], has_ch[BROWSER_ROWS], is_fav[BROWSER_ROWS];      /* has_ch: chapters (marked CH); is_fav: the star */
    uint32_t sel, top, count, depth, n;    /* n = rows filled */
    uint32_t gen;                          /* changes whenever the content changed */
    uint8_t page;                          /* 0 a list, 1 the X menu, 2 the QUEUE tab, 3 the keyboard, 4 pick a playlist, 5 delete? */
    const kb_t *kb;                        /* page 3: the name being typed; rows[0] = what an empty name becomes */
} browser_view_t;
void browser_enter(void);                  /* open at Home (or where it was left) */
int  browser_key(uint32_t edge);           /* 1 = leave the browser (Back at Home, or a track was started) */
const browser_view_t *browser_view(void);
/* The CHAPTERS page of a track with ID3 chapters (docs/specs/features/library/CUE_CHAPTERS_SCOPE.md 5.5): opened from the library (Y on a track row) or from the playing track. */
typedef struct {
    uint32_t sel, top, count, n, gen;      /* n = rows filled */
} chapters_view_t;
void chapters_row(uint32_t i, char *title, uint32_t cap, char *time);        /* the text of window row i, read when the view draws it (the view keeps no copy) */
int  chapters_open(uint32_t from_playing);       /* 1 = opened (the track has chapters); 0 = nothing to show */
int  chapters_key(uint32_t edge);                /* 0 stay, 1 back, 2 a chapter was started (leave to Now Playing) */
const chapters_view_t *chapters_view(void);
const char *chapters_now(void);                  /* Now Playing: the title of the chapter the heard position is in; "" when the track has no chapters or none has started */
int browser_typing(void);                                  /* 1 while a name is being typed */
#endif
