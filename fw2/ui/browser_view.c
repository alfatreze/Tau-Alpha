// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "browser_view.h"
#include "../gfx/gfx.h"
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
    gfx_text(20, 322, ch == 2 ? "UP DOWN MOVE" : ch == 3 ? "A PLAY  X REMOVE  B BACK" : "UP DOWN MOVE  LEFT RIGHT PAGE  X MENU", DIM, BG);
    gfx_text(20, 340, ch == 2 ? "A CHOOSE  B BACK" : ch == 3 ? "SELECT+UP DOWN SORT  SELECT+X CLEAR" : ch ? "A PLAY  B BACK  L R QUEUE  Y CHAPTERS" : "A OPEN OR PLAY  B BACK  L R QUEUE", DIM, BG);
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
    foot_draw(v->page ? v->page + 1 : ch_hint(v->has_ch, v->n, v->top, v->sel));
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
