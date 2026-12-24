// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "lang.h"
#include "../platform/mmio.h"
#include "../cores/lang_core.h"
#include "../gfx/cjk.h"
#include "../gfx/gfx.h"
#include "../transport/lyrics_load.h"

#define LANG_AT  0xA4580000u                  /* the loaded language file: free PSRAM, not the heap */
#define LANG_CAP 0x20000u
static uint8_t want, have = 0xFFu, ready;
static lg_t table;

void ui_lang_set(uint32_t v) { want = (uint8_t)(v <= 2u ? v : 0u); }
uint32_t ui_lang(void) { return want; }
P2_COLD_TEXT void ui_lang_ensure(void)
{
    if (have == want) return;
    have = want; ready = 0;
    if (!want) return;
    uint8_t *const buf = (uint8_t *)(uintptr_t)LANG_AT;
    const uint32_t len = lang_load(want == 1u ? "tau-lang-ja.bin" : "tau-lang-zh.bin", buf, LANG_CAP);
    if (!len) { have = 0xFFu; return; }       /* not there (or the card not read yet): English, and try again next time */
    ready = lg_open(&table, buf, len) && cjk_open(buf + table.pack, table.pack_len);
}
/* a string with its own CJK characters (a language's name) needs the glyph path even in English */
P2_COLD_TEXT static int wide(const char *s)
{
    for (; *s; s++) if (((uint8_t)s[0] & 0xF0u) == 0xE0u && ((uint8_t)s[1] & 0xC0u) == 0x80u && ((uint8_t)s[2] & 0xC0u) == 0x80u) return 1;
    return 0;
}
P2_COLD_TEXT uint32_t ui_text(uint32_t x, uint32_t y, const char *en, uint16_t fg, uint16_t bg)
{
    if (ready) return cjk_text(x, y, lg_tr(&table, en), fg, bg);
    if (wide(en)) return cjk_text(x, y, en, fg, bg) - x;
    gfx_text(x, y, en, fg, bg);
    return gfx_text_width(en);
}
P2_COLD_TEXT uint32_t ui_text_width(const char *en) { return ready ? cjk_width(lg_tr(&table, en)) : wide(en) ? cjk_width(en) : gfx_text_width(en); }
