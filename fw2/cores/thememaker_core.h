// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The on-device theme editor's data: up to eight user themes (tg_theme_t records, the player's own format) kept as the "UTHM" section of the user-state file, and the operations on them.
 * A new theme is a copy of an existing one. Accents are paired: adding or removing one does it in both modes. Colours are picked from a grid, with a finer grid around the chosen one;
     contrast is enforced later, when
 * the theme is derived, so no edit can make the player unreadable. Pure (sim/test_p2_thememaker.py). */
#ifndef P2_THEMEMAKER_CORE_H
#define P2_THEMEMAKER_CORE_H
#include <stdint.h>
#include "theme_gen_core.h"
#ifndef TM_FN
#define TM_FN static inline
#endif
#define TM_MAX 8u
#define TM_HEAD 4u                                             /* version, count, 0, 0 */
#define TM_BYTES (TM_HEAD + TM_MAX * 90u)
typedef struct { uint8_t version, n, pad[2]; tg_theme_t t[TM_MAX]; } tm_set_t;
_Static_assert(sizeof(tm_set_t) == TM_BYTES, "the section is the struct");
/* the colours a user may edit, in the editor's order; TM_ACC is the accent chosen on the page */
enum { TM_BG = 0, TM_TEXT, TM_CHROME, TM_ONCHROME, TM_ACC, TM_ZONE_OK, TM_ZONE_WARN, TM_ZONE_DANGER, TM_COLOURS };

