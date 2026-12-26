// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "grid_view.h"
#include "../gfx/gfx.h"
#include "../cores/trstr_core.h"
#include "../cores/grid_core.h"
#include "theme.h"
#define TG_FN static __attribute__((unused))
#include "../cores/theme_gen_core.h"
#include "themeedit_view.h"
#include "meter.h"
#include "meters_toc.h"
#include "meterlist_thumb.h"
#include "meterlist_view.h"

const tg_theme_t *theme_seed(uint32_t i);          /* theme.c */

#define BG   UI_BG_SCREEN
#define DIM  UI_DIM
#define ACC  UI_ACCENT
#define TILE_X (MG_COLS == 3u ? 14u : 15u)
#define TILE_Y 36u
#define STEP_X (MG_COLS == 3u ? 128u : 124u)
#define PIC_W 114u                                  /* a picture and its one-pixel frame */
#define TH_H 46u
#define TH_STEP 71u
#define MT_H 66u
#define MT_STEP 95u

static void cut(uint32_t x, uint32_t y, const char *s, uint32_t w, uint16_t fg, uint16_t bg)
{
    char b[32]; uint32_t n = 0;
    s = gfx_str(s);
    for (; s[n] && n + 1u < sizeof b; n++) b[n] = s[n];
    b[n] = 0;
    while (n && gfx_text_width(b) > w) b[--n] = 0;
    gfx_text(x, y, b, fg, bg);
}
/* the title line: the page, then the name of the tile under the cursor in full and its place */
static void head(const char *title, const char *name, uint32_t sel, uint32_t n)
{
    char b[48]; uint32_t k = 0;
    for (const char *s = gfx_str(name); *s && k < 30u; s++) b[k++] = *s;
    b[k++] = ' '; b[k++] = ' ';
    const uint32_t v[2] = { sel + 1u, n };
    for (uint32_t i = 0; i < 2u; i++) { if (i) b[k++] = '/'; if (v[i] >= 100u) b[k++] = (char)('0' + v[i] / 100u % 10u);
        if (v[i] >= 10u) b[k++] = (char)('0' + v[i] / 10u % 10u); b[k++] = (char)('0' + v[i] % 10u); }
    b[k] = 0;
    gfx_rect(0, 0, GFX_W, GFX_H, BG);
    gfx_text(20, 6, title, ACC, BG);
    gfx_text(GFX_W - 20u - gfx_text_width(b), 6, b, DIM, BG);
}
/* One tile's ground and name (a glyph writes a 16 px cell: the last one must end inside the tile). Selected = the accent behind both the picture and the name; the one in use has a star. */
static void tile(uint32_t x, uint32_t y, uint32_t h, const char *name, int on, int cur, uint16_t fg)
{
    const uint16_t bg = on ? ACC : BG;
    if (on) ui_round(x - 5u, y - 4u, PIC_W + 10u, h + 22u, 5, bg);
    cut(x + 1u, y + h + 1u, name, cur ? PIC_W - 20u : PIC_W - 6u, on ? UI_ON_ACCENT : fg, bg);
    if (cur) gfx_text(x + PIC_W - 13u, y + h + 1u, "*", on ? UI_ON_ACCENT : ACC, bg);
}
static void hints(const char *a) { gfx_text(20, 322, a, DIM, BG); gfx_text(20, 340, "B BACK  START CLOSE", DIM, BG); }

