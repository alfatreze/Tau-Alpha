// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "themeedit_view.h"
#include "../platform/mmio.h"
#include "theme.h"
#include "views.h"
#include "regions.h"
#include "helios.h"
#include "browser_view.h"
#include "settings_view.h"
#include "../cores/keyboard_core.h"
#define TG_FN static __attribute__((unused)) P2_COLD_TEXT
#define TM_FN static __attribute__((unused)) P2_COLD_TEXT
#include "../cores/thememaker_core.h"
tm_set_t *theme_user_set(void);                       /* ui/theme.c */
const tg_theme_t *theme_seed(uint32_t i);
#include "../cores/view_core.h"
#include "../gfx/gfx.h"

#define BG   UI_BG_SCREEN
#define BG_RAW UI_BG_SCREEN
#define FG   ink(UI_WHITE, BG)
#define DIM  ink(UI_DIM, BG)
#define ACC  ink(UI_ACCENT, BG)
#define TOP_Y 34u
#define ROW_H 21u

enum { PG_LIST, PG_EDIT, PG_PICK, PG_NAME };
enum { R_NAME, R_MODE, R_BG, R_TEXT, R_CHROME, R_ONCHROME, R_ACCENT, R_OK, R_WARN, R_DANGER, R_ART, R_DELETE, ROWS };
static const char *const row_name[ROWS] = { "NAME", "MODE", "BACKGROUND", "TEXT", "FOOTER", "FOOTER TEXT", "ACCENTS",
                                            "METER LOW", "METER MIDDLE", "METER HIGH", "RECOLOR COVERS", "DELETE THEME" };
static const uint8_t row_colour[ROWS] = { 255, 255, TM_BG, TM_TEXT, TM_CHROME, TM_ONCHROME, TM_ACC, TM_ZONE_OK, TM_ZONE_WARN, TM_ZONE_DANGER, 255, 255 };
#define CELL_W 30u
#define CELL_H 26u
#define GRID_X 20u
#define GRID_Y 36u
#define STRIP_H 36u

static struct {
    uint8_t page, sel, slot, row, which, armed, dirty, layout, full;
    uint8_t col, line, refine;
    uint8_t shown_layout;
    uint32_t cells_of;                /* which grid `cells` holds: working 108 colours out on every key press is too slow from the cold code */
    uint16_t cells[TM_COLS * TM_ROWS];
    uint16_t shown_bg;                /* the background on screen: a new one clears it */
    uint8_t plus, adding;             /* the accent strip's cursor is on "+"; the picker is choosing a new accent */
    int8_t ds;                       /* REFINE: the hue step */
    uint16_t before, at;             /* the colour when the picker opened, and the cell REFINE started from */
    tm_lch_t lch;
    const char *note;
    kb_t kb;
} ed;