TM_FN uint16_t *tm_colour(tg_theme_t *t, uint32_t mode, uint32_t which, uint32_t acc)
{
    tg_mode_t *m = &t->m[mode & 1u];
    switch (which) {
    case TM_BG: return &m->bg;
    case TM_TEXT: return &m->text;
    case TM_CHROME: return &m->chrome;
    case TM_ONCHROME: return &m->onchrome;
    case TM_ACC: return &m->acc[acc < t->n_acc ? acc : 0u];
    case TM_ZONE_OK: return &m->zone[0];
    case TM_ZONE_WARN: return &m->zone[1];
    default: return &m->zone[2];
    }
}
/* what was read from the file is used only if every record is usable: anything else reads as "no user themes" */
TM_FN void tm_load(tm_set_t *s, const uint8_t *src, uint32_t len)
{
    uint8_t *d = (uint8_t *)s;
    for (uint32_t i = 0; i < TM_BYTES; i++) d[i] = i < len ? src[i] : 0u;
    int ok = len >= TM_HEAD && s->version == 1u && s->n <= TM_MAX && len >= TM_HEAD + (uint32_t)s->n * 90u;
    for (uint32_t i = 0; ok && i < s->n; i++) {
        const tg_theme_t *t = &s->t[i];
        ok = t->n_acc >= 1u && t->n_acc <= TG_ACC_MAX && !t->name[TG_NAME - 1u] && t->name[0] && t->floor_acc <= 70u && t->floor_dim <= 70u && t->floor_zone <= 70u;
    }
    if (!ok) { s->n = 0; }
    s->version = 1u; s->pad[0] = s->pad[1] = 0u;
}
TM_FN uint32_t tm_length(const tm_set_t *s) { return TM_HEAD + (uint32_t)s->n * 90u; }
/* a name of at most TG_NAME - 1 characters, upper case (the menu's names are) */
TM_FN void tm_rename(tg_theme_t *t, const char *name)
{
    uint32_t i = 0;
    for (; i < TG_NAME - 1u && name[i]; i++) t->name[i] = (char)(name[i] >= 'a' && name[i] <= 'z' ? name[i] - 32 : name[i]);
    for (; i < TG_NAME; i++) t->name[i] = 0;
}
/* a copy of `from` named "MY THEME n", normal contrast floors: -> its index, or -1 when the set is full */
TM_FN int tm_new(tm_set_t *s, const tg_theme_t *from)
{
    if (s->n >= TM_MAX) return -1;
    tg_theme_t *t = &s->t[s->n];
    *t = *from;
    /* the copy looks like its source: what the source's picks were turned into becomes the copy's picks, which are then drawn as they are */
    for (uint32_t m = 0; m < 2u; m++)
        for (uint32_t a = 0; a < t->n_acc && a < TG_ACC_MAX; a++) {
            tg_out_t o; tg_derive(from, m, a, &o);
            t->m[m].acc[a] = o.accent;
            if (!a) { t->m[m].text = o.text; t->m[m].onchrome = o.on_chrome; t->m[m].zone[0] = o.ok; t->m[m].zone[1] = o.warn; t->m[m].zone[2] = o.danger; }
        }
    t->flags = (uint8_t)(from->flags | TG_EXACT); t->pad = 0;
    char name[TG_NAME] = "MY THEME 1";
    for (uint32_t k = 1;; k++) {                                /* the first number no user theme has */
        uint32_t taken = 0;
        name[9] = (char)('0' + k);
        for (uint32_t i = 0; i < s->n; i++) { uint32_t j = 0; while (name[j] && s->t[i].name[j] == name[j]) j++; if (!name[j] && !s->t[i].name[j]) taken = 1u; }
        if (!taken || k >= 9u) break;
    }
    tm_rename(t, name);
    return (int)s->n++;
}
TM_FN void tm_delete(tm_set_t *s, uint32_t i)
{
    if (i >= s->n) return;
    for (; i + 1u < s->n; i++) s->t[i] = s->t[i + 1u];
    s->n--;
}
/* a new accent copies the chosen one and goes after it -> its position; -1 when the list is full */
TM_FN int tm_acc_add(tg_theme_t *t, uint32_t at)
{
    if (t->n_acc >= TG_ACC_MAX) return -1;
    if (at >= t->n_acc) at = t->n_acc - 1u;
    for (uint32_t m = 0; m < 2u; m++) for (uint32_t i = t->n_acc; i > at + 1u; i--) t->m[m].acc[i] = t->m[m].acc[i - 1u];
    for (uint32_t m = 0; m < 2u; m++) t->m[m].acc[at + 1u] = t->m[m].acc[at];
    t->n_acc++;
    return (int)at + 1;
}
TM_FN int tm_acc_remove(tg_theme_t *t, uint32_t at)
{
    if (t->n_acc <= 1u || at >= t->n_acc) return 0;
    for (uint32_t m = 0; m < 2u; m++) { for (uint32_t i = at; i + 1u < t->n_acc; i++) t->m[m].acc[i] = t->m[m].acc[i + 1u]; t->m[m].acc[t->n_acc - 1u] = 0u; }
    t->n_acc--;
    return 1;
}
/* an accent moved one place along the list, in both modes: -> its new position */
TM_FN uint32_t tm_acc_move(tg_theme_t *t, uint32_t at, int dir)
{
    if (at >= t->n_acc || (dir < 0 && !at) || (dir > 0 && at + 1u >= t->n_acc)) return at;
    const uint32_t to = dir > 0 ? at + 1u : at - 1u;
    for (uint32_t m = 0; m < 2u; m++) { const uint16_t c = t->m[m].acc[at]; t->m[m].acc[at] = t->m[m].acc[to]; t->m[m].acc[to] = c; }
    return to;
}
/* Colours are chosen in OKLab (B. Ottosson, public domain), where equal steps look equal: every cell of a row is as light as its neighbours. Integers throughout, 1.0 = 16384. A colour is its
 * lightness l, its chroma c and its hue as a unit vector (a, b). The tables are the sRGB curve at the levels of RGB565 (generated: value, and the cut half way to the next level). */
#define TM_ONE 16384
#define TM_C_MAX 3113                                          /* the grid's chroma (0.19): vivid without glare */
typedef struct { int32_t l, c, a, b; } tm_lch_t;
static const uint16_t tm_lin5[32] = { 0, 41, 88, 156, 248, 365, 510, 684, 887, 1123, 1391, 1694, 2032, 2406, 2817, 3267, 3756, 4286, 4857, 5469, 6125, 6824, 7568, 8357, 9192, 10073, 11002,
    11980, 13006, 14081, 15207,
    16384 };
