// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Text with characters beyond Latin-1 (goal 9.6): UTF-8 strings drawn with the built-in font for Latin-1 and with a glyph pack (cores/glyphpack_core.h) for the rest. */
#ifndef P2_CJK_H
#define P2_CJK_H
#include <stdint.h>
int      cjk_open(const uint8_t *pack, uint32_t len);       /* the pack to draw from (kept, not copied): 1 = usable. 0, or a damaged pack, leaves Latin-1 only */
uint32_t cjk_text(uint32_t x, uint32_t y, const char *utf8, uint16_t fg, uint16_t bg);     /* like gfx_text; a character neither font has is '?' */
uint32_t cjk_width(const char *utf8);
#endif
