// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The menu language. English is built in; another one comes from tau-lang-XX.bin in the library folder (tools/gen_strings.py) and anything it lacks shows in English.
 * Built-in strings are translated as they are drawn (gfx/gfx.h gfx_tr), so screens need no calls of their own. */
#ifndef P2_UI_LANG_H
#define P2_UI_LANG_H
#include <stdint.h>
#define LANG_N 13u                                /* 0 English, then ja zh fr de es it pt nl sv da no fi: the order of cores/menupages_core.h mg_lg_opt */
void     ui_lang_set(uint32_t v);
uint32_t ui_lang(void);
int      ui_lang_cjk(void);                       /* Japanese or Chinese: the text is drawn with the language file's own font */
void     ui_lang_ensure(void);                    /* from the main loop: reads the file when the choice changed, and marks the screen for repainting */
#endif
