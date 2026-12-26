// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "lang.h"
#include "settings_view.h"
#include "../gfx/gfx.h"
#include "../platform/mmio.h"
#include "../transport/mp3play.h"
#include "../aout/aout.h"
#include "../gfx/font.h"
#include "../cores/menupages_core.h"
#include "../cores/view_core.h"
#include "../cores/theme_gen_core.h"  /* TG_ACC_MAX */
#include "nowplaying.h"
#include "meterlist_view.h"
#include "grid_view.h"
#include "../generated/meter_registry.h"
#include "views.h"
#include "regions.h"
#include "theme.h"
#include "themeedit_view.h"
#include "meter.h"
#include "meters_toc.h"
#include "../platform/platform.h"
#include "helios.h"
#include "xfade.h"

#define BG   UI_BG_SCREEN
#define FG   UI_WHITE
#define DIM  UI_DIM
#define OFFC UI_FAINT
#define ACC  UI_ACCENT
#define ROW_H 34u
#define TOP_Y 34u
/* The METERS page (fw2/ui/meterlist_view.c; Settings > METERS, below APPEARANCE) is the TOC's visible rows in TOC order, up to 64, scrolling seven at a time: the same list and order Now Playing's X walks (meters_ui_*). */
/* The menu's value ids 0..6 are the transport's preferences. */
_Static_assert(V_VOLUME == PREF_VOLUME && V_RG == PREF_RG && V_STRETCH == PREF_STRETCH && V_REPEAT == PREF_REPEAT && V_SHUFFLE == PREF_SHUFFLE
               && V_SEEKSTEP == PREF_SEEKSTEP && V_SKIPSIL == PREF_SKIPSIL && V_SPEED == PREF_SPEED, "menu value ids must mirror PREF_*");

uint8_t blank_sel;                       /* Settings > Appearance > Screen blank: an index into bl_minutes (not persisted: a restart starts from the default) */
static mg_t menu; static uint32_t vals[V_COUNT], dirty; static uint8_t resume;      /* 1: coming back from Info, Report or the Halcyon page: keep the page you were on */

