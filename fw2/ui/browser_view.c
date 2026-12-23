// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "browser_view.h"
#include "../gfx/gfx.h"
#include "../platform/mmio.h"
#include "../transport/browser.h"
#include "../cores/chapters_core.h"
#include "theme.h"
#define BG   UI_BG_SCREEN
#define FG   UI_WHITE
#define DIM  UI_DIM
#define ACC  UI_ACCENT
#define SELBG UI_ACCENT
#define ROW_H 30u
#define TOP_Y 34u
static uint32_t drawn_gen = 0xFFFFFFFFu;
static int8_t foot_ch = -1;                                   /* the footer as drawn: 0/1 a list without/with "Y CHAPTERS", 2 the menu, 3 the queue, -1 not drawn */
static void foot_draw(int ch)
{
    if (foot_ch == ch) return;
    foot_ch = (int8_t)ch;
    gfx_rect(0, 322, GFX_W, 36, BG);
    gfx_text(20, 322, ch == 4 ? "UP DOWN MOVE" : ch == 5 ? "" : ch == 2 ? "UP DOWN MOVE" : ch == 3 ? "A PLAY  X REMOVE  Y SAVE  B BACK" : "UP DOWN MOVE  LEFT RIGHT PAGE  X MENU", DIM, BG);
    gfx_text(20, 340, ch == 4 ? "A ADD HERE  B BACK" : ch == 5 ? "" : ch == 2 ? "A CHOOSE  B BACK" :
                           ch == 3 ? "SELECT+UP DOWN SORT  SELECT+X CLEAR" : ch ? "A PLAY  B BACK  L R QUEUE  Y CHAPTERS" : "A OPEN OR PLAY  B BACK  L R QUEUE", DIM, BG);
}

/* The two name keyboards (page 3). The grid is 10 x 4 cells, the T9 keypad 3 x 4; a pending T9 character is shown among its key's characters in a strip that goes when it is applied. */
P2_COLD_TEXT static void key_cell(uint32_t x, uint32_t y, uint32_t w, uint32_t h, const char *s, int on)
{
    gfx_rect(x + 1u, y + 1u, w - 2u, h - 2u, on ? SELBG : BG);
    gfx_text(x + (w - gfx_text_width(s)) / 2u, y + (h - 16u) / 2u, s, on ? UI_ON_ACCENT : FG, on ? SELBG : BG);
}
P2_COLD_TEXT void keyboard_draw_kb(const kb_t *k, const char *head, const char *hint, int clear)
{
    static const char *const t9[12] = { "1 .-'&", "2 abc", "3 def", "4 ghi", "5 jkl", "6 mno", "7 pqrs", "8 tuv", "9 wxyz", "Aa", "0 space", "delete" };
    static const char *const cases[3] = { "Abc", "ABC", "abc" };
    if (clear) gfx_rect(0, 0, GFX_W, GFX_H, BG);
    gfx_rect(0, 0, GFX_W, 32, BG); gfx_rect(0, 70, GFX_W, 32, BG);
    gfx_text(20, 6, head, ACC, BG);
    gfx_text(GFX_W - 20 - gfx_text_width(cases[k->shift % 3u]), 6, cases[k->shift % 3u], DIM, BG);
    char line[KB_MAX + 2u]; uint32_t n = 0; for (; k->text[n]; n++) line[n] = k->text[n]; line[n] = 0;
    const char *show = line; while (*show && gfx_text_width(show) > GFX_W - 60u) show++;              /* a long name: its end */
    gfx_rect(16, 34, GFX_W - 32, 30, UI_FAINT); gfx_rect(18, 36, GFX_W - 36, 26, BG);
    if (n) gfx_text(24, 41, show, FG, BG); else gfx_text(24, 41, hint, DIM, BG);
    gfx_text(24 + (n ? gfx_text_width(show) : 0u), 41, "_", ACC, BG);
    if (k->layout == KB_T9) {
        if (k->pend && k->len) {                                            /* the pending key's characters, the current one marked */
            const char *s = kb_t9[k->sel];
            for (uint32_t i = 0, x = 24; s[i]; i++, x += 26) { char c[2] = { kb_case(k, s[i], k->len - 1u), 0 }; if (c[0] == ' ') c[0] = '_'; key_cell(x, 72, 26, 28, c, i == k->pend_i); }
        }
        for (uint32_t i = 0; i < KB_T9_W * KB_T9_H; i++) key_cell(20 + (i % KB_T9_W) * 120u, 108 + (i / KB_T9_W) * 50u, 120, 50, t9[i], i == k->sel);
    } else {
        for (uint32_t i = 0; i < KB_GRID_W * KB_GRID_H; i++) {
            char c[2] = { kb_case(k, kb_grid[i / KB_GRID_W][i % KB_GRID_W], k->len), 0 };
            key_cell(10 + (i % KB_GRID_W) * 38u, 108 + (i / KB_GRID_W) * 44u, 38, 44, c, i == k->sel);
        }
    }
    gfx_text(20, 322, k->layout == KB_T9 ? "A PRESS  B DELETE  X SPACE  Y CASE" : "A TYPE  B DELETE  X SPACE  Y CASE", DIM, BG);
    gfx_text(20, 340, k->layout == KB_T9 ? "SELECT KEYBOARD  R1 DONE" : "SELECT T9 PAD  R1 DONE", DIM, BG);
}

