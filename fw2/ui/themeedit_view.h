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
/* a small rounded colour swatch, rimmed when it would not show on `on` (also Settings > ACCENT) */
void ui_round(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t r, uint16_t c);      /* a filled rounded rectangle, r 2..5 */
void ui_chip(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t r, uint16_t c, uint16_t on);
int  themeedit_typing(void);                  /* the name keyboard is up: Select switches keyboards */
#endif
