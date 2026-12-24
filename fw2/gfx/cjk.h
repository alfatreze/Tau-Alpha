// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Characters beyond Latin-1 (goal 9.6): gfx_text hands their two-byte codes (gfx.h) to this module, which draws them from the loaded language's glyph pack
 * (cores/glyphpack_core.h), or, for lead byte 0x1F, from the built-in glyphs of the languages' own names. */
#ifndef P2_CJK_H
#define P2_CJK_H
#include <stdint.h>
void cjk_init(void);                                 /* sets gfx_wide */
int  cjk_open(const uint8_t *pack, uint32_t len);    /* the language's pack (kept, not copied): 1 = usable; 0 leaves only the built-in names */
#endif
