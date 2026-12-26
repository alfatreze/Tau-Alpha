// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "browser_view.h"
#include "../gfx/gfx.h"
#include "../platform/mmio.h"
#include "../transport/browser.h"
#include "../cores/chapters_core.h"
#include "../cores/browse_core.h"
#include "../art/art.h"
#include "nowplaying.h"
#include "themeedit_view.h"
#include "theme.h"
#define BG   UI_BG_SCREEN
#define FG   UI_WHITE
#define DIM  UI_DIM
#define ACC  UI_ACCENT
#define SELBG UI_ACCENT
static uint32_t drawn_gen = 0xFFFFFFFFu;
static int8_t foot_ch = -1;                                   /* the footer as drawn (FT_*), -1 not drawn */
enum { FT_OPEN = 0, FT_OPENX, FT_PLAY, FT_CH, FT_MENU, FT_QUEUE, FT_PICK, FT_NONE };
static void foot_draw(int ft)
{
    static const char *const hint[8] = { "A OPEN  B BACK  L R QUEUE", "A OPEN  B BACK  X MENU  L R QUEUE", "A PLAY  B BACK  X MENU  L R QUEUE", "A PLAY  B BACK  X MENU  Y CHAPTERS",
                                         "A CHOOSE  B BACK", "SELECT+UP DOWN SORT  SELECT+X CLEAR", "A ADD HERE  B BACK", "" };
    if (foot_ch == ft) return;
    foot_ch = (int8_t)ft;
    gfx_rect(0, ft == FT_QUEUE ? 322u : 338u, GFX_W, ft == FT_QUEUE ? 36u : 20u, BG);
    if (ft == FT_QUEUE) gfx_text(20, 322, "A PLAY  X REMOVE  Y SAVE  B BACK", DIM, BG);
    gfx_text(20, 340, hint[ft], DIM, BG);
}
static int foot_of(const browser_view_t *v)
{
    if (v->page) return v->page == 4u ? FT_PICK : v->page == 5u ? FT_NONE : v->page == 1u ? FT_MENU : FT_QUEUE;
    if (v->level == BK_HOME || v->level == BK_ARTISTS || !v->n) return FT_OPEN;
    if (!v->is_track[0]) return FT_OPENX;
    return ch_hint(v->has_ch, v->n, v->top, v->sel) ? FT_CH : FT_PLAY;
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
    if (n) gfx_text(24, 41, show, FG, BG); else gfx_text(34, 41, hint, DIM, BG);                    /* the automatic name, after the cursor (its cell covers what is under it) */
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
/* Home's items: 18 x 18, one bit a pixel, the most significant of 18 bits leftmost,
 * by item number (cores/browse_core.h): artists, albums, tracks, shuffle, playlists, favorites, most played, recent */
#define IC_N 18u
static const uint32_t home_icon[8][IC_N] = {
    { 0x00000, 0x00780, 0x00FC0, 0x01FE0, 0x01FE0, 0x01FE0, 0x01FE0, 0x00FC0, 0x00780, 0x00000, 0x00FC0, 0x01FE0, 0x03FF0, 0x07FF8, 0x0FFFC, 0x0FFFC, 0x0FFFC, 0x1FFFE },
    { 0x00000, 0x00FC0, 0x03FF0, 0x07FF8, 0x0FFFC, 0x0FFFC, 0x1FFFE, 0x1F87E, 0x1FB7E, 0x1FB7E, 0x1F87E, 0x1FCFE, 0x0FFFC, 0x0FFFC, 0x07FF8, 0x03FF0, 0x00FC0, 0x00000 },
    { 0x00000, 0x00FF8, 0x00FF8, 0x00FF8, 0x00C18, 0x00C18, 0x00C18, 0x00C18, 0x00C18, 0x00CF8, 0x00DF8, 0x0FDF8, 0x1FDF8, 0x1FCF0, 0x1FC00, 0x1F800, 0x0F000, 0x00000 },
    { 0x00000, 0x00010, 0x00018, 0x1E0FC, 0x1F1FE, 0x01B98, 0x00E18, 0x00E00, 0x00400, 0x00400, 0x00E00, 0x00E18, 0x01B1C, 0x1F1FE, 0x1E0FC, 0x00018, 0x00010, 0x00000 },
    { 0x00000, 0x00000, 0x00000, 0x18FFE, 0x18FFE, 0x00000, 0x00000, 0x00000, 0x18FFE, 0x18FFE, 0x00000, 0x00000, 0x00000, 0x18FFE, 0x18FFE, 0x00000, 0x00000, 0x00000 },
    { 0x00000, 0x00000, 0x00300, 0x00300, 0x00300, 0x00780, 0x00780, 0x0FFFC, 0x07FF8, 0x03FF0, 0x01FE0, 0x01FE0, 0x01FE0, 0x01FE0, 0x03870, 0x03030, 0x00000, 0x00000 },
    { 0x00000, 0x0003C, 0x0003C, 0x0003C, 0x0003C, 0x007BC, 0x007BC, 0x007BC, 0x007BC, 0x0F7BC, 0x0F7BC, 0x0F7BC, 0x0F7BC, 0x0F7BC, 0x0F7BC, 0x0F7BC, 0x0F7BC, 0x00000 },
    { 0x00000, 0x00FC0, 0x03FF0, 0x07878, 0x0E01C, 0x0C30C, 0x1C30E, 0x18306, 0x183E6, 0x183E6, 0x18006, 0x1C00E, 0x0C00C, 0x0E01C, 0x07038, 0x03FF0, 0x00FC0, 0x00000 },
};
static void icon18(uint32_t k, uint32_t x, uint32_t y, uint16_t c)
{
    for (uint32_t j = 0; j < IC_N; j++) {
        const uint32_t m = home_icon[k][j]; uint32_t i = 0;
        while (i < IC_N) {
            if (!(m >> (IC_N - 1u - i) & 1u)) { i++; continue; }
            uint32_t e = i; while (e < IC_N && (m >> (IC_N - 1u - e) & 1u)) e++;
            gfx_rect(x + i, y + j, e - i, 1u, c); i = e;
        }
    }
}
static void playing_mark(uint32_t x, uint32_t y, uint16_t c) { gfx_rect(x, y + 5u, 3, 9, c); gfx_rect(x + 4u, y, 3, 14, c); gfx_rect(x + 8u, y + 8u, 3, 6, c); }       /* three little bars, 11 x 14 */
/* `s` cut to w pixels */
static void text_cut(uint32_t x, uint32_t y, const char *s, uint32_t w, uint16_t fg, uint16_t bg)
{
    char buf[44]; uint32_t m = 0;
    for (s = gfx_str(s); s[m] && m + 1u < sizeof buf; m++) buf[m] = s[m];
    buf[m] = 0;
    for (int cut = s[m] != 0; m > 2u && (cut || gfx_text_width(buf) > w); ) {      /* too long: ".." at the end, no space before it */
        cut = 0; buf[--m] = 0; buf[m - 1u] = buf[m - 2u] = '.';
        if (m > 2u && buf[m - 3u] == ' ') cut = 1;
    }
    gfx_text(x, y, buf, fg, bg);
}
static void text_right(uint32_t x, uint32_t y, const char *s, uint16_t fg, uint16_t bg) { gfx_text(x - gfx_text_width(s), y, s, fg, bg); }
static uint32_t fraction(char *o, uint32_t a, uint32_t c)              /* "4/12" */
{
    char t[12]; uint32_t n = 0, k = 0;
    do { t[k++] = (char)('0' + a % 10u); a /= 10u; } while (a);
    while (k) o[n++] = t[--k]; o[n++] = '/';
    do { t[k++] = (char)('0' + c % 10u); c /= 10u; } while (c);
    while (k) o[n++] = t[--k]; o[n] = 0;
    return n;
}
static void small_cover(uint32_t x, uint32_t y, int have)
{
    if (have) { art_tiny_draw(x, y); return; }
    gfx_rect(x, y, ART_TINY, ART_TINY, UI_TRACK); icon18(2, x + (ART_TINY - IC_N) / 2u, y + (ART_TINY - IC_N) / 2u, DIM);          /* no cover: the note */
}
/* Home: the NOW PLAYING row, then the listener's lists, the collection and SHUFFLE ALL, a thin line between the groups. Every item fits, so it never scrolls. */
#define CARD_Y 32u
#define CARD_H 54u
#define HOME_ROW 28u
static void home_draw(const browser_view_t *v)
{
    char r[24]; uint32_t y = 36u, last = 0;
    gfx_rect(0, CARD_Y - 1u, GFX_W, 340u - CARD_Y, BG);
    for (uint32_t i = 0; i < v->n; i++) {
        const uint32_t it = browser_item(i); const int on = v->top + i == v->sel;
        const uint16_t fg = on ? UI_ON_ACCENT : FG, dim = on ? UI_ON_ACCENT : DIM, acc = on ? UI_ON_ACCENT : ACC;
        if (it == BR_ITEM_NOW) {
            const uint16_t bg = on ? SELBG : UI_PANEL; browser_now_t w; int loaded;
            browser_now(&w);
            ui_round(12, CARD_Y, GFX_W - 24u, CARD_H, 5, bg);
            small_cover(20, CARD_Y + 6u, nowplaying_cover_small(&loaded));
            if (w.running) playing_mark(74, CARD_Y + 8u, acc);
            gfx_text(w.running ? 92u : 74u, CARD_Y + 8u, w.running ? "NOW PLAYING" : "PAUSED", acc, bg);
            if (w.pos) { fraction(r, w.pos, w.n); text_right(GFX_W - 23u, CARD_Y + 8u, r, dim, bg); }
            text_cut(74, CARD_Y + 29u, w.name, GFX_W - 97u, fg, bg);
            y = 92u; continue;
        }
        const uint32_t grp = it == 3u ? 3u : it < 3u ? 2u : 1u;
        if (last && grp != last) { gfx_rect(20, y + 3u, GFX_W - 40u, 1, UI_FAINT); y += 8u; }
        last = grp;
        const uint16_t bg = on ? SELBG : BG;
        if (on) gfx_rect(0, y, GFX_W, HOME_ROW, bg);
        icon18(it & 7u, 22, y + 5u, acc);
        (void)browser_right(i, r);
        gfx_text(52, y + 6u, v->rows[i], fg, bg);
        if (r[0]) text_right(GFX_W - 20u, y + 6u, r, dim, bg);
        y += HOME_ROW;
    }
}
void browser_view_draw(void)
{
    const browser_view_t *v = browser_view();
    static uint8_t was;                                                 /* the layout on screen: 0 rows, 1 Home, 2 an album, 3 the queue (its footer has two lines) */
    const int list = v->page == 0u;
    /* a new track's cover: draw again */
    if (list && v->level == BK_HOME && v->n && browser_item(0) == BR_ITEM_NOW) { int loaded; (void)nowplaying_cover_small(&loaded); if (loaded) drawn_gen = v->gen - 1u; }
    if (v->gen == drawn_gen) return;
    drawn_gen = v->gen;
    if (v->page == 3u) { keyboard_draw(v); return; }
    const uint8_t lay = list && v->level == BK_HOME && v->count ? 1u : list && v->level == BK_TRACKS_OF ? 2u : v->page == 2u ? 3u : 0u;
    if (foot_ch < 0 || lay != was) { gfx_rect(0, 0, GFX_W, GFX_H, BG); foot_ch = -1; }                  /* first draw, back from the keyboard, or another layout */
    was = lay;
    foot_draw(foot_of(v));
    gfx_rect(0, 4, GFX_W, 24, BG);
    text_cut(20, 6, v->head, GFX_W - 120u, ACC, BG);
    char t[24];
    if (lay == 1u) {                                                    /* Home: where the queue is, and how much waits in it */
        const uint32_t q = browser_queued(); uint32_t n = 0;
        char u[40]; for (const char *s = "L R  "; *s; ) u[n++] = *s++;
        for (const char *s = gfx_str("UP NEXT"); *s && n < 32u; ) u[n++] = *s++;
        if (q) { u[n++] = ' '; char d[4]; uint32_t k = 0, c = q > 999u ? 999u : q; do { d[k++] = (char)('0' + c % 10u); c /= 10u; } while (c); while (k) u[n++] = d[--k]; }
        u[n] = 0;
        text_right(GFX_W - 20u, 6, u, DIM, BG);
        home_draw(v); return;
    }
    fraction(t, v->count && v->sel < v->count ? v->sel + 1u : 0u, v->count);
    text_right(GFX_W - 20u, 6, t, DIM, BG);
    uint32_t top = 34u, h = lay == 3u ? 30u : 33u;
    if (lay == 2u) {                                                    /* an album: its artist and facts, its cover when it is the one playing */
        char artist[44], facts[48]; int loaded;
        gfx_rect(0, 30, GFX_W, 53, BG);
        const int mine = browser_album(artist, sizeof artist, facts) && nowplaying_cover_small(&loaded);
        const uint32_t x = mine ? 74u : 20u;
        if (mine) art_tiny_draw(20, 32);
        text_cut(x, 34, artist, GFX_W - 20u - x, FG, BG); text_cut(x, 55, facts, GFX_W - 20u - x, DIM, BG);
        gfx_rect(20, 79, GFX_W - 40u, 1, UI_FAINT);
        top = 83u; h = 28u;
    }
    for (uint32_t i = 0; i < BROWSER_ROWS; i++) {
        const uint32_t y = top + i * h, ty = y + (h - 16u) / 2u;
        const int on = i < v->n && v->top + i == v->sel;
        const uint16_t bg = on ? SELBG : BG, dim = on ? UI_ON_ACCENT : DIM;
        gfx_rect(0, y, GFX_W, h, bg);
        if (i >= v->n) continue;
        char r[12]; r[0] = 0;
        const int play = list && browser_right(i, r);
        uint32_t x = 20u, e = GFX_W - 20u;
        if (lay == 2u) {                                                /* the place in the album, or the bars on the track that plays */
            x = 52u;
            if (!play) { char d[8]; uint32_t k = 0, n = v->top + i + 1u; d[7] = 0; do { d[6u - k++] = (char)('0' + n % 10u); n /= 10u; } while (n && k < 6u); text_right(42, ty, d + 7u - k, dim, bg); }
        }
        if (play) { playing_mark(lay == 2u ? 30u : 20u, ty, on ? UI_ON_ACCENT : ACC); if (lay != 2u) x = 38u; }
        if (r[0]) { e -= gfx_text_width(r); gfx_text(e, ty, r, dim, bg); e -= 10u; }
        if (v->has_ch[i]) { e -= gfx_text_width("CH"); gfx_text(e, ty, "CH", dim, bg); e -= 6u; }                    /* the track has chapters: Y opens them */
        if (v->is_fav[i]) { e -= 14u; gfx_text(e, ty, "\x80", on ? UI_ON_ACCENT : ACC, bg); e -= 4u; }              /* a favorite: the star */
        text_cut(x, ty, v->rows[i], e - x, on ? UI_ON_ACCENT : play ? ACC : FG, bg);
    }
    if (!v->count && list) gfx_text(20, top + (h - 16u) / 2u, v->level == BK_ULIST ? "TO ADD: X ON A TRACK" : "NOTHING HERE YET", DIM, BG);
}
