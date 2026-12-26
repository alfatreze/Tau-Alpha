// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "lang.h"
#include "theme.h"
#include "../platform/mmio.h"
#include "../platform/platform.h"
#include "../platform/linker_syms.h"
#include "../cores/lang_core.h"
#include "../gfx/cjk.h"
#include "../gfx/gfx.h"
#include "../transport/lyrics_load.h"

#define LANG_AT  0xA4580000u                  /* the loaded language file: free PSRAM, not the heap */
#define LANG_CAP 0x20000u
static const char *const code[LANG_N] = { "", "ja", "zh", "fr", "de", "es", "it", "pt", "nl", "sv", "da", "no", "fi" };
static uint8_t want, have, failed, named;
static uint32_t tried;
static uint8_t tries;
static lg_t table;

void ui_lang_set(uint32_t v) { want = (uint8_t)(v < LANG_N ? v : 0u); }
uint32_t ui_lang(void) { return want; }
int ui_lang_cjk(void) { return want == 1u || want == 2u; }
/* only built-in strings are looked up: a tag or a file name that reads like a menu word stays as it is */
P2_COLD_TEXT static const char *tr(const char *s)
{
    const uintptr_t a = (uintptr_t)s;
    const int built_in = (a >= (uintptr_t)&_cold_start && a < (uintptr_t)&_cold_end) || (a >= (uintptr_t)&_rodata_start && a < (uintptr_t)&_rodata_end);
    return built_in ? lg_tr(&table, s) : s;
}
P2_COLD_TEXT void ui_lang_ensure(void)
{
    if (!named) { cjk_init(); named = 1u; }
    if (have == want) return;
    /* not there (or the card not read yet): English; a few more tries, then not until the choice changes */
    if (failed == want && (tries >= 5u || (uint32_t)(cycles() - tried) < 2u * CLK_HZ)) return;
    if (failed != want) tries = 0;
    const uint32_t shown = have;
    gfx_set_tr(0); have = 0;                      /* the buffer is about to be overwritten */
    if (want) {
        uint8_t *const buf = (uint8_t *)(uintptr_t)LANG_AT;
        char name[] = "tau-lang-xx.bin";
        name[9] = code[want][0]; name[10] = code[want][1];
        const uint32_t len = lang_load(name, buf, LANG_CAP);
        if (!len || !lg_open(&table, buf, len) || !cjk_open(buf + table.pack, table.pack_len)) { failed = want; tries++; tried = cycles(); if (shown) th_changed = 1u; return; }
        gfx_set_tr(tr);
    }
    have = want; failed = 0;
    th_changed = 1u;
}