#define TH_MENU_MAX 32u
/* the ACCENT list is the selected theme's own */
static uint32_t accent_shown = 0xFFFFFFFFu;
P2_COLD_TEXT static void accent_choices(void)
{
    static const char *names[TG_ACC_MAX];
    if (accent_shown == th_theme) return;
    accent_shown = th_theme;
    uint32_t n = theme_accent_count(th_theme); if (n > TG_ACC_MAX) n = TG_ACC_MAX;
    for (uint32_t i = 0; i < n; i++) names[i] = theme_accent_name(th_theme, i);
    mg_set_choice(V_COLOUR, names, n);
}
static void pull(void)
{
    accent_choices();
    const uint32_t cur_vals[4] = { th_pal, th_theme, th_pol, meters_ui_index(meters_cur()) };       /* the METER choice is a position in the list of the rows the TOC shows */
    for (uint32_t k = 0; k < 4u; k++) if (vals[V_COLOUR + k] != cur_vals[k]) { vals[V_COLOUR + k] = cur_vals[k]; dirty = 1; }
    for (uint32_t i = 0; i < PREF_COUNT; i++) { uint32_t v = mp3play_pref_get(i); if (v != vals[i]) { vals[i] = v; dirty = 1; } }
    mg_speed_for_mode(vals[V_STRETCH]);                           /* the speed list follows the mode */
    if (vals[V_ART] != np_art_on) { vals[V_ART] = np_art_on; dirty = 1; }
    { const uint32_t cy = aout_cymo_user_is_off() ? 0u : 1u, a16 = mp3play_a16_get(); if (vals[V_CYMO] != cy) { vals[V_CYMO] = cy; dirty = 1; } if (vals[V_A16] != a16) { vals[V_A16] = a16; dirty = 1; } }
    if (vals[V_BLANK] != blank_sel) { vals[V_BLANK] = blank_sel; dirty = 1; }
    { const uint32_t xf = mp3play_xfeed_get(); if (vals[V_XFEED] != xf) { vals[V_XFEED] = xf; dirty = 1; } }
#if P2_WIDE
    if (vals[V_DOCK] != np_dock_view) { vals[V_DOCK] = np_dock_view; dirty = 1; }
#endif
    if (vals[V_FONT] != font_cur) { vals[V_FONT] = font_cur; dirty = 1; }
    if (vals[V_LANG] != ui_lang()) { vals[V_LANG] = ui_lang(); dirty = 1; }
    /* Japanese and Chinese are drawn with their own font whatever is chosen: the FONT row says so and does not open */
    static const char *const noto[] = { "NOTO SANS" };
    mg_set_choice(V_FONT, ui_lang_cjk() ? noto : mg_ft_opt, ui_lang_cjk() ? 1u : 4u);
    if (vals[V_ACCEPT_ALL] != mp3play_accept_all) { vals[V_ACCEPT_ALL] = mp3play_accept_all; dirty = 1; }
}
static void put_num(char *o, uint32_t v)
{
    char t[8]; uint32_t k = 0, n = 0; do { t[k++] = (char)('0' + v % 10u); v /= 10u; } while (v);
    while (k) o[n++] = t[--k]; o[n] = 0;
}
static void value_text(const mg_row_t *r, char *o)
{
    const char *s = 0; uint32_t v = vals[r->arg], n = 0;
    switch (r->kind) {
    case RK_GROUP: s = ">"; break;
    case RK_TOGGLE: s = v ? "ON" : "OFF"; break;
    case RK_CHOICE: if (r->arg == V_METER) { meterlist_cur_name(o, 24u); return; } if (r->arg == V_XFEED && !mp3play_xfeed_present()) v = 0; s = mg_choices[r->arg].opt[v < mg_choices[r->arg].n ? v : 0u]; break;       /* the meter on screen by its TOC name, whichever row it is */
    case RK_VOL: put_num(o, v); return;
    case RK_SOON: s = "SOON"; break;
    default: s = ""; break;
    }
    for (s = gfx_str(s); *s && n < 39u; ) o[n++] = *s++;
    o[n] = 0;
}

