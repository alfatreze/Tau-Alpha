// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* A theme is a few seed colours per mode (background, text, footer, three meter zone colours, a list of accents); every other drawn colour is derived here, with contrast enforced: a colour that is
 * too faint on its background is moved towards black or white until it passes, never refused. Built-in, user and card themes all go through this, and tools/theme_set.py checks the built-ins by
 * running this same code on the host (sim/p2_themegen_harness.c). Pure integer arithmetic on RGB565. */
#ifndef P2_THEME_GEN_CORE_H
#define P2_THEME_GEN_CORE_H
#include <stdint.h>
#ifndef TG_FN
#define TG_FN static inline
#endif
#define TG_ACC_MAX 11u
#define TG_NAME 12u                          /* including the NUL */
#define TG_MONO 1u                           /* one hue only: the sound map's clip cell is another shade, never a contrasting hue */
#define TG_FOOT_TEXT 2u                      /* the lit footer icon takes the footer's text colour, not the accent */
#define TG_ART 8u                            /* album covers are redrawn in the theme's shades (cores/artrecolor_core.h) */
#define TG_ART4 16u                          /* ... in four flat shades, the handheld look */
#define TG_EXACT 4u                          /* a user theme: the picked colours are drawn as picked (the editor suggests a readable one, it does not impose it) */
typedef struct { uint16_t bg, text, chrome, onchrome, zone[3], acc[TG_ACC_MAX]; } tg_mode_t;
typedef struct { char name[TG_NAME]; uint8_t flags, n_acc, floor_acc, floor_dim, floor_zone, pad; tg_mode_t m[2]; } tg_theme_t;   /* floors: contrast x 10 */
typedef struct {
    uint16_t bg, surface, track, text, dim, faint, accent, on_accent, chrome, on_chrome, on_chrome_dim, chrome_active, ok, warn, danger, clip, error, pill, base;
} tg_out_t;
_Static_assert(sizeof(tg_mode_t) == 36u && sizeof(tg_theme_t) == 90u, "the record is stored on the card: keep its size");

static const uint16_t tg_lin5[32] = { 0u,159u,340u,599u,997u,1453u,2013u,2681u,3570u,4488u,5530u,6700u,8177u,9635u,11235u,12980u,
    15122u,17187u,19407u,21787u,24658u,27386u,30282u,33350u,37008u,40449u,44069u,47871u,52369u,56567u,60955u,65535u };
static const uint16_t tg_lin6[64] = { 0u,80u,159u,241u,340u,458u,599u,761u,947u,1156u,1391u,1651u,1937u,2250u,2592u,2961u,3464u,3900u,4366u,4864u,5392u,5953u,6547u,7174u,
    7834u,8528u,9258u,10022u,10822u,11658u,12530u,13440u,14629u,15623u,16656u,17727u,18837u,19987u,21177u,22407u,23678u,24990u,26344u,27739u,29176u,30656u,32179u,33745u,
    35764u,37429u,39138u,40891u,42690u,44534u,46423u,48359u,50341u,52369u,54445u,56567u,58737u,60955u,63221u,65535u };