/* the colours are drawn as picked, so the editor keeps its own labels visible: a colour that all but vanishes on its ground is swapped for black or white here */
P2_COLD_TEXT static uint16_t ink(uint16_t c, uint16_t on) { return tg_contrast10(c, on) >= 180u ? c : tg_fit(c, on, 45u); }
P2_COLD_TEXT static uint32_t put_num(char *o, uint32_t v)
{
    char d[6]; uint32_t k = 0, n = 0;
    do { d[k++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    while (k) o[n++] = d[--k];
    o[n] = 0;
    return n;
}
P2_COLD_TEXT static tg_theme_t *cur(void) { tm_set_t *s = theme_user_set(); return s && ed.slot < s->n ? &s->t[ed.slot] : 0; }
/* the theme on screen is the one being edited */
P2_COLD_TEXT static void show(uint32_t slot, uint32_t acc)
{
    theme_set(theme_user_first() + slot, th_pol, acc);
    theme_reapply();
}
P2_COLD_TEXT static void changed(void) { ed.dirty = 1u; theme_reapply(); }
P2_COLD_TEXT static void save(void)
{
    if (!ed.dirty) return;
    ed.dirty = 0u;
    if (!theme_user_save()) ed.note = "COULD NOT SAVE";
}

P2_COLD_TEXT static void footer(const char *hint)          /* the hints sit on the theme's own footer, with its lit and unlit colours beside them */
{
    gfx_rect(0, 332, GFX_W, 28, UI_CHROME);
    gfx_text(12, 338, hint, ink(UI_ON_CHROME, UI_CHROME), UI_CHROME);
    gfx_rect(GFX_W - 48, 340, 12, 12, UI_ON_CHROME_DIM);          /* an unlit and a lit footer icon */
    gfx_rect(GFX_W - 24, 340, 12, 12, UI_CHROME_ACTIVE);
}
/* a rounded rectangle from a few fills: the corner rows step in; `r` is 2..5 */
P2_COLD_TEXT static void round_rect(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t r, uint16_t c)
{
    static const uint8_t step[6][5] = { { 0 }, { 0 }, { 2, 1 }, { 3, 1, 1 }, { 4, 2, 1, 1 }, { 5, 3, 2, 1, 1 } };
    for (uint32_t i = 0; i < r; i++) {
        gfx_rect(x + step[r][i], y + i, w - 2u * step[r][i], 1, c);
        gfx_rect(x + step[r][i], y + h - 1u - i, w - 2u * step[r][i], 1, c);
    }
    gfx_rect(x, y + r, w, h - 2u * r, c);
}
P2_COLD_TEXT void ui_round(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t r, uint16_t c) { round_rect(x, y, w, h, r, c); }
/* a colour chip: one that all but matches its ground gets a thin rim, or it could not be seen at all */
P2_COLD_TEXT void ui_chip(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t r, uint16_t c, uint16_t on)
{
    if (tg_contrast10(c, on) < 150u) { round_rect(x, y, w, h, r, UI_FAINT); round_rect(x + 1u, y + 1u, w - 2u, h - 2u, r - 1u, c); }
    else round_rect(x, y, w, h, r, c);
}
P2_COLD_TEXT static void line(uint32_t y, const char *s, const char *value, int on)
{
    const uint16_t bg = on ? ACC : BG;
    gfx_rect(8, y, GFX_W - 16, ROW_H, BG);
    if (on) round_rect(8, y, GFX_W - 16, ROW_H, 5, bg);
    gfx_text(20, y + 3, s, on ? UI_ON_ACCENT : FG, bg);
    if (value) gfx_text(GFX_W - 20 - gfx_text_width(value), y + 3, value, on ? UI_ON_ACCENT : DIM, bg);
}
P2_COLD_TEXT static void swatch(uint32_t y, uint16_t c, uint16_t on)
{
    ui_chip(GFX_W - 58, y + 2, 38, ROW_H - 4, 5, c, on);
}
P2_COLD_TEXT static void head(const char *title)
{
    gfx_rect(0, 0, GFX_W, TOP_Y, BG);
    gfx_text(20, 8, title, ACC, BG);
    if (ed.note) gfx_text(GFX_W - 20 - gfx_text_width(ed.note), 8, ed.note, UI_RED, BG);
}
P2_COLD_TEXT static void draw_list(void)
{
    const tm_set_t *s = theme_user_set();
    head("MY THEMES");
    if (!s) { gfx_text(20, 60, "NOT AVAILABLE ON THIS CORE", DIM, BG); footer("B BACK"); return; }
    line(TOP_Y, "NEW FROM THE CURRENT THEME", 0, ed.sel == 0u);
    for (uint32_t i = 0; i < s->n; i++) line(TOP_Y + (i + 1u) * ROW_H, s->t[i].name, 0, ed.sel == i + 1u);
    footer(ed.sel ? "A EDIT  B BACK" : "A NEW  B BACK");
}
/* every accent of the current mode side by side, "+" after the last; the frame is the cursor */
P2_COLD_TEXT static void draw_strip(const tg_theme_t *t, uint32_t y, int on)
{
    gfx_rect(8, y, GFX_W - 16, STRIP_H, BG);
    for (uint32_t i = 0; i < TG_ACC_MAX && i <= t->n_acc; i++) {
        const uint32_t x = GRID_X + i * CELL_W;
        const int here = on && (ed.plus ? i == t->n_acc : i == th_pal);
        if (here) { round_rect(x + 1u, y + 1u, 28, 28, 5, FG); round_rect(x + 3u, y + 3u, 24, 24, 4, BG); }
        if (i == t->n_acc) gfx_text(x + 11u, y + 7u, "+", here ? FG : DIM, BG);
        else ui_chip(x + 5u, y + 5u, 20, 20, 4, *tm_colour((tg_theme_t *)t, th_pol, TM_ACC, i), BG);
    }
}
P2_COLD_TEXT static void draw_edit(void)
{
    tg_theme_t *t = cur();
    if (!t) return;
    head(t->name);
    uint32_t y = TOP_Y;
    for (uint32_t r = 0; r < ROWS; r++) {
        const int on = r == ed.row;
        const char *val = 0;
        char v[12];
        if (r == R_MODE) val = th_pol ? "LIGHT" : "DARK";
        if (r == R_ACCENT) { uint32_t n = put_num(v, th_pal + 1u); v[n++] = '/'; (void)put_num(v + n, t->n_acc); val = v; }
        if (r == R_ART) val = (t->flags & TG_ART) ? "ON" : "OFF";
        if (r == R_DELETE && on && ed.armed) val = "A AGAIN";
        line(y, row_name[r], val, on);
        if (r != R_ACCENT && row_colour[r] != 255) swatch(y, *tm_colour(t, th_pol, row_colour[r], th_pal), on ? ACC : BG);
        y += ROW_H;
        if (r == R_ACCENT) { draw_strip(t, y + 2u, on); y += STRIP_H + 2u; }
    }
    if (ed.row == R_ACCENT) footer(ed.plus ? "A NEW ACCENT  B DONE" : ed.armed ? "X AGAIN TO REMOVE" : "A EDIT  X REMOVE  L R MOVE");
    else footer(ed.row == R_MODE || ed.row == R_ART ? "< > CHOOSE  B DONE" : "A CHANGE  B DONE");
}
P2_COLD_TEXT static uint16_t cell_colour(uint32_t col, uint32_t row) { return ed.refine ? tm_refine(ed.lch, ed.ds, col, row) : tm_grid(col, row); }
P2_COLD_TEXT static void cells_fill(void)
{
    const uint32_t of = ed.refine ? (uint32_t)ed.at << 16 | (uint32_t)(ed.ds + 16) : 1u;
    if (ed.cells_of == of) return;
    ed.cells_of = of;
    for (uint32_t i = 0; i < TM_COLS * TM_ROWS; i++) ed.cells[i] = cell_colour(i % TM_COLS, i / TM_COLS);
}
P2_COLD_TEXT static void draw_pick(void)
{
    tg_theme_t *t = cur();
    if (!t) return;
    head(row_name[ed.row]);
    if (ed.refine) {
        char v[40]; uint32_t n = 0; for (const char *h = gfx_str("REFINE  HUE "); *h && n < 30u; h++) v[n++] = *h;
        v[n++] = ed.ds < 0 ? '-' : '+';
        (void)put_num(v + n, (uint32_t)(ed.ds < 0 ? -ed.ds : ed.ds));
        gfx_text(GFX_W - 20 - gfx_text_width(v), 8, v, DIM, BG);
    }
    cells_fill();
    for (uint32_t r = 0; r < TM_ROWS; r++)
        for (uint32_t c = 0; c < TM_COLS; c++) {
            const uint32_t x = GRID_X + c * CELL_W, y = GRID_Y + r * CELL_H;
            const int on = c == ed.col && r == ed.line;
            gfx_rect(x, y, CELL_W, CELL_H, BG);
            if (on) { round_rect(x + 1u, y, 28, 26, 5, FG); round_rect(x + 3u, y + 2u, 24, 22, 4, BG); }
            ui_chip(x + 5u, y + 4u, 20, 18, 4, ed.cells[r * TM_COLS + c], BG);
        }
    const uint16_t raw = *tm_colour(t, th_pol, ed.which, th_pal), idea = tm_suggest(t, th_pol, ed.which, th_pal);
    gfx_rect(0, 270, GFX_W, 62, BG);
    gfx_text(20, 274, "SELECTED", DIM, BG);
    if (idea == raw) ui_chip(20, 294, GFX_W - 40, 32, 5, raw, BG);
    else {
        gfx_text(208, 274, "Y  EASIER TO READ", DIM, BG);
        ui_chip(20, 294, 176, 32, 5, raw, BG); ui_chip(204, 294, 176, 32, 5, idea, BG);
    }
    footer(ed.refine ? "A USE  B GRID  L R HUE" : "A USE  B CANCEL  X REFINE");
}
void themeedit_view_draw(void)
{
    if (ed.page == PG_NAME) {
        keyboard_draw_kb(&ed.kb, "THEME NAME", "", ed.full || ed.layout != ed.shown_layout);
        ed.full = 0u; ed.shown_layout = ed.layout; return;
    }
    if (ed.full || ed.shown_bg != BG_RAW) { gfx_rect(0, 0, GFX_W, GFX_H, BG); ed.full = 0u; ed.shown_bg = BG_RAW; }
    if (ed.page == PG_LIST) draw_list(); else if (ed.page == PG_EDIT) draw_edit(); else draw_pick();
}
void themeedit_view_enter(void)
{
    ed.page = PG_LIST; ed.cells_of = 0u; ed.sel = 0u; ed.armed = 0u; ed.note = 0; ed.full = 1u;
    { const tm_set_t *s = theme_user_set(); if (s && th_theme >= theme_user_first() && th_theme - theme_user_first() < s->n) ed.sel = (uint8_t)(th_theme - theme_user_first() + 1u); }
}
void themeedit_view_exit(void) { if (ed.page == PG_NAME) ed.page = PG_EDIT; save(); settings_view_init_choices(); }     /* the menu's theme and accent lists */
void themeedit_view_redraw(void) { helios_dirty(R_THEMEEDIT); }                    /* the colours changed: draw again, keep the place */
int themeedit_typing(void) { return ed.page == PG_NAME; }

P2_COLD_TEXT static void go(uint32_t page) { ed.page = (uint8_t)page; ed.full = 1u; ed.armed = 0u; }
P2_COLD_TEXT static void name_key(uint32_t edge)
{
    static const struct { uint32_t pad; uint8_t key; } map[11] = { { KEY_UP, KBK_UP }, { KEY_DOWN, KBK_DOWN }, { KEY_LEFT, KBK_LEFT }, { KEY_RIGHT, KBK_RIGHT }, { KEY_A, KBK_PRESS },
                                                                   { KEY_B, KBK_DEL }, { KEY_X, KBK_SPACE }, { KEY_Y, KBK_CASE }, { KEY_L1, KBK_LAYOUT }, { KEY_R1, KBK_DONE },
                                                                   { KEY_SELECT, KBK_LAYOUT } };
    for (uint32_t m = 0; m < 11u && ed.page == PG_NAME; m++) {
        if (!(edge & map[m].pad)) continue;
        const int r = kb_key(&ed.kb, map[m].key, cycles() / (CLK_HZ / 1000u));
        ed.layout = ed.kb.layout;
        if (r == KBR_DONE) { tg_theme_t *t = cur(); if (t) { tm_rename(t, ed.kb.text); changed(); } go(PG_EDIT); }
        else if (r == KBR_CANCEL) go(PG_EDIT);
    }
}
P2_COLD_TEXT static int list_key(uint32_t edge)
{
    tm_set_t *s = theme_user_set();
    if (edge & KEY_B) return VW_BACK;
    if (!s) return VW_STAY;
    const uint32_t n = (uint32_t)s->n + 1u;
    if (edge & KEY_DOWN) ed.sel = (uint8_t)((ed.sel + 1u) % n);
    if (edge & KEY_UP) ed.sel = (uint8_t)((ed.sel + n - 1u) % n);
    if (!(edge & KEY_A)) return VW_STAY;
    if (ed.sel) ed.slot = (uint8_t)(ed.sel - 1u);
    else {
        const tg_theme_t *from = theme_seed(th_theme);
        const int i = tm_new(s, from ? from : theme_seed(0u));
        if (i < 0) { ed.note = "8 THEMES IS THE MOST"; return VW_STAY; }
        ed.slot = (uint8_t)i; ed.dirty = 1u;
    }
    show(ed.slot, ed.sel ? 0u : th_pal);
    ed.row = 0u; ed.plus = 0u; go(PG_EDIT);
    return VW_STAY;
}
/* the picker, opened on one colour: the cursor starts on the nearest cell and nothing changes until it moves */
P2_COLD_TEXT static void pick_open(uint32_t which)
{
    ed.which = (uint8_t)which; ed.refine = 0u;
    ed.before = *tm_colour(cur(), th_pol, which, th_pal);
    const uint32_t i = tm_nearest(ed.before);
    ed.col = (uint8_t)(i % TM_COLS); ed.line = (uint8_t)(i / TM_COLS);
    go(PG_PICK);
}
/* the accent strip: left / right choose (the screen wears the chosen accent), A edits or adds, X twice removes, L / R move it along */
P2_COLD_TEXT static void accent_key(tg_theme_t *t, uint32_t edge)
{
    if (edge & (KEY_LEFT | KEY_RIGHT)) {
        const uint32_t n = (uint32_t)t->n_acc + (t->n_acc < TG_ACC_MAX ? 1u : 0u);         /* the swatches, and "+" while there is room */
        uint32_t i = ed.plus ? t->n_acc : th_pal;
        i = (i + ((edge & KEY_RIGHT) ? 1u : n - 1u)) % n;
        ed.plus = i == t->n_acc; ed.armed = 0u;
        if (!ed.plus) theme_set(th_theme, th_pol, i);
        return;
    }
    if (edge & KEY_A) {
        ed.adding = 0u;
        if (ed.plus) {
            const uint32_t from = th_pal;
            const int i = tm_acc_add(t, t->n_acc - 1u);
            if (i < 0) return;
            ed.plus = 0u; ed.adding = (uint8_t)(from + 1u); changed(); theme_set(th_theme, th_pol, (uint32_t)i);
        }
        pick_open(TM_ACC);
        return;
    }
    if (ed.plus) return;
    if (edge & KEY_X) {
        if (t->n_acc <= 1u) { ed.note = "THE LAST ONE STAYS"; return; }
        if (!ed.armed) { ed.armed = 1u; return; }
        const uint32_t at = th_pal;
        tm_acc_remove(t, at); ed.armed = 0u; changed();
        theme_set(th_theme, th_pol, at < t->n_acc ? at : at - 1u);
        return;
    }
    if (edge & (KEY_L1 | KEY_R1)) {
        const uint32_t to = tm_acc_move(t, th_pal, (edge & KEY_R1) ? 1 : -1);
        if (to != th_pal) { changed(); theme_set(th_theme, th_pol, to); }
    }
}
P2_COLD_TEXT static void edit_key(uint32_t edge)
{
    tg_theme_t *t = cur();
    if (!t) { go(PG_LIST); return; }
    if (edge & KEY_B) { save(); ed.sel = (uint8_t)(ed.slot + 1u); go(PG_LIST); return; }
    if (edge & (KEY_UP | KEY_DOWN)) { ed.row = (uint8_t)((ed.row + ((edge & KEY_DOWN) ? 1u : ROWS - 1u)) % ROWS); ed.armed = 0u; ed.plus = 0u; return; }
    if (ed.row == R_ACCENT) { accent_key(t, edge); return; }
    if (ed.row == R_MODE && (edge & (KEY_LEFT | KEY_RIGHT | KEY_A))) { theme_set(th_theme, th_pol ^ 1u, th_pal); ed.full = 1u; return; }
    if (ed.row == R_ART && (edge & (KEY_LEFT | KEY_RIGHT | KEY_A))) { t->flags ^= TG_ART; changed(); return; }
    if (!(edge & KEY_A)) return;
    if (ed.row == R_NAME) { kb_open(&ed.kb, t->name, ed.layout); go(PG_NAME); return; }
    if (ed.row == R_DELETE) {
        if (!ed.armed) { ed.armed = 1u; return; }
        theme_set(0u, th_pol, 0u);                                 /* off the theme before it goes */
        tm_delete(theme_user_set(), ed.slot); ed.dirty = 1u; save();
        ed.sel = 0u; go(PG_LIST); return;
    }
    ed.adding = 0u; pick_open(row_colour[ed.row]);
}
P2_COLD_TEXT static void pick_set(uint16_t c)
{
    tg_theme_t *t = cur();
    if (!t) return;
    *tm_colour(t, th_pol, ed.which, th_pal) = c;
    changed();
}
P2_COLD_TEXT static void pick_key(uint32_t edge)
{
    if (!cur()) { go(PG_EDIT); return; }
    if (edge & KEY_A) { save(); go(PG_EDIT); return; }
    if (edge & KEY_B) {                                                     /* out of REFINE to the colour it started from; out of the grid with nothing changed */
        if (ed.refine) { ed.refine = 0u; ed.col = (uint8_t)(tm_nearest(ed.at) % TM_COLS); ed.line = (uint8_t)(tm_nearest(ed.at) / TM_COLS); pick_set(ed.at); }
        else if (ed.adding) { tg_theme_t *t = cur(); tm_acc_remove(t, th_pal); changed(); theme_set(th_theme, th_pol, ed.adding - 1u); go(PG_EDIT); }
        else { pick_set(ed.before); go(PG_EDIT); }
        return;
    }
    if ((edge & KEY_Y) && tm_suggest(cur(), th_pol, ed.which, th_pal) != *tm_colour(cur(), th_pol, ed.which, th_pal)) {     /* take the suggestion */
        pick_set(tm_suggest(cur(), th_pol, ed.which, th_pal)); ed.refine = 0u;
        { const uint32_t i = tm_nearest(*tm_colour(cur(), th_pol, ed.which, th_pal)); ed.col = (uint8_t)(i % TM_COLS); ed.line = (uint8_t)(i / TM_COLS); }
        return;
    }
    if ((edge & KEY_X) && !ed.refine) {
        ed.at = *tm_colour(cur(), th_pol, ed.which, th_pal);
        ed.lch = tm_to_lch(ed.at); ed.refine = 1u; ed.ds = 0; ed.col = (uint8_t)tm_refine_col(ed.lch); ed.line = (uint8_t)tm_mid_row(ed.lch);
        return;
    }
    if (ed.refine && (edge & (KEY_L1 | KEY_R1))) {
        const int ds = ed.ds + ((edge & KEY_R1) ? 1 : -1);
        if (ds >= -6 && ds <= 6) { ed.ds = (int8_t)ds; pick_set(cell_colour(ed.col, ed.line)); }
        return;
    }
    if (!(edge & (KEY_LEFT | KEY_RIGHT | KEY_UP | KEY_DOWN))) return;
    if (edge & KEY_LEFT) ed.col = (uint8_t)((ed.col + TM_COLS - 1u) % TM_COLS);
    if (edge & KEY_RIGHT) ed.col = (uint8_t)((ed.col + 1u) % TM_COLS);
    if (edge & KEY_UP) ed.line = (uint8_t)((ed.line + TM_ROWS - 1u) % TM_ROWS);
    if (edge & KEY_DOWN) ed.line = (uint8_t)((ed.line + 1u) % TM_ROWS);
    pick_set(cell_colour(ed.col, ed.line));
}
int themeedit_view_input(uint32_t edge)
{
    int to = VW_STAY;
    ed.note = 0;
    if (ed.page == PG_LIST) to = list_key(edge);
    else if (ed.page == PG_EDIT) edit_key(edge);
    else if (ed.page == PG_PICK) pick_key(edge);
    else name_key(edge);
    helios_dirty(R_THEMEEDIT);
    return to;
}