static const uint16_t tm_lin6[64] = { 0, 20, 40, 61, 86, 117, 152, 194, 241, 295, 355, 422, 495, 575, 663, 758, 860, 970, 1087, 1213, 1346, 1488, 1639, 1797, 1965, 2141, 2326, 2520, 2723,
    2935, 3157, 3388, 3628, 3879,
    4139, 4409, 4689, 4980, 5280, 5591, 5912, 6244, 6586, 6939, 7303, 7678, 8063, 8460, 8868, 9287, 9718, 10160, 10613, 11078, 11555, 12043, 12544, 13056, 13580, 14116, 14665, 15226,
    15799, 16384 };
static const uint16_t tm_cut5[31] = { 20, 62, 119, 199, 303, 434, 593, 782, 1001, 1253, 1538, 1858, 2214, 2607, 3037, 3507, 4016, 4566, 5158, 5792, 6469, 7190, 7956, 8768, 9626, 10532,
    11485, 12487, 13537, 14638,
    15789 };
static const uint16_t tm_cut6[63] = { 10, 30, 50, 73, 101, 134, 172, 217, 267, 324, 388, 457, 534, 618, 709, 808, 914, 1028, 1149, 1279, 1416, 1562, 1717, 1880, 2052, 2232, 2421, 2620,
    2828, 3045, 3271, 3507, 3752,
    4008, 4273, 4548, 4833, 5128, 5434, 5750, 6077, 6414, 6761, 7120, 7489, 7869, 8260, 8663, 9076, 9501, 9937, 10385, 10844, 11315, 11798, 12292, 12798, 13317, 13847, 14389, 14944,
    15511, 16090 };
