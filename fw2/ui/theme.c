// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "theme.h"
#include "../platform/mmio.h"
#include "../cores/theme_core.h"
#define TG_FN static __attribute__((unused)) P2_COLD_TEXT
#include "../cores/theme_seeds.h"           /* th_builtin[] (generated) and theme_gen_core.h */
#define TM_FN static __attribute__((unused)) P2_COLD_TEXT
#include "../cores/thememaker_core.h"
#include "../cores/artrecolor_core.h"
#include "../transport/ustate.h"
#ifndef TH_USER_AT
#define TH_USER_AT 0xA457B000u                /* the user themes while the player runs: free PSRAM above the lyrics, not the heap */
#endif
#define USER ((tm_set_t *)(uintptr_t)TH_USER_AT)

#define R_TEXT_MODE 0x80000114u   /* write bit 0 = 1 selects the light-polarity text weight table; read bit 31 = the bitstream has it */
uint16_t th_role[TR_COUNT];
uint8_t th_theme, th_pol, th_pal, th_file_n, th_file_err, th_changed;
static uint8_t text_mode_hw;

static uint32_t user_n(void) { return USER->n; }
uint32_t theme_count(void) { return TH_BUILTIN_N + user_n() + th_file_n; }
/* the seeds of a built-in or user theme; 0 for a card theme, which has finished colours instead */
P2_COLD_TEXT const tg_theme_t *theme_seed(uint32_t i) { return i < TH_BUILTIN_N ? &th_builtin[i] : i - TH_BUILTIN_N < user_n() ? &USER->t[i - TH_BUILTIN_N] : 0; }
P2_COLD_TEXT const char *theme_name(uint32_t i) { const tg_theme_t *t = theme_seed(i); return t ? t->name : theme_file_name(i - TH_BUILTIN_N - user_n()); }
/* a card theme (THEM) carries finished roles and no accent list: it has one accent */
P2_COLD_TEXT uint32_t theme_accent_count(uint32_t i) { const tg_theme_t *t = theme_seed(i); return t ? t->n_acc : 1u; }
P2_COLD_TEXT const char *theme_accent_name(uint32_t i, uint32_t a)
{
    static const char *const mine[TG_ACC_MAX] = { "ACCENT 1", "ACCENT 2", "ACCENT 3", "ACCENT 4", "ACCENT 5", "ACCENT 6", "ACCENT 7", "ACCENT 8", "ACCENT 9", "ACCENT 10", "ACCENT 11" };
    if (i >= TH_BUILTIN_N) return theme_seed(i) ? mine[a < TG_ACC_MAX ? a : 0u] : "THEME";
    const char *s = th_builtin_acc[i];
    for (; a && *s; a--) { while (*s) s++; s++; }
    return *s ? s : th_builtin_acc[i];
}
uint32_t theme_user_first(void) { return TH_BUILTIN_N; }
/* 1 and *a filled when the theme in use redraws album covers in its own shades (a card theme never does) */
P2_COLD_TEXT int theme_art_ramp(ar_t *a)
{
    const tg_theme_t *const t = theme_seed(th_theme);
    return t && ar_ramp(a, t, th_pol ? 1u : 0u, th_role[TR_ACCENT]);
}
P2_COLD_TEXT tm_set_t *theme_user_set(void) { return ustate_present() ? USER : 0; }
P2_COLD_TEXT void theme_user_load(void) { tm_load(USER, (const uint8_t *)USER, ustate_themes_load((uint8_t *)USER, TM_BYTES)); }
P2_COLD_TEXT int theme_user_save(void) { return ustate_themes_save((const uint8_t *)USER, tm_length(USER)); }