P2_COLD_TEXT static void keyboard_draw(const browser_view_t *v)
{
    const int8_t mark = (int8_t)(-2 - (int)v->kb->layout);              /* clear only on arrival and on a layout change */
    keyboard_draw_kb(v->kb, v->head, v->rows[0], foot_ch != mark);
    foot_ch = mark;
}

void browser_view_enter(void)
{
    gfx_rect(0, 0, GFX_W, GFX_H, BG);
    foot_ch = -1;                                             /* the footer is drawn with the first list */
    drawn_gen = 0xFFFFFFFFu;
}
void browser_view_draw(void)
{
    const browser_view_t *v = browser_view();
    if (v->gen == drawn_gen) return;
    drawn_gen = v->gen;
    if (v->page == 3u) { keyboard_draw(v); return; }
    if (foot_ch < 0) gfx_rect(0, 0, GFX_W, GFX_H, BG);                  /* first draw, or back from the keyboard */
    foot_draw(v->page == 4u ? 4 : v->page == 5u ? 5 : v->page ? v->page + 1 : ch_hint(v->has_ch, v->n, v->top, v->sel));
    gfx_rect(0, 4, GFX_W, 24, BG);
    gfx_text(20, 6, v->head, ACC, BG);
    char pos[20]; uint32_t n = 0, a = v->count && v->sel < v->count ? v->sel + 1u : 0u, c = v->count; char t[12]; uint32_t k;
    k = 0; do { t[k++] = (char)('0' + a % 10u); a /= 10u; } while (a);
    while (k) pos[n++] = t[--k]; pos[n++] = '/';
    k = 0; do { t[k++] = (char)('0' + c % 10u); c /= 10u; } while (c);
    while (k) pos[n++] = t[--k]; pos[n] = 0;
    gfx_text(GFX_W - 20 - gfx_text_width(pos), 6, pos, DIM, BG);
    for (uint32_t i = 0; i < BROWSER_ROWS; i++) {
        uint32_t y = TOP_Y + i * ROW_H;
        int on = i < v->n && v->top + i == v->sel;
        gfx_rect(0, y, GFX_W, ROW_H, on ? SELBG : BG);
        if (i >= v->n) continue;
        char buf[44]; uint32_t m = 0; for (; v->rows[i][m] && m + 1u < sizeof buf; m++) buf[m] = v->rows[i][m]; buf[m] = 0;
        while (m && gfx_text_width(buf) > GFX_W - 60u - (v->has_ch[i] ? 30u : 0u) - (v->is_fav[i] ? 18u : 0u)) buf[--m] = 0;
        gfx_text(20, y + 7, buf, on ? UI_ON_ACCENT : FG, on ? SELBG : BG);
        if (v->has_ch[i]) gfx_text(GFX_W - 20 - gfx_text_width("CH"), y + 7, "CH", on ? UI_ON_ACCENT : DIM, on ? SELBG : BG);          /* the track has chapters: Y opens them */
        if (v->is_fav[i]) gfx_text(GFX_W - 34 - (v->has_ch[i] ? gfx_text_width("CH") + 6u : 0u), y + 7, "\x80", on ? UI_ON_ACCENT : ACC, on ? SELBG : BG);    /* a favorite: the star */
    }
    if (!v->count && !v->page) gfx_text(20, TOP_Y + 7u, "NOTHING HERE YET", DIM, BG);
}
