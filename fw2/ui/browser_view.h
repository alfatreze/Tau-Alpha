// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#ifndef P2_BROWSER_VIEW_H
#define P2_BROWSER_VIEW_H
#include "../cores/keyboard_core.h"
void keyboard_draw_kb(const kb_t *k, const char *head, const char *hint, int clear);   /* the on-screen keyboard, for any view that asks for a name */
void browser_view_enter(void);   /* clear and draw the frame */
void browser_view_draw(void);    /* redraw the rows when the browser's content changed */
#endif