/* A change of page (opening a group, going back, opening or leaving an option list) is shown as a crossfade; moving the selection or changing a value inside a page is instant. */
static uint32_t shown_sig = 0xFFFFFFFFu;
static uint32_t page_sig(void) { const uint32_t d = menu.depth, pg = menu.page[d]; return d * 1024u + pg * 32u + (pg == PG_CHOICE && d ? menu.sel[d - 1u] : 0u); }
void settings_view_exit(void) { xfade_finish(); }
void settings_view_enter(void)
{
    xfade_finish(); shown_sig = 0xFFFFFFFFu;
    if (!resume) mg_open(&menu);
    mg_set_choice(V_METER, 0, meters_ui_count());                    /* the METER list holds the TOC's visible rows (a bin may have changed since boot: none does at run time, but the count is cheap) */
    resume = 0; pull(); dirty = 1;
    gfx_rect(0, 0, GFX_W, GFX_H, BG);
}
int settings_view_input(uint32_t edge)
{
    xfade_finish();                                   /* a key while a fade runs: the fade is completed first, then the key acts on the finished page */
    pull();
    if (menu.page[menu.depth] == PG_CHOICE && menu.choice_val[menu.depth] == V_METER) {          /* the METER list */
        meterlist_msg_clear();                                               /* the refusal line goes with the next key */
        if (edge & (KEY_A | KEY_X)) {
            /* A sets the meter; X opens the Configure page of the highlighted one (its pack is loaded for the page, the set meter comes back when it is left); a refusal
             * is one line */
            const uint32_t g = meterlist_guard(menu.sel[menu.depth], (edge & KEY_X) ? MLG_X : MLG_A);
            if (g == MLG_REFUSED) { dirty = 1; return VW_STAY; }
            if (g == MLG_CONFIGURE) { resume = 1; return V_CONFIGURE; }
        }
    }
    if (mg_can_grid(&menu, menu.depth)) {
        if (edge & KEY_Y) { mg_grid ^= 1u; mg_fix(&menu); dirty = 1; return VW_STAY; }                       /* the grid or the list */
        if ((edge & KEY_X) && menu.choice_val[menu.depth] == V_THEME && menu.depth) {                        /* the theme under the cursor, then its accents */
            theme_set(menu.sel[menu.depth], th_pol, menu.sel[menu.depth] == th_theme ? th_pal : 0u);
            pull();
            menu.depth--; menu.sel[menu.depth] = 1u;                                                         /* APPEARANCE's ACCENT row, below THEME */
            mg_fix(&menu); mg_push(&menu, PG_CHOICE, V_COLOUR, th_pal); dirty = 1;
            return VW_STAY;
        }
    }
    mg_effect_t e = mg_input(&menu, edge, vals);
    dirty = 1;
    switch (e.kind) {
    case EF_SET:
        if (e.id < PREF_COUNT) mp3play_pref_set(e.id, e.value);
        else if (e.id == V_ART) np_art_on = (uint8_t)e.value;
        else if (e.id == V_ACCEPT_ALL) mp3play_accept_all_set((uint8_t)e.value);
        else if (e.id == V_COLOUR) theme_set(th_theme, th_pol, e.value);
        else if (e.id == V_THEME) theme_set(e.value, th_pol, 0u);       /* a theme opens on its first accent */
        else if (e.id == V_MODE) theme_set(th_theme, e.value, th_pal);
        else if (e.id == V_METER) { }                                  /* picked in meterlist_guard (A on the highlighted row), which has already selected it */
        else if (e.id == V_BLANK) blank_sel = (uint8_t)e.value;
        else if (e.id == V_FONT) font_select(e.value);                 /* loads the font into the engine; the main loop repaints the view once (font_changed) */
        else if (e.id == V_CYMO) aout_cymo_user_off(e.value ? 0 : 1);
        else if (e.id == V_A16) mp3play_a16_set(e.value);
        else if (e.id == V_XFEED) mp3play_xfeed_set(e.value);
        else if (e.id == V_LANG) ui_lang_set(e.value);
#if P2_WIDE
        else if (e.id == V_DOCK) np_dock_view = (uint8_t)e.value;
#endif
        pull();
        break;
    case EF_ACTION: resume = 1; return e.id == ACT_INFO ? V_INFO : e.id == ACT_HALCYON ? V_HALCYON : e.id == ACT_CHECK ? V_CHECK : e.id == ACT_CONTROLS ? V_CONTROLS : e.id == ACT_HELP ? V_HELP : e.id == ACT_ABOUT ? V_ABOUT : e.id == ACT_THEMES ? V_THEMEEDIT : V_REPORT;
    case EF_CLOSE: return V_NOWPLAYING;
    default: break;
    }
    return VW_STAY;
}
void settings_view_mark(void) { pull(); if (dirty) helios_dirty(R_MENU); xfade_tick(); }      /* a value changed elsewhere (a button, the Core Settings menu) shows at once */
void settings_view_draw(void)
{
    if (!dirty) return;
    dirty = 0;
    { const uint32_t sg = page_sig(); if (sg != shown_sig) { if (shown_sig != 0xFFFFFFFFu) xfade_request(); shown_sig = sg; } }
    const uint32_t d = menu.depth, pg = menu.page[d], n = mg_rows(&menu), top = menu.top[d];
    const char *title = pg == PG_CHOICE ? mg_pages[menu.page[d - 1u]].rows[menu.sel[d - 1u]].label : mg_pages[pg].title;
    if (mg_is_grid(&menu, d)) { (menu.choice_val[d] == V_METER ? grid_meters_draw : grid_themes_draw)(title, top, menu.sel[d], n, vals[menu.choice_val[d]]); return; }
    if (pg == PG_CHOICE && menu.choice_val[d] == V_METER) { meterlist_draw(title, top, menu.sel[d], n, vals[V_METER]); return; }       /* the METER list draws its whole page: title, rows, position, hints */
    gfx_rect(0, 0, GFX_W, TOP_Y, BG);
    gfx_text(20, 6, title, ACC, BG);
    for (uint32_t k = 0; k < MG_VIS; k++) {
        const uint32_t i = top + k, y = TOP_Y + k * ROW_H;
        if (i >= n) { gfx_rect(0, y, GFX_W, ROW_H, BG); continue; }
        const int on = i == menu.sel[d];
        const uint16_t bg = on ? ACC : BG;
        char v[40]; const char *label;
        if (pg == PG_CHOICE) { label = mg_choices[menu.choice_val[d]].opt[i]; v[0] = vals[menu.choice_val[d]] == i ? '*' : 0; v[1] = 0; }
        else { const mg_row_t *r = &mg_pages[pg].rows[i]; label = r->label; value_text(r, v); }
        const int soon = pg != PG_CHOICE && mg_pages[pg].rows[i].kind == RK_SOON;
        gfx_rect(0, y, GFX_W, ROW_H, bg);
        gfx_text(24, y + 9, label, on ? UI_ON_ACCENT : (soon ? OFFC : FG), bg);
        const uint32_t vx = v[0] ? GFX_W - 24 - gfx_text_width(v) : GFX_W - 24u;
        if (v[0]) gfx_text(vx, y + 9, v, on ? UI_ON_ACCENT : (soon ? OFFC : DIM), bg);
        /* the accent's colour beside its name: on the ACCENT row, and on every row of the ACCENT list */
        const int list = pg == PG_CHOICE && menu.choice_val[d] == V_COLOUR;
        if (list || (pg != PG_CHOICE && mg_pages[pg].rows[i].kind == RK_CHOICE && mg_pages[pg].rows[i].arg == V_COLOUR)) {
            const uint32_t x = list ? GFX_W - 58u : vx - 26u;
            if (on) ui_chip(x - 2u, y + 7u, 20, 20, 5, UI_ON_ACCENT, bg);          /* a ring: the highlight is the accent itself */
            ui_chip(x, y + 9u, 16, 16, 4, theme_accent_color(th_theme, list ? i : th_pal), on ? UI_ON_ACCENT : bg);
        }
    }
    /* the gap under the last row too: eight rows end at y 306, the hints start at 322, and the 16 px between kept a strip of the old screen (owner's screenshot
     * 2026-11-12) */
    { const uint32_t ye = TOP_Y + MG_VIS * ROW_H; gfx_rect(0, ye, GFX_W, 360u - ye, BG); }
    gfx_text(20, 322, pg == PG_CHOICE ? (menu.choice_val[d] == V_THEME ? "A PICK  X ACCENTS  Y GRID" : "UP DOWN  A PICK") : "UP DOWN  A OPEN  LEFT RIGHT CHANGE", DIM, BG);
    gfx_text(20, 340, d ? "B BACK  START CLOSE" : "B OR START CLOSE", DIM, BG);
}

