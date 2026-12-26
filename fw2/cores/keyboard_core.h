// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/keyboard_core.h -- typing a name with the D-pad, two layouts over one text: a QWERTY grid (one press, one character) and a T9 keypad (presses on a key cycle
 * its characters; the pending one is applied after KB_APPLY_MS or when the cursor leaves). Pure: no drawing, no registers. Host-tested (sim/test_p2_keyboard.py). */
#ifndef KEYBOARD_CORE_H
#define KEYBOARD_CORE_H
#include <stdint.h>
#define KB_MAX 31u                     /* characters of a playlist name */
#define KB_APPLY_MS 900u
#define KB_GRID_W 10u
#define KB_GRID_H 4u
#define KB_T9_W 3u
#define KB_T9_H 4u
enum { KB_GRID = 0, KB_T9 = 1 };
enum { KB_AUTO = 0, KB_UPPER, KB_LOWER };                  /* case: capital at the start of a word, all capitals, all small */
enum { KBK_UP, KBK_DOWN, KBK_LEFT, KBK_RIGHT, KBK_PRESS, KBK_DEL, KBK_SPACE, KBK_CASE, KBK_LAYOUT, KBK_DONE };
enum { KBR_NONE = 0, KBR_CHANGED, KBR_DONE, KBR_CANCEL };
enum { KB_T9_CASE = 9, KB_T9_SPACE = 10, KB_T9_DEL = 11 };  /* the T9 bottom row (keys 0..8 are "1".."9") */
static const char kb_grid[KB_GRID_H][KB_GRID_W + 1u] = { "1234567890", "qwertyuiop", "asdfghjkl-", "zxcvbnm'&." };
static const char *const kb_t9[12] = { ".-'&!()1", "abc2", "def3", "ghi4", "jkl5", "mno6", "pqrs7", "tuv8", "wxyz9", "", " 0", "" };
typedef struct {
    char text[KB_MAX + 1u];
    uint8_t len, layout, shift, sel;   /* sel: the key under the cursor, row * width + column */
    uint8_t pend, pend_i;              /* T9: the last character is still cycling; its index on the key */
    uint32_t pend_ms;
} kb_t;
static inline void kb_open(kb_t *k, const char *text, uint32_t layout)
{
    uint32_t n = 0; for (; text && text[n] && n < KB_MAX; n++) k->text[n] = text[n];
    k->text[n] = 0; k->len = (uint8_t)n; k->layout = (uint8_t)(layout & 1u); k->shift = KB_AUTO; k->sel = 0; k->pend = 0; k->pend_i = 0; k->pend_ms = 0;
}
/* the character `c` in the case that applies at text position `at` */
static inline char kb_case(const kb_t *k, char c, uint32_t at)
{
    const int cap = k->shift == KB_UPPER || (k->shift == KB_AUTO && (at == 0u || k->text[at - 1u] == ' '));
    return (char)(c >= 'a' && c <= 'z' && cap ? c - 32 : c);
}
static inline int kb_append(kb_t *k, char c)
{
    if (k->len >= KB_MAX) return 0;
    k->text[k->len] = kb_case(k, c, k->len); k->text[++k->len] = 0;
    return 1;
}
/* 1 = a pending character was applied by time (the strip goes away) */
static inline int kb_tick(kb_t *k, uint32_t now_ms)
{
    if (!k->pend || (uint32_t)(now_ms - k->pend_ms) < KB_APPLY_MS) return 0;
    k->pend = 0;
    return 1;
}
static inline int kb_key(kb_t *k, int key, uint32_t now_ms)
{
    const uint32_t w = k->layout == KB_T9 ? KB_T9_W : KB_GRID_W, h = k->layout == KB_T9 ? KB_T9_H : KB_GRID_H;
    uint32_t x = k->sel % w, y = k->sel / w;
    kb_tick(k, now_ms);
    if (key == KBK_UP || key == KBK_DOWN || key == KBK_LEFT || key == KBK_RIGHT) {
        if (key == KBK_UP) y = (y + h - 1u) % h; else if (key == KBK_DOWN) y = (y + 1u) % h; else if (key == KBK_LEFT) x = (x + w - 1u) % w; else x = (x + 1u) % w;
        k->sel = (uint8_t)(y * w + x); k->pend = 0;
        return KBR_CHANGED;
    }
    if (key == KBK_PRESS && k->layout == KB_T9 && k->sel == KB_T9_CASE) key = KBK_CASE;
    else if (key == KBK_PRESS && k->layout == KB_T9 && k->sel == KB_T9_DEL) key = KBK_DEL;
    if (key == KBK_PRESS && k->layout == KB_GRID) return kb_append(k, kb_grid[y][x]) ? KBR_CHANGED : KBR_NONE;
    if (key == KBK_PRESS) {
        const char *s = kb_t9[k->sel];
        uint32_t n = 0; while (s[n]) n++;
        if (k->pend) {                                                 /* the same key again (a move applies first): the next of its characters */
            k->pend_i = (uint8_t)((k->pend_i + 1u) % n);
            k->text[k->len - 1u] = kb_case(k, s[k->pend_i], k->len - 1u);
        } else {
            if (!kb_append(k, s[0])) return KBR_NONE;
            k->pend = 1; k->pend_i = 0;
        }
        k->pend_ms = now_ms;
        return KBR_CHANGED;
    }
    k->pend = 0;
    if (key == KBK_SPACE) return kb_append(k, ' ') ? KBR_CHANGED : KBR_NONE;
    if (key == KBK_DEL) { if (!k->len) return KBR_CANCEL; k->text[--k->len] = 0; return KBR_CHANGED; }
    if (key == KBK_CASE) { k->shift = (uint8_t)((k->shift + 1u) % 3u); return KBR_CHANGED; }
    if (key == KBK_LAYOUT) { k->layout ^= 1u; k->sel = 0; return KBR_CHANGED; }
    if (key == KBK_DONE) {
        while (k->len && k->text[k->len - 1u] == ' ') k->text[--k->len] = 0;
        return k->len ? KBR_DONE : KBR_NONE;                           /* a name needs a character */
    }
    return KBR_NONE;
}
#endif
