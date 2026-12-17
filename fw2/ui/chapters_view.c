// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "chapters_view.h"
#include "../gfx/gfx.h"
#include "../transport/browser.h"
#include "theme.h"
#include "views.h"
#include "regions.h"
#include "helios.h"
#include "../cores/view_core.h"
/* The CHAPTERS page: the library list's look (browser_view.c), a title on the left and the chapter's start time on the right. */
#define BG   UI_BG_SCREEN
#define FG   UI_WHITE
#define DIM  UI_DIM
#define ACC  UI_ACCENT
#define ROW_H 30u
#define TOP_Y 34u
#define TIME_W 76u
static uint32_t drawn_gen = 0xFFFFFFFFu;

void chapters_view_enter(void)
{
    gfx_rect(0, 0, GFX_W, GFX_H, BG);
    gfx_text(20, 322, "UP DOWN MOVE  LEFT RIGHT PAGE", DIM, BG);
    gfx_text(20, 340, "A PLAY FROM HERE  B BACK", DIM, BG);
    drawn_gen = 0xFFFFFFFFu;
}
void chapters_view_draw(void)
{
    const chapters_view_t *v = chapters_view();
    if (v->gen == drawn_gen) return;
    drawn_gen = v->gen;
    gfx_rect(0, 4, GFX_W, 24, BG);
    gfx_text(20, 6, "CHAPTERS", ACC, BG);
    char pos[20]; uint32_t n = 0, a = v->count ? v->sel + 1u : 0u, c = v->count; char t[12]; uint32_t k;
    k = 0; do { t[k++] = (char)('0' + a % 10u); a /= 10u; } while (a);
    while (k) pos[n++] = t[--k]; pos[n++] = '/';
    k = 0; do { t[k++] = (char)('0' + c % 10u); c /= 10u; } while (c);
    while (k) pos[n++] = t[--k]; pos[n] = 0;
    gfx_text(GFX_W - 20 - gfx_text_width(pos), 6, pos, DIM, BG);
    for (uint32_t i = 0; i < BROWSER_ROWS; i++) {
        const uint32_t y = TOP_Y + i * ROW_H;
        const int on = i < v->n && v->top + i == v->sel;
        const uint16_t bg = on ? ACC : BG;
        gfx_rect(0, y, GFX_W, ROW_H, bg);
        if (i >= v->n) continue;
        char buf[44], tm[12]; chapters_row(i, buf, sizeof buf, tm); uint32_t m = 0; while (buf[m]) m++;
        while (m && gfx_text_width(buf) > GFX_W - 60u - TIME_W) buf[--m] = 0;
        gfx_text(20, y + 7, buf, on ? UI_ON_ACCENT : FG, bg);
        gfx_text(GFX_W - 20 - gfx_text_width(tm), y + 7, tm, on ? UI_ON_ACCENT : DIM, bg);
    }
}
int chapters_view_input(uint32_t edge)
{
    const int r = chapters_key(edge);
    helios_dirty(R_CHAPTERS);
    return r == 1 ? VW_BACK : r == 2 ? V_NOWPLAYING : VW_STAY;
}
int chapters_view_open_playing(void)
{
    if (!chapters_open(1)) return 0;
    views_switch(V_CHAPTERS);
    return 1;
}
