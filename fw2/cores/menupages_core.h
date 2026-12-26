// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/menupages_core.h -- Player 2 Settings: the menu structure (Home > Appearance / Audio / Playback / Diagnostics / Info), as data, with the navigation as pure logic.
 * Rows come in six kinds: GROUP (opens a page), CHOICE (A or Right opens a list of its options; A picks one and goes back), TOGGLE (A, Left or Right flips it), VOL (Left/Right changes by 3),
 * ACTION (A runs it) and SOON (a feature not built yet: shown dimmed so the structure stays complete; it does nothing). B or Left goes back a level; on the Home page it
 * closes Settings. Up/Down wrap (Helios's wrap rule). Values live with the caller; this module only says what changed.
 * Pure: no drawing, no registers. Host-tested (sim/test_p2_menupages.py). */
#ifndef MENUPAGES_CORE_H
#define MENUPAGES_CORE_H
#include <stdint.h>
#include "helios_core.h"
#include "grid_core.h"
/* METERS is its own row of Home, directly below APPEARANCE; it is a CHOICE row of the V_METER value, so A or Right opens the METER list on the ACTIVE meter (and
 * even over one row: the only meter must still be configurable). The list is handled by ui/settings_view.c
 * (A sets the meter, X configures the highlighted one); Appearance has no METER or METER: CONFIGURE rows. */
/* Value ids: 0..6 mirror PREF_* (cores/settings_core.h, asserted in ui/settings_view.c); 7 and up are view-level flags that are not persisted. */
enum { V_VOLUME = 0, V_RG, V_STRETCH, V_REPEAT, V_SHUFFLE, V_SEEKSTEP, V_SKIPSIL, V_SPEED, V_ART, V_ACCEPT_ALL, V_COLOUR, V_THEME,
       V_MODE, V_METER, V_BLANK, V_CYMO, V_A16, V_FONT, V_XFEED, V_LANG, V_DOCK, V_COUNT };
enum { RK_GROUP = 0, RK_CHOICE, RK_TOGGLE, RK_VOL, RK_ACTION, RK_SOON };
enum { PG_HOME = 0, PG_APPEAR, PG_AUDIO, PG_PLAY, PG_DIAG, PG_CHOICE, PG_COUNT };   /* PG_CHOICE is the option list of the choice row that opened it */
#ifndef P2_DIAG
#define P2_DIAG 1       /* (a host harness that does not say; fw2/build.sh always defines it) 1 = the Diagnostic Build, 0 = the normal build (no DIAGNOSTICS group, no INFO row) */
#endif
enum { ACT_INFO = 1, ACT_REPORT = 2, ACT_HALCYON = 3, ACT_CONFIGURE = 4 /* no row uses it since 0.7.5: Configure is reached from the METERS list (X) and Start+X */, ACT_CHECK = 5, ACT_CONTROLS = 6, ACT_HELP = 7, ACT_ABOUT = 8, ACT_THEMES = 9 };
typedef struct { const char *label; uint8_t kind, arg; } mg_row_t;      /* arg: the page (GROUP), the value id (CHOICE/TOGGLE/VOL), the action (ACTION) */
typedef struct { const char *title; const mg_row_t *rows; uint8_t n; } mg_page_t;
typedef struct { const char *const *opt; uint8_t n; } mg_choice_t;       /* the options of a choice value, indexed by value */

static const mg_row_t mg_home_rows[] = { { "APPEARANCE", RK_GROUP, PG_APPEAR }, { "METERS", RK_CHOICE, V_METER }, { "AUDIO", RK_GROUP, PG_AUDIO }, { "PLAYBACK", RK_GROUP, PG_PLAY },
#if P2_DIAG
                                         { "DIAGNOSTICS", RK_GROUP, PG_DIAG },
#endif

                                         { "CONTROLS", RK_ACTION, ACT_CONTROLS }, { "HELP", RK_ACTION, ACT_HELP }, { "ABOUT", RK_ACTION, ACT_ABOUT }
#if P2_DIAG
                                         , { "INFO", RK_ACTION, ACT_INFO }
#endif
                                         };      /* always the last row, as before */
static const mg_row_t mg_appear_rows[] = { { "THEME", RK_CHOICE, V_THEME }, { "ACCENT", RK_CHOICE, V_COLOUR }, { "MY THEMES", RK_ACTION, ACT_THEMES },
                                           { "MODE", RK_CHOICE, V_MODE },
                                           { "ALBUM ART", RK_TOGGLE, V_ART }, { "SCREEN BLANK", RK_CHOICE, V_BLANK }, { "FONT", RK_CHOICE, V_FONT },
#if P2_WIDE
                                           { "DOCKED VIEW", RK_CHOICE, V_DOCK },
#endif
                                           { "LANGUAGE", RK_CHOICE, V_LANG } };
static const mg_row_t mg_audio_rows[] = { { "VOLUME", RK_VOL, V_VOLUME }, { "REPLAYGAIN", RK_CHOICE, V_RG }, { "HALCYON EQ", RK_ACTION, ACT_HALCYON },
                                          { "CROSSFEED", RK_CHOICE, V_XFEED } };
static const mg_row_t mg_play_rows[] = { { "REPEAT", RK_CHOICE, V_REPEAT }, { "SHUFFLE", RK_TOGGLE, V_SHUFFLE }, { "TIME STRETCH (MP3)", RK_CHOICE, V_STRETCH }, { "SPEED (MP3)", RK_CHOICE, V_SPEED }, { "SEEK STEP", RK_CHOICE, V_SEEKSTEP },
                                         { "SKIP SILENCE", RK_TOGGLE, V_SKIPSIL } };
static const mg_row_t mg_diag_rows[] = { { "CHECK", RK_ACTION, ACT_CHECK }, { "CYMO RESAMPLER", RK_TOGGLE, V_CYMO }, { "16-BIT I2S SLOT", RK_TOGGLE, V_A16 }, { "ACCEPT ALL RATES", RK_TOGGLE, V_ACCEPT_ALL }, { "REPORT", RK_ACTION, ACT_REPORT } };
#define MG_N(a) ((uint8_t)(sizeof(a) / sizeof((a)[0])))
static const mg_page_t mg_pages[PG_COUNT] = {
    { "MENU", mg_home_rows, MG_N(mg_home_rows) }, { "APPEARANCE", mg_appear_rows, MG_N(mg_appear_rows) }, { "AUDIO", mg_audio_rows, MG_N(mg_audio_rows) },
    { "PLAYBACK", mg_play_rows, MG_N(mg_play_rows) }, { "DIAGNOSTICS", mg_diag_rows, MG_N(mg_diag_rows) }, { "", 0, 0 } };
static const char *const mg_rg_opt[] = { "OFF", "TRACK", "ALBUM" }, *const mg_rp_opt[] = { "OFF", "ALL", "ONE" },
                         *const mg_xf_opt[] = { "OFF", "MILD", "MEDIUM", "STRONG" },
                         *const mg_ft_opt[] = { "TAMZEN", "TAMZEN BOLD", "GROTESK SEMIBOLD", "GROTESK BOLD" },       /* the Appearance font list: the order of fw2/generated/font_data.c */
                         *const mg_st_opt[] = { "NORMAL", "PITCH", "STRETCH" },
                         *const mg_sp_normal[] = { "1.00X" },                                                                       /* Normal has one speed and its row cannot be opened (a choice with one option) */
                         *const mg_sp_pitch[] = { "0.85X", "0.95X", "1.10X", "1.20X", "1.30X", "1.50X", "1.75X", "2.00X" },        /* Pitch: varispeed, the pitch follows */
                         *const mg_sp_stretch[] = { "1.10X", "1.25X", "1.50X", "1.75X", "2.00X" },                                 /* Stretch: pitch-preserving time stretch */
                         *const mg_sk_opt[] = { "10 S", "30 S", "60 S", "120 S" },
/* each language in its own name; the 0x1F codes are built in (gfx/cjk.h): Japanese, Chinese */
                         *const mg_lg_opt[] = { "ENGLISH", "\x1F\x82\x1F\x83\x1F\x84", "\x1F\x80\x1F\x81",
                         "FRAN\xC7" "AIS", "DEUTSCH", "ESPA\xD1" "OL", "ITALIANO", "PORTUGU\xCA" "S", "NEDERLANDS", "SVENSKA", "DANSK", "NORSK", "SUOMI" };
static const char *const mg_mode_opt[] = { "DARK", "LIGHT" },
#if P2_WIDE
                         *const mg_dk_opt[] = { "SIDE BY SIDE", "BIG COVER", "FULL WIDTH" },       /* np_dock_view (ui/nowplaying.c np_lays) */
#endif
                         *const mg_bl_opt[] = { "OFF", "1 MIN", "5 MIN", "10 MIN", "30 MIN" };
/* The option lists of THEME, COLOUR and METER depend on the build and the files on the card: the firmware sets them (mg_set_choice) before the first draw. */
static mg_choice_t mg_choices[V_COUNT] = { [V_RG] = { mg_rg_opt, 3 }, [V_REPEAT] = { mg_rp_opt, 3 }, [V_STRETCH] = { mg_st_opt, 3 }, [V_FONT] = { mg_ft_opt, 4 }, [V_XFEED] = { mg_xf_opt, 4 },
                                           [V_LANG] = { mg_lg_opt, 13 },
#if P2_WIDE
                                           [V_DOCK] = { mg_dk_opt, 3 },
#endif
                                           [V_SPEED] = { mg_sp_normal, 1 }, [V_SEEKSTEP] = { mg_sk_opt, 4 }, [V_MODE] = { mg_mode_opt, 2 }, [V_BLANK] = { mg_bl_opt, 5 } };
/* The speed list follows the Time Stretch mode (0 Normal, 1 Pitch, 2 Stretch). */
static inline void mg_speed_for_mode(uint32_t mode)
{
    if (mode == 1u) { mg_choices[V_SPEED].opt = mg_sp_pitch; mg_choices[V_SPEED].n = 8; }
    else if (mode == 2u) { mg_choices[V_SPEED].opt = mg_sp_stretch; mg_choices[V_SPEED].n = 5; }
    else { mg_choices[V_SPEED].opt = mg_sp_normal; mg_choices[V_SPEED].n = 1; }
}
static inline void mg_set_choice(uint32_t id, const char *const *opt, uint32_t n) { mg_choices[id].opt = opt; mg_choices[id].n = (uint8_t)n; }

#define MG_DEPTH 4u
enum { EF_NONE = 0, EF_SET, EF_ACTION, EF_CLOSE };            /* what the caller must do after an input */
typedef struct { uint8_t kind, id; uint32_t value; } mg_effect_t;
typedef struct { uint8_t page[MG_DEPTH], sel[MG_DEPTH], top[MG_DEPTH], choice_val[MG_DEPTH]; uint8_t depth; } mg_t;       /* depth 0 = Home; entry i is the page shown at level i */
#define MG_VIS 8u                                              /* rows visible at once */
#define MG_VIS_METER 7u                                        /* the METER list draws taller rows (a 56 x 32 preview each): seven fit. The list's size comes from the TOC (mg_set_choice, up to 64): there is no static meter name or count here. */
/* The THEME and METER lists can be shown as a grid of pictures, three across (mg_grid; Y switches): Left and Right then move the cursor and only B goes back. */
static uint8_t mg_grid;
static inline uint32_t mg_can_grid(const mg_t *m, uint32_t d) { return m->page[d] == PG_CHOICE && (m->choice_val[d] == V_METER || m->choice_val[d] == V_THEME); }
static inline uint32_t mg_is_grid(const mg_t *m, uint32_t d) { return mg_grid && mg_can_grid(m, d); }
/* The rows visible on level d: the METER list shows fewer than any other page, so its scroll window must be that size (with 8 the seventh row below the top was selected but off screen). */
static inline uint32_t mg_vis(const mg_t *m, uint32_t d)
{
    if (mg_is_grid(m, d)) return m->choice_val[d] == V_METER ? MG_VIS_MGRID : MG_VIS_TGRID;
    return m->page[d] == PG_CHOICE && m->choice_val[d] == V_METER ? MG_VIS_METER : MG_VIS;
}

static inline void mg_open(mg_t *m) { m->depth = 0; m->page[0] = PG_HOME; m->sel[0] = 0; m->top[0] = 0; }
static inline uint32_t mg_cur(const mg_t *m) { return m->depth; }
static inline uint32_t mg_rows(const mg_t *m)
{
    uint8_t p = m->page[m->depth];
    return p == PG_CHOICE ? mg_choices[m->choice_val[m->depth]].n : mg_pages[p].n;
}
static inline void mg_fix(mg_t *m)
{
    uint32_t n = mg_rows(m), d = m->depth, sel = m->sel[d], top = m->top[d], vis = mg_vis(m, d);
    if (mg_is_grid(m, d)) {                                    /* whole rows of tiles */
        const uint32_t rows = (n + MG_COLS - 1u) / MG_COLS, vr = vis / MG_COLS, r = sel / MG_COLS; uint32_t t = top / MG_COLS;
        if (r < t) t = r;
        if (r >= t + vr) t = r + 1u - vr;
        if (t > (rows > vr ? rows - vr : 0u)) t = rows > vr ? rows - vr : 0u;
        m->top[d] = (uint8_t)(t * MG_COLS); return;
    }
    if (sel < top) top = sel;
    if (sel >= top + vis) top = sel + 1u - vis;
    uint32_t maxtop = n > vis ? n - vis : 0u;
    if (top > maxtop) top = maxtop;
    m->top[d] = (uint8_t)top;
}
static inline void mg_push(mg_t *m, uint32_t page, uint32_t choice_val, uint32_t sel)
{
    if (m->depth + 1u >= MG_DEPTH) return;
    m->depth++; m->page[m->depth] = (uint8_t)page; m->choice_val[m->depth] = (uint8_t)choice_val; m->sel[m->depth] = (uint8_t)sel; m->top[m->depth] = 0; mg_fix(m);
}
/* One key edge. vals[] holds the current value of every value id. A back at the Home page asks the caller to close Settings. */
static inline mg_effect_t mg_input(mg_t *m, uint32_t edge, const uint32_t *vals)
{
    mg_effect_t e = { EF_NONE, 0, 0 };
    enum { UP = 1u << 0, DOWN = 1u << 1, LEFT = 1u << 2, RIGHT = 1u << 3, A = 1u << 4, B = 1u << 5 };
    uint32_t d = m->depth, n = mg_rows(m);
    if (mg_is_grid(m, d) && (edge & (UP | DOWN | LEFT | RIGHT))) {
        m->sel[d] = (uint8_t)mg_grid_step(m->sel[d], n, (edge & RIGHT) ? 1 : (edge & LEFT) ? -1 : 0, (edge & DOWN) ? 1 : -1); mg_fix(m); return e;
    }
    if (edge & (UP | DOWN)) { m->sel[d] = (uint8_t)hl_wrap(m->sel[d], n, (edge & UP) != 0); mg_fix(m); return e; }
    int back = (edge & (B | LEFT)) != 0, fwd = (edge & (A | RIGHT)) != 0;
    if (m->page[d] == PG_CHOICE) {                                       /* an option list: A picks, B or Left backs out without a change */
        if (edge & A) {
            e.kind = EF_SET; e.value = m->sel[d];
            e.id = m->choice_val[d];
            m->depth--; mg_fix(m); return e;
        }
        if (back) {
            m->depth--; mg_fix(m);
        }
        return e;
    }
    const mg_row_t *r = &mg_pages[m->page[d]].rows[m->sel[d]];
    if (back && !(r->kind == RK_VOL && (edge & LEFT)) && !(r->kind == RK_TOGGLE && (edge & LEFT))) {      /* Left changes a value on a toggle or the volume; elsewhere it is back */
        if (d == 0) e.kind = EF_CLOSE; else { m->depth--; mg_fix(m); }
        return e;
    }
    switch (r->kind) {
    case RK_GROUP: if (fwd) mg_push(m, r->arg, 0, 0); break;
    case RK_CHOICE: if (fwd && (mg_choices[r->arg].n > 1u || r->arg == V_METER)) mg_push(m, PG_CHOICE, r->arg, vals[r->arg] < mg_choices[r->arg].n ? vals[r->arg] : 0u); break;
    case RK_TOGGLE:
        if (fwd || (edge & LEFT)) { e.kind = EF_SET; e.id = r->arg; e.value = vals[r->arg] ? 0u : 1u; }
        break;
    case RK_VOL:
        if (edge & (LEFT | RIGHT)) {
            uint32_t v = vals[r->arg], nv = (edge & RIGHT) ? (v + 3u > 100u ? 100u : v + 3u) : (v < 3u ? 0u : v - 3u);
            if (nv != v) { e.kind = EF_SET; e.id = r->arg; e.value = nv; }
        }
        break;
    case RK_ACTION: if (edge & A) { e.kind = EF_ACTION; e.id = r->arg; } break;
    default: break;                                                      /* SOON: nothing */
    }
    return e;
}
#endif