TG_FN uint32_t tg_lum(uint16_t c)            /* relative luminance, 0..65535 */
{
    return (2126u * tg_lin5[c >> 11] + 7152u * tg_lin6[(c >> 5) & 63u] + 722u * tg_lin5[c & 31u]) / 10000u;
}
TG_FN uint32_t tg_contrast10(uint16_t a, uint16_t b)      /* WCAG ratio x 100 ((L + 0.05) / (L' + 0.05); 0.05 = 3277 here) */
{
    uint32_t x = tg_lum(a) + 3277u, y = tg_lum(b) + 3277u;
    if (x < y) { const uint32_t t = x; x = y; y = t; }
    return x * 100u / y;
}
TG_FN int tg_passes(uint16_t a, uint16_t b, uint32_t floor10) { return tg_contrast10(a, b) >= floor10 * 10u; }
TG_FN uint16_t tg_mix(uint16_t a, uint16_t b, uint32_t num, uint32_t den)      /* a + (b - a) * num / den, per channel */
{
    const uint32_t r = ((a >> 11) * (den - num) + (b >> 11) * num + den / 2u) / den, g = (((a >> 5) & 63u) * (den - num) + ((b >> 5) & 63u) * num + den / 2u) / den,
                   bl = ((a & 31u) * (den - num) + (b & 31u) * num + den / 2u) / den;
    return (uint16_t)(r << 11 | g << 5 | bl);
}
TG_FN uint16_t tg_fit(uint16_t c, uint16_t bg, uint32_t floor10)      /* c, moved towards white or black (whichever bg allows more of) until it passes on bg */
{
    const uint16_t end = tg_contrast10(0xFFFFu, bg) > tg_contrast10(0u, bg) ? 0xFFFFu : 0u;
    for (uint32_t i = 0; i <= 64u; i++) { const uint16_t x = tg_mix(c, end, i, 64u); if (tg_passes(x, bg, floor10)) return x; }
    return end;
}
TG_FN uint32_t tg_dist(uint16_t a, uint16_t b)      /* a weighted squared distance on 8-bit channels: how alike two colours look (about 8,000 = clearly different) */
{
    const int32_t r = (int32_t)(a >> 11) * 255 / 31 - (int32_t)(b >> 11) * 255 / 31, g = (int32_t)((a >> 5) & 63u) * 255 / 63 - (int32_t)((b >> 5) & 63u) * 255 / 63,
                  bl = (int32_t)(a & 31u) * 255 / 31 - (int32_t)(b & 31u) * 255 / 31;
    return (uint32_t)(2 * r * r + 4 * g * g + 3 * bl * bl);
}
TG_FN uint16_t tg_far(uint16_t from, const uint16_t *c, uint32_t n)      /* the candidate that looks least like `from` */
{
    uint16_t best = c[0];
    for (uint32_t i = 1; i < n; i++) if (tg_dist(c[i], from) > tg_dist(best, from)) best = c[i];
    return best;
}
/* mode 0 dark, 1 light; acc: the accent's position (past the list: the first) */
TG_FN void tg_derive(const tg_theme_t *t, uint32_t mode, uint32_t acc, tg_out_t *o)
{
    const tg_mode_t *m = &t->m[mode & 1u];
    const uint32_t n = t->n_acc > TG_ACC_MAX ? TG_ACC_MAX : t->n_acc;
    const int exact = (t->flags & TG_EXACT) != 0u;
    const uint16_t bg = m->bg, tx = exact ? m->text : tg_fit(m->text, bg, 45u);
    o->bg = bg; o->text = tx;
    o->surface = tg_mix(bg, tx, 10u, 100u); o->track = tg_mix(bg, tx, 20u, 100u); o->faint = tg_mix(bg, tx, 40u, 100u); o->base = tg_mix(bg, tx, 6u, 100u);
    o->dim = tx;
    for (uint32_t i = 35u; i <= 100u; i++) { const uint16_t x = tg_mix(bg, tx, i, 100u); if (tg_passes(x, bg, t->floor_dim)) { o->dim = x; break; } }
    o->chrome = m->chrome; o->on_chrome = exact ? m->onchrome : tg_fit(m->onchrome, m->chrome, 45u);
    o->on_chrome_dim = tg_fit(tg_mix(o->chrome, o->on_chrome, 1u, 2u), o->chrome, 30u);
    o->ok = exact ? m->zone[0] : tg_fit(m->zone[0], bg, t->floor_zone); o->warn = exact ? m->zone[1] : tg_fit(m->zone[1], bg, t->floor_zone);
        o->danger = exact ? m->zone[2] : tg_fit(m->zone[2], bg, t->floor_zone);
    o->accent = m->acc[acc < n ? acc : 0u]; if (!exact) o->accent = tg_fit(o->accent, bg, t->floor_acc);
    { const uint16_t c[4] = { 0u, 0xFFFFu, bg, tx };
      uint16_t best = c[0];
      for (uint32_t i = 1; i < 4u; i++) if (tg_contrast10(c[i], o->accent) > tg_contrast10(best, o->accent)) best = c[i];
      o->on_accent = best; }
    o->chrome_active = tg_fit(o->accent, o->chrome, 30u);
    if ((t->flags & TG_FOOT_TEXT) || tg_dist(o->chrome_active, o->on_chrome_dim) < 8100u) o->chrome_active = o->on_chrome;
    if (t->flags & TG_MONO) {
        const uint16_t c[5] = { tx, o->ok, o->warn, o->danger, tg_mix(bg, o->accent, 35u, 100u) };
        o->clip = tg_far(o->accent, c, 5u);
    } else if (tg_dist(o->danger, o->accent) >= 13000u) {
        o->clip = o->danger;
    } else {
        const uint16_t c[4] = { o->danger, tg_fit(0xFEA0u, bg, 30u), tg_fit(0x06FFu, bg, 30u), tx };      /* red, yellow, cyan or the text colour */
        o->clip = tg_far(o->accent, c, 4u);
    }
    o->error = tg_fit(0xF986u, bg, 45u);
    o->pill = tg_mix(bg, o->accent, 30u, 100u);
}
#endif
