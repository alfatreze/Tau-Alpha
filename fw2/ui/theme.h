// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 themes: every drawn colour that a theme may change is read through th_role[]. Roles 0..11 are the spec's twelve in the spec's order, 12.. the extensions; the numbering is append-only and is
 * the numbering of THEM files in tau-assets.bin and of the meter packs' host table. A theme is a name and, per mode (dark, light), a few seed colours and a list of accents, one of which the user
 * picks; cores/theme_gen_core.h derives the rest. Built-in themes come from themes/set/builtin.json (tools/theme_set.py); up to four more, with all their roles, from tau-assets.bin (THEM). */
#ifndef P2_THEME_H
#define P2_THEME_H
#include <stdint.h>
enum {
    TR_BG_TOP = 0, TR_BG_BOTTOM, TR_SURFACE, TR_SURFACE_TRACK, TR_TEXT_PRIMARY, TR_TEXT_SECONDARY,
    TR_ACCENT, TR_ON_ACCENT, TR_ACCENT2, TR_OK, TR_WARN, TR_DANGER,
    TR_BASE, TR_CHROME, TR_PILL, TR_ERROR, TR_FAINT, TR_SPLASH_BG, TR_SPLASH_BAR, TR_FS_RED, TR_FS_TRACK,
    TR_ON_CHROME, TR_ON_CHROME_DIM, TR_CHROME_ACTIVE,      /* the footer's own colours. TR_ACCENT2 is the colour that stands out from the accent (the sound map's clip cell) */
    TR_COUNT
};
extern uint16_t th_role[TR_COUNT];
#define UI_BG_SCREEN th_role[TR_BG_BOTTOM]
#define UI_ACCENT  th_role[TR_ACCENT]
#define UI_ON_ACCENT th_role[TR_ON_ACCENT]
#define UI_PANEL   th_role[TR_SURFACE]
#define UI_TRACK   th_role[TR_SURFACE_TRACK]
#define UI_WHITE   th_role[TR_TEXT_PRIMARY]
#define UI_DIM     th_role[TR_TEXT_SECONDARY]
#define UI_BG      th_role[TR_BASE]
#define UI_FAINT   th_role[TR_FAINT]
#define UI_RED     th_role[TR_ERROR]
#define UI_FS_RED  th_role[TR_FS_RED]
#define UI_FS_TRACK th_role[TR_FS_TRACK]
#define UI_CHROME  th_role[TR_CHROME]
#define UI_ON_CHROME th_role[TR_ON_CHROME]
#define UI_ON_CHROME_DIM th_role[TR_ON_CHROME_DIM]
#define UI_CHROME_ACTIVE th_role[TR_CHROME_ACTIVE]
#define TH_FILE_MAX 4u
extern uint8_t th_theme, th_pol, th_pal;        /* the selected theme, mode (0 dark, 1 light) and accent (its position in the theme's list) */
extern uint8_t th_file_n, th_file_err;          /* themes read from tau-assets.bin, and why not (0 none, else an AS_E_* code) */
extern uint8_t th_changed;                      /* set whenever the colours changed (theme.c); read and cleared only through theme_take_changed() */
static inline uint32_t theme_take_changed(void) { const uint32_t c = th_changed; th_changed = 0; return c; }   /* the event and its acknowledge: 1 once per change, for the main loop's repaint */
void        theme_init(void);                   /* the built-in defaults, text mode probe */
uint32_t    theme_count(void);                  /* built-in + file themes */
const char *theme_name(uint32_t i);
uint32_t    theme_accent_count(uint32_t theme);
const char *theme_accent_name(uint32_t theme, uint32_t acc);
uint16_t    theme_accent_color(uint32_t theme, uint32_t acc);      /* what that accent looks like in the current mode */
void        theme_set(uint32_t theme, uint32_t pol, uint32_t acc);   /* validates, applies, sets th_changed */
void        theme_pick_step(int dir);           /* L1/R1: the next / previous accent of the theme */
/* User themes (the on-device editor): they sit after the built-in ones, so theme indices run built-in, user, card. */
struct tg_theme_s;
void        theme_user_load(void);              /* once, after the saved data is read */
int         theme_user_save(void);              /* 0 = could not */
uint32_t    theme_user_first(void);
struct ar_s;
int         theme_art_ramp(struct ar_s *a);     /* 1 = the theme in use redraws album covers in its shades (cores/artrecolor_core.h) */
void        theme_reapply(void);                /* the colours of the current theme changed */
/* the THEM section loader (theme_file.c): fills the file themes; the built-in theme 0 supplies the roles a file does not carry */
void        theme_file_load(const uint8_t *base, uint32_t total);
uint16_t    theme_file_role(uint32_t file_idx, uint32_t pol, uint32_t role);
uint32_t    theme_file_luma(uint32_t file_idx, uint32_t pol);
const char *theme_file_name(uint32_t file_idx);
uint16_t    theme_builtin_role(uint32_t pol, uint32_t role);          /* built-in theme 0 */
#endif
