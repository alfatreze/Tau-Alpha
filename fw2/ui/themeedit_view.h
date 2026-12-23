// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Settings > Appearance > MY THEMES: make, change and delete user themes on the Pocket. The theme being edited is the one in use, so every screen of the editor is its own preview. */
#ifndef P2_THEMEEDIT_VIEW_H
#define P2_THEMEEDIT_VIEW_H
#include <stdint.h>
void themeedit_view_enter(void);
void themeedit_view_exit(void);               /* writes the themes if anything changed */
int  themeedit_view_input(uint32_t edge);
void themeedit_view_draw(void);
void themeedit_view_redraw(void);
int  themeedit_typing(void);                  /* the name keyboard is up: Select switches keyboards */
#endif
