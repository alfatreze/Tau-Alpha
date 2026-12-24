// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The menu language. English is built in; another language comes from tau-lang-XX.bin in the library folder (tools/gen_strings.py) and anything missing shows in English. */
#ifndef P2_UI_LANG_H
#define P2_UI_LANG_H
#include <stdint.h>
void     ui_lang_set(uint32_t v);                 /* 0 English, 1 Japanese, 2 Chinese */
uint32_t ui_lang(void);
void     ui_lang_ensure(void);                    /* call before drawing translated text: reads the file the first time */
uint32_t ui_text(uint32_t x, uint32_t y, const char *en, uint16_t fg, uint16_t bg);
uint32_t ui_text_width(const char *en);
#endif