TM_FN int32_t tm_cube(int32_t x) { return (((x * x) >> 14) * x) >> 14; }
TM_FN int32_t tm_isqrt(int32_t v)
{
    int32_t r = 0;
    for (int32_t bit = 1 << 14; bit; bit >>= 1) if ((r + bit) * (r + bit) <= v) r += bit;
    return r;
}
/* linear red, green, blue of (l, c, hue) -> 1 when the screen can show it */
TM_FN int tm_linear(tm_lch_t v, int32_t *rgb)
{
    const int32_t a = (v.c * v.a) >> 14, b = (v.c * v.b) >> 14;
    const int32_t l = tm_cube(v.l + ((1623 * a + 884 * b) >> 12)), m = tm_cube(v.l + ((-432 * a - 262 * b) >> 12)), s = tm_cube(v.l + ((-367 * a - 5290 * b) >> 12));
    rgb[0] = (16698 * l - 13548 * m + 946 * s) >> 12;
    rgb[1] = (-5196 * l + 10690 * m - 1398 * s) >> 12;
    rgb[2] = (-17 * l - 2881 * m + 6994 * s) >> 12;
    int in = 1;
    for (uint32_t i = 0; i < 3u; i++) in &= rgb[i] >= -24 && rgb[i] <= TM_ONE + 24;
    return in;
}
/* the most chroma the screen has at this lightness and hue, up to `limit` */
TM_FN int32_t tm_max_c(tm_lch_t v, int32_t limit)
{
    int32_t rgb[3], lo = 0, hi = limit;
    v.c = limit;
    if (tm_linear(v, rgb)) return limit;
    while (hi - lo > 8) { v.c = (lo + hi) / 2; if (tm_linear(v, rgb)) lo = v.c; else hi = v.c; }
    return lo;
}
/* the RGB565 colour; a chroma the screen does not have is brought back to the most it has */
TM_FN uint16_t tm_from_lch(tm_lch_t v)
{
    int32_t rgb[3];
    v.l = v.l < 0 ? 0 : v.l > TM_ONE ? TM_ONE : v.l;
    if (!tm_linear(v, rgb)) { v.c = tm_max_c(v, v.c); (void)tm_linear(v, rgb); }
    uint32_t r = 0, g = 0, b = 0;
    while (r < 31u && rgb[0] > tm_cut5[r]) r++;
    while (g < 63u && rgb[1] > tm_cut6[g]) g++;
    while (b < 31u && rgb[2] > tm_cut5[b]) b++;
    return (uint16_t)(r << 11 | g << 5 | b);
}
TM_FN int32_t tm_cbrt(int32_t v)
{
    const uint64_t want = (uint64_t)(uint32_t)(v < 0 ? 0 : v) << 28;          /* in full: a 14-bit cube loses the darkest colours */
    uint32_t r = 0;
    for (uint32_t bit = 1u << 14; bit; bit >>= 1) if (r + bit <= TM_ONE && (uint64_t)(r + bit) * (r + bit) * (r + bit) <= want) r += bit;
    return (int32_t)r;
}
TM_FN tm_lch_t tm_to_lch(uint16_t x)
{
    const int32_t r = tm_lin5[x >> 11], g = tm_lin6[(x >> 5) & 63], b = tm_lin5[x & 31];
    const int32_t l = tm_cbrt((1688 * r + 2197 * g + 211 * b) >> 12), m = tm_cbrt((868 * r + 2788 * g + 440 * b) >> 12), s = tm_cbrt((362 * r + 1154 * g + 2580 * b) >> 12);
    const int32_t a = (8102 * l - 9948 * m + 1846 * s) >> 12, bb = (106 * l + 3206 * m - 3312 * s) >> 12;
    tm_lch_t v = { (862 * l + 3251 * m - 17 * s) >> 12, tm_isqrt(a * a + bb * bb), TM_ONE, 0 };
    if (v.c > 40) { v.a = a * TM_ONE / v.c; v.b = bb * TM_ONE / v.c; }
    return v;
}
/* The colour picker: a grid of TM_COLS x TM_ROWS. Row 0 is greys, black to white; the other rows are twelve hues 30 degrees apart, each row one lightness, from very dark to very light. */
#define TM_COLS 12u
#define TM_ROWS 9u
TM_FN uint16_t tm_grid(uint32_t col, uint32_t row)
{
    static const uint8_t grey[TM_COLS] = { 0, 8, 16, 25, 34, 44, 55, 66, 75, 84, 92, 100 };
    static const int16_t lit[TM_ROWS] = { 0, 3604, 5243, 6881, 8520, 10158, 11796, 13763, 15401 };
    static const int16_t hue[TM_COLS][2] = { { 14849, 6924 }, { 9397, 13421 }, { 1428, 16322 }, { -6924, 14849 }, { -13421, 9397 }, { -16322, 1428 }, { -14849, -6924 }, { -9397, -13421 },
        { -1428, -16322 }, { 6924, -14849 }, { 13421, -9397 }, { 16322, -1428 } };
    if (!row) {                                   /* green has one more bit than red and blue: derive it from them, or a grey leans green or purple */
        const uint32_t v = ((uint32_t)grey[col % TM_COLS] * 31u + 50u) / 100u;
        return (uint16_t)(v << 11 | (v << 1 | v >> 4) << 5 | v);
    }
    const tm_lch_t v = { lit[row % TM_ROWS], TM_C_MAX, hue[col % TM_COLS][0], hue[col % TM_COLS][1] };
    return tm_from_lch(v);
}
/* REFINE: the same size of grid around one colour. Rows step the lightness; columns run from the purest the screen can show at that lightness (left) to grey (right), so the soft tones are
 * here; `ds` (L1 / R1) turns the hue by 5 degrees. The colour itself is at (tm_refine_col(), tm_mid_row()) with ds 0: a very dark or light one sits near the top or bottom, so that no row is
 * wasted past black or white. A grey has no hue of its own: its columns are faint tints, and ds goes round the circle in steps of 30 degrees. */