P2_COLD_TEXT static void roles_of(const tg_theme_t *t, uint32_t p, uint32_t acc, uint16_t *r)
{
    tg_out_t o;
    tg_derive(t, p, acc, &o);
    r[TR_BG_TOP] = o.bg; r[TR_BG_BOTTOM] = o.bg; r[TR_SURFACE] = o.surface; r[TR_SURFACE_TRACK] = o.track; r[TR_TEXT_PRIMARY] = o.text; r[TR_TEXT_SECONDARY] = o.dim;
    r[TR_ACCENT] = o.accent; r[TR_ACCENT2] = o.clip; r[TR_ON_ACCENT] = o.on_accent; r[TR_OK] = o.ok; r[TR_WARN] = o.warn; r[TR_DANGER] = o.danger; r[TR_BASE] = o.base;
    r[TR_CHROME] = o.chrome; r[TR_PILL] = o.pill; r[TR_ERROR] = o.error; r[TR_FAINT] = o.faint; r[TR_SPLASH_BG] = o.bg; r[TR_SPLASH_BAR] = o.accent; r[TR_FS_RED] = o.accent;
    r[TR_FS_TRACK] = o.track; r[TR_ON_CHROME] = o.on_chrome; r[TR_ON_CHROME_DIM] = o.on_chrome_dim; r[TR_CHROME_ACTIVE] = o.chrome_active;
}
/* what a card theme does not carry comes from the first built-in theme */
P2_COLD_TEXT uint16_t theme_builtin_role(uint32_t pol, uint32_t role)
{
    uint16_t r[TR_COUNT];
    roles_of(&th_builtin[0], pol & 1u, 0u, r);
    return r[role < TR_COUNT ? role : 0u];
}

P2_COLD_TEXT uint16_t theme_accent_color(uint32_t theme, uint32_t acc)
{
    const tg_theme_t *const t = theme_seed(theme);
    if (!t) return th_role[TR_ACCENT];                        /* a card theme has one accent, the one in use */
    uint16_t r[TR_COUNT];
    roles_of(t, th_pol ? 1u : 0u, acc, r);
    return r[TR_ACCENT];
}

P2_COLD_TEXT static void apply(void)
{
    const uint32_t p = th_pol ? 1u : 0u;
    const tg_theme_t *const seed = theme_seed(th_theme);
    if (seed) roles_of(seed, p, th_pal, th_role);
    else {                                                    /* a card theme: its own roles; the accent is its splash bar, and the roles newer than the file format follow from them */
        for (uint32_t i = 0; i < TR_COUNT; i++) th_role[i] = theme_file_role(th_theme - TH_BUILTIN_N - user_n(), p, i);
        const uint16_t acc = tg_fit(th_role[TR_SPLASH_BAR], th_role[TR_BG_BOTTOM], 45u);
        th_role[TR_ACCENT] = acc; th_role[TR_ACCENT2] = th_role[TR_ERROR]; th_role[TR_BG_TOP] = th_role[TR_BG_BOTTOM];
        th_role[TR_CHROME] = th_role[TR_SURFACE]; th_role[TR_ON_CHROME] = th_role[TR_TEXT_PRIMARY]; th_role[TR_ON_CHROME_DIM] = th_role[TR_TEXT_SECONDARY];
        th_role[TR_CHROME_ACTIVE] = acc;
    }
    if (text_mode_hw) REG_WR(R_TEXT_MODE, p);                    /* dark text on a light ramp needs its own edge weights */
    th_changed = 1u;
}
void theme_init(void)
{
    text_mode_hw = (uint8_t)((REG_RD(R_TEXT_MODE) >> 31) & 1u);
    tm_load(USER, (const uint8_t *)USER, 0u);                       /* none until the saved data is read (theme_user_load) */
    th_theme = 0u; th_pol = 0u; th_pal = 0u; apply();
}
void theme_set(uint32_t theme, uint32_t pol, uint32_t acc)
{
    theme = tc_valid(theme, theme_count(), 0u); pol = tc_valid(pol, 2u, 0u); acc = tc_valid(acc, theme_accent_count(theme), 0u);
    if (theme == th_theme && pol == th_pol && acc == th_pal) return;
    th_theme = (uint8_t)theme; th_pol = (uint8_t)pol; th_pal = (uint8_t)acc; apply();
}
/* the theme in use was edited, or the list changed under it */
void theme_reapply(void) { if (th_theme >= theme_count()) th_theme = 0u; if (th_pal >= theme_accent_count(th_theme)) th_pal = 0u; apply(); }
void theme_pick_step(int dir) { theme_set(th_theme, th_pol, tc_pick_step(th_pal, theme_accent_count(th_theme), dir)); }
