// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Album covers in a theme's shades. A cover is 8-bit indexed, so only its 256 palette entries change, when it is loaded. Pure and host-testable: sim/test_p2_artrecolor.py.
 * Use: ar_begin, ar_see on every palette entry, then ar_map on every entry. The cover's own darkest to lightest is stretched over the ramp. */
#ifndef TAU_ARTRECOLOR_CORE_H
#define TAU_ARTRECOLOR_CORE_H
#include "theme_gen_core.h"

typedef struct ar_s { uint16_t stop[4]; uint8_t n, flat; uint32_t lo, hi; } ar_t;      /* stop[0..n-1] dark to light; flat: no blending between them */

TG_FN uint32_t ar_luma(uint16_t c)                /* perceived brightness of a screen colour, 0..255 */
{
    const uint32_t r = c >> 11, g = (c >> 5) & 63u, b = c & 31u;
    return ((r << 3 | r >> 2) * 299u + (g << 2 | g >> 4) * 587u + (b << 3 | b >> 2) * 114u) / 1000u;
}
TG_FN uint32_t ar_sqrt(uint32_t v) { uint32_t r = 0, b = 1u << 30; while (b > v) b >>= 2; while (b) { if (v >= r + b) { v -= r + b; r = (r >> 1) + b; } else r >>= 1; b >>= 2; } return r; }

/* The ramp of a theme, for one mode and one accent colour. 1 if the theme recolours covers. */
TG_FN int ar_ramp(ar_t *a, const tg_theme_t *t, uint32_t mode, uint16_t accent)
{
    if (!(t->flags & TG_ART)) return 0;
    const tg_mode_t *m = &t->m[mode & 1u];
    if (t->flags & TG_ART4) {                      /* four shades between the mode's darkest and lightest colour */
        uint16_t lo = m->bg, hi = m->bg;
        const uint16_t c[6] = { m->text, m->chrome, m->onchrome, m->zone[0], m->zone[1], m->zone[2] };
        for (uint32_t i = 0; i < 6u; i++) { if (ar_luma(c[i]) < ar_luma(lo)) lo = c[i]; if (ar_luma(c[i]) > ar_luma(hi)) hi = c[i]; }
        a->stop[0] = lo; a->stop[1] = tg_mix(lo, hi, 1u, 3u); a->stop[2] = tg_mix(lo, hi, 2u, 3u); a->stop[3] = hi; a->n = 4u; a->flat = 1u;
    } else {                                       /* background, accent and text, smoothly */
        a->stop[0] = m->bg; a->stop[1] = accent; a->stop[2] = m->text; a->n = 3u; a->flat = 0u;
        for (uint32_t i = 1; i < 3u; i++)
            for (uint32_t k = i; k && ar_luma(a->stop[k]) < ar_luma(a->stop[k - 1u]); k--) { const uint16_t s = a->stop[k]; a->stop[k] = a->stop[k - 1u]; a->stop[k - 1u] = s; }
    }
    return 1;
}
TG_FN void ar_begin(ar_t *a) { a->lo = 255u; a->hi = 0u; }
TG_FN void ar_see(ar_t *a, uint16_t c)
{
    const uint32_t l = ar_luma(c);
    if (c && l < a->lo) a->lo = l;                 /* black entries are usually unused ones: they must not set the floor */
    if (l > a->hi) a->hi = l;
}
TG_FN uint16_t ar_map(const ar_t *a, uint16_t c)
{
    const uint32_t l = ar_luma(c);
    uint32_t x = l <= a->lo || a->hi <= a->lo ? (a->hi <= a->lo ? l * 257u : 0u) : l >= a->hi ? 65535u : (l - a->lo) * 65535u / (a->hi - a->lo);
    x = ar_sqrt(x * ar_sqrt(x << 16));             /* x to the power 0.75 (both in 0..65535): lifts the shadows */
    if (x > 65535u) x = 65535u;
    if (a->flat) { const uint32_t i = x * a->n >> 16; return a->stop[i]; }
    const uint32_t pos = x * (a->n - 1u), i = pos >> 16;
    return i + 1u >= a->n ? a->stop[a->n - 1u] : tg_mix(a->stop[i], a->stop[i + 1u], (pos & 0xFFFFu) >> 8, 256u);
}
#endif