#define TM_MID_ROW 4u
#define TM_STEP_L 1147                                         /* 0.07 */
#define TM_GREY_C 300                                          /* less chroma than this is a grey as RGB565 holds it */
TM_FN uint32_t tm_mid_row(tm_lch_t base)
{
    if (base.l / TM_STEP_L < (int32_t)TM_MID_ROW) return (uint32_t)(base.l < 0 ? 0 : base.l / TM_STEP_L);
    const int32_t above = (TM_ONE - base.l) / TM_STEP_L;
    return above < (int32_t)(TM_ROWS - 1u - TM_MID_ROW) ? TM_ROWS - 1u - (uint32_t)(above < 0 ? 0 : above) : TM_MID_ROW;
}
TM_FN uint32_t tm_refine_col(tm_lch_t base)
{
    const int32_t max = tm_max_c(base, base.c < TM_GREY_C ? 1300 : 6554);
    const int32_t n = max > 0 ? (base.c * (int32_t)(TM_COLS - 1u) + max / 2) / max : 0;
    return TM_COLS - 1u - (uint32_t)(n > (int32_t)(TM_COLS - 1u) ? (int32_t)(TM_COLS - 1u) : n);
}
TM_FN uint16_t tm_refine(tm_lch_t base, int ds, uint32_t col, uint32_t row)
{
    const int grey = base.c < TM_GREY_C;
    const int32_t cs = grey ? 14189 : 16322, sn = grey ? 8192 : 1428;                      /* cos, sin of 30 or 5 degrees */
    for (int k = 0; k < (ds < 0 ? -ds : ds); k++) {
        const int32_t s = ds < 0 ? -sn : sn, a = (base.a * cs - base.b * s) >> 14;
        base.b = (base.a * s + base.b * cs) >> 14; base.a = a;
    }
    base.l += ((int32_t)row - (int32_t)tm_mid_row(base)) * TM_STEP_L;
    base.l = base.l < 0 ? 0 : base.l > TM_ONE ? TM_ONE : base.l;
    base.c = tm_max_c(base, grey ? 1300 : 6554) * (int32_t)(TM_COLS - 1u - col) / (int32_t)(TM_COLS - 1u);
    const uint16_t x = tm_from_lch(base);
    if (col == TM_COLS - 1u) { const uint32_t v = x >> 11; return (uint16_t)(v << 11 | (v << 1 | v >> 4) << 5 | v); }      /* the last column is a true grey */
    return x;
}
/* the grid cell that looks most like `c`, where the cursor starts: row * TM_COLS + col */
TM_FN uint32_t tm_nearest(uint16_t c)
{
    uint32_t best = 0, dist = 0xFFFFFFFFu;
    for (uint32_t i = 0; i < TM_COLS * TM_ROWS; i++) {
        const uint32_t d = tg_dist(tm_grid(i % TM_COLS, i / TM_COLS), c);
        if (d < dist) { dist = d; best = i; }
    }
    return best;
}
/* the readable colour the editor would suggest instead of a pick: the same hue and chroma, lighter or darker until it reads (the pick itself when it already does; background and footer are
 * never suggested on). Only when no lightness of that hue can pass does it fall back to mixing towards black or white. */
TM_FN uint16_t tm_suggest(const tg_theme_t *t, uint32_t mode, uint32_t which, uint32_t acc)
{
    const tg_mode_t *m = &t->m[mode & 1u];
    const uint16_t c = *tm_colour((tg_theme_t *)t, mode, which, acc);
    if (which == TM_BG || which == TM_CHROME) return c;
    const uint16_t on = which == TM_ONCHROME ? m->chrome : m->bg;
    const uint32_t floor10 = which == TM_ONCHROME || which == TM_TEXT ? 45u : which == TM_ACC ? t->floor_acc : t->floor_zone;
    if (tg_passes(c, on, floor10)) return c;
    const int up = tg_contrast10(0xFFFFu, on) > tg_contrast10(0u, on);
    tm_lch_t v = tm_to_lch(c);
    for (int32_t l = v.l; l >= 0 && l <= TM_ONE; l += up ? 328 : -328) {
        v.l = l;
        const uint16_t x = tm_from_lch(v);
        if (tg_passes(x, on, floor10)) return x;
    }
    return tg_fit(c, on, floor10);
}
#endif