/* A theme in its own colours: the bars, some text, its first accents, the VU zones and the footer. The seeds as they are (nothing derived): the page draws twelve at a key press. */
static void theme_pic(uint32_t i, uint32_t x, uint32_t y)
{
    static const uint8_t bar[8] = { 9, 15, 23, 12, 26, 19, 11, 17 };
    const uint32_t p = th_pol ? 1u : 0u; const tg_theme_t *const t = theme_seed(i);
    tg_mode_t m; uint32_t na = 1u;
    if (t) { m = t->m[p]; na = t->n_acc; }
    else {                                                       /* a theme file from the card: finished roles and one accent */
        const uint32_t f = i - theme_count() + th_file_n;
        m.bg = theme_file_role(f, p, TR_BG_BOTTOM); m.text = theme_file_role(f, p, TR_TEXT_PRIMARY); m.chrome = theme_file_role(f, p, TR_SURFACE); m.onchrome = m.text;
        m.zone[0] = theme_file_role(f, p, TR_OK); m.zone[1] = theme_file_role(f, p, TR_WARN); m.zone[2] = theme_file_role(f, p, TR_DANGER); m.acc[0] = theme_file_role(f, p, TR_SPLASH_BAR);
    }
    gfx_rect(x, y, PIC_W, TH_H, UI_FAINT);
    gfx_rect(x + 1u, y + 1u, PIC_W - 2u, TH_H - 2u, m.bg);
    gfx_text(x + 62u, y + 2u, "Abc", m.text, m.bg);
    for (uint32_t k = 0; k < 8u; k++) gfx_rect(x + 7u + k * 6u, y + 34u - bar[k], 4, bar[k], m.acc[0]);
    for (uint32_t k = 0; k < na && k < 4u; k++) gfx_rect(x + 62u + k * 12u, y + 19u, 9, 8, m.acc[k]);
    for (uint32_t k = 0; k < 12u; k++) gfx_rect(x + 62u + k * 4u, y + 30u, 3, 4, m.zone[k < 7u ? 0u : k < 10u ? 1u : 2u]);
    gfx_rect(x + 1u, y + 37u, PIC_W - 2u, 8, m.chrome);
    gfx_rect(x + 7u, y + 40u, 44, 2, m.onchrome); gfx_rect(x + 51u, y + 40u, 56, 2, tg_mix(m.chrome, m.onchrome, 40u, 100u));
}
void grid_themes_draw(const char *title, uint32_t top, uint32_t sel, uint32_t n, uint32_t cur)
{
    head(title, theme_name(sel), sel, n);
    for (uint32_t k = 0; k < MG_VIS_TGRID && top + k < n; k++) {
        const uint32_t i = top + k, x = TILE_X + k % MG_COLS * STEP_X, y = TILE_Y + k / MG_COLS * TH_STEP;
        tile(x, y, TH_H, theme_name(i), i == sel, i == cur, UI_WHITE);
        theme_pic(i, x, y);
    }
    hints("A PICK  X ACCENTS  Y LIST");
}
void grid_meters_draw(const char *title, uint32_t top, uint32_t sel, uint32_t n, uint32_t cur)
{
    char nm[24];
    meters_row_name(meters_ui_row(sel), nm, sizeof nm);
    head(title, nm, sel, n);
    for (uint32_t k = 0; k < MG_VIS_MGRID && top + k < n; k++) {
        const uint32_t i = top + k, x = TILE_X + k % MG_COLS * STEP_X, y = TILE_Y + k / MG_COLS * MT_STEP, row = meters_ui_row(i), fl = meters_row_flags(row);
        const int grey = !(fl & MROW_SELECTABLE);
        meters_row_name(row, nm, sizeof nm);
        tile(x, y, MT_H, nm, i == sel, i == cur, grey ? UI_FAINT : UI_WHITE);
        gfx_rect(x, y, PIC_W, MT_H, UI_FAINT); gfx_rect(x + 1u, y + 1u, PIC_W - 2u, MT_H - 2u, BG);
        if (grey) gfx_text(x + (PIC_W - gfx_text_width("N/A")) / 2u, y + 25u, "N/A", DIM, BG);                /* this firmware cannot run it */
        else meter_thumb_draw_big(row, x + 1u, y + 1u);
        if (!grey && (fl & MROW_REFUSED)) gfx_text(x + PIC_W - 12u, y + 4u, "!", UI_RED, BG);                 /* it crashed last time or was refused: picking it tries again */
    }
    const char *const msg = meterlist_msg_text();
    if (msg) { gfx_text(20, 322, msg, ACC, BG); gfx_text(20, 340, "B BACK  START CLOSE", DIM, BG); }
    else hints("A SET  X CONFIGURE  Y LIST");
}