/* The option lists that depend on the build and on tau-assets.bin: the colours, the themes (built-in then file themes) and the meters. Called once at boot after the assets are read. */
void settings_view_init_choices(void)
{
    mg_grid = 1u;                                                      /* pictures first; Y shows the list (until the next start) */
    static const char *theme_names[TH_MENU_MAX];
    uint32_t n = theme_count(); if (n > TH_MENU_MAX) n = TH_MENU_MAX;
    for (uint32_t i = 0; i < n; i++) theme_names[i] = theme_name(i);
    mg_set_choice(V_THEME, theme_names, n);
    accent_shown = 0xFFFFFFFFu;
    accent_choices();
    static const char *const xf_none[] = { "N/A" };
    if (!mp3play_xfeed_present()) mg_set_choice(V_XFEED, xf_none, 1);                   /* a bitstream without the stage: the row shows it and cannot be opened */
    mg_set_choice(V_METER, 0, meters_ui_count());                      /* the list draws each name from the TOC (meterlist_view.c): only the count is kept here, up to 64 */
}
void settings_view_keep(void) { resume = 1u; }
void settings_view_redraw(void) { xfade_finish(); mg_fix(&menu);      /* the picture grids have other columns in the Dock */
    gfx_rect(0, 0, GFX_W, GFX_H, BG); dirty = 1; pull(); }
