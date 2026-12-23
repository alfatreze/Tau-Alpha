// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "theme.h"
#include "../platform/mmio.h"
#include "../cores/theme_core.h"
#define TG_FN static __attribute__((unused)) P2_COLD_TEXT
#include "../cores/theme_seeds.h"           /* th_builtin[] (generated) and theme_gen_core.h */

#define R_TEXT_MODE 0x80000114u   /* write bit 0 = 1 selects the light-polarity text weight table; read bit 31 = the bitstream has it */
uint16_t th_role[TR_COUNT];
uint8_t th_theme, th_pol, th_pal, th_file_n, th_file_err, th_changed;
static uint8_t text_mode_hw;

uint32_t theme_count(void) { return TH_BUILTIN_N + th_file_n; }
P2_COLD_TEXT const char *theme_name(uint32_t i) { return i < TH_BUILTIN_N ? th_builtin[i].name : theme_file_name(i - TH_BUILTIN_N); }
/* a card theme (THEM) carries finished roles and no accent list: it has one accent */
P2_COLD_TEXT uint32_t theme_accent_count(uint32_t i) { return i < TH_BUILTIN_N ? th_builtin[i].n_acc : 1u; }
P2_COLD_TEXT const char *theme_accent_name(uint32_t i, uint32_t a)
{
    if (i >= TH_BUILTIN_N) return "THEME";
    const char *s = th_builtin_acc[i];
    for (; a && *s; a--) { while (*s) s++; s++; }
    return *s ? s : th_builtin_acc[i];
}

P2_COLD_TEXT static void roles_of(const tg_theme_t *t, uint32_t p, uint32_t acc, uint16_t *r)
{
    tg_out_t o;
    tg_derive(t, p, acc, &o);
    r[TR_BG_TOP] = o.bg; r[TR_BG_BOTTOM] = o.bg; r[TR_SURFACE] = o.surface; r[TR_SURFACE_TRACK] = o.track; r[TR_TEXT_PRIMARY] = o.text; r[TR_TEXT_SECONDARY] = o.dim;
    r[TR_ACCENT] = o.accent; r[TR_ACCENT2] = o.accent; r[TR_ON_ACCENT] = o.on_accent; r[TR_OK] = o.ok; r[TR_WARN] = o.warn; r[TR_DANGER] = o.danger; r[TR_BASE] = o.base;
    r[TR_CHROME] = o.chrome; r[TR_PILL] = o.pill; r[TR_ERROR] = o.error; r[TR_FAINT] = o.faint; r[TR_SPLASH_BG] = o.bg; r[TR_SPLASH_BAR] = o.accent; r[TR_FS_RED] = o.accent;
    r[TR_FS_TRACK] = o.track; r[TR_ON_CHROME] = o.on_chrome; r[TR_ON_CHROME_DIM] = o.on_chrome_dim; r[TR_CHROME_ACTIVE] = o.chrome_active; r[TR_CLIP] = o.clip;
}
/* what a card theme does not carry comes from the first built-in theme */
P2_COLD_TEXT uint16_t theme_builtin_role(uint32_t pol, uint32_t role)
{
    uint16_t r[TR_COUNT];
    roles_of(&th_builtin[0], pol & 1u, 0u, r);
    return r[role < TR_COUNT ? role : 0u];
}

P2_COLD_TEXT static void apply(void)
{
    const uint32_t p = th_pol ? 1u : 0u;
    if (th_theme < TH_BUILTIN_N) roles_of(&th_builtin[th_theme], p, th_pal, th_role);
    else {                                                    /* a card theme: its own roles; the accent is its splash bar, and the roles newer than the file format follow from them */
        for (uint32_t i = 0; i < TR_COUNT; i++) th_role[i] = theme_file_role(th_theme - TH_BUILTIN_N, p, i);
        const uint16_t acc = tg_fit(th_role[TR_SPLASH_BAR], th_role[TR_BG_BOTTOM], 45u);
        th_role[TR_ACCENT] = acc; th_role[TR_ACCENT2] = acc; th_role[TR_BG_TOP] = th_role[TR_BG_BOTTOM];
        th_role[TR_CHROME] = th_role[TR_SURFACE]; th_role[TR_ON_CHROME] = th_role[TR_TEXT_PRIMARY]; th_role[TR_ON_CHROME_DIM] = th_role[TR_TEXT_SECONDARY];
        th_role[TR_CHROME_ACTIVE] = acc; th_role[TR_CLIP] = th_role[TR_ERROR];
    }
    if (text_mode_hw) REG_WR(R_TEXT_MODE, p);                    /* dark text on a light ramp needs its own edge weights */
    th_changed = 1u;
}
void theme_init(void)
{
    text_mode_hw = (uint8_t)((REG_RD(R_TEXT_MODE) >> 31) & 1u);
    th_theme = 0u; th_pol = 0u; th_pal = 0u; apply();
}
void theme_set(uint32_t theme, uint32_t pol, uint32_t acc)
{
    theme = tc_valid(theme, theme_count(), 0u); pol = tc_valid(pol, 2u, 0u); acc = tc_valid(acc, theme_accent_count(theme), 0u);
    if (theme == th_theme && pol == th_pol && acc == th_pal) return;
    th_theme = (uint8_t)theme; th_pol = (uint8_t)pol; th_pal = (uint8_t)acc; apply();
}
void theme_pick_step(int dir) { theme_set(th_theme, th_pol, tc_pick_step(th_pal, theme_accent_count(th_theme), dir)); }
