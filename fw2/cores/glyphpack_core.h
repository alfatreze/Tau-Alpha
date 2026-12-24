// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Text beyond Latin-1 (goal 9.6, Japanese and Chinese): the glyph pack tools/tau_glyphpack.py writes ("TGLP"), UTF-8, and a cache of drawn glyphs in the off-screen stash.
 * A glyph is stored once as palette indices 0..15 (its coverage) and drawn in any colour by the engine's palette blit with a ramp from the background to the text colour, so no new hardware is
 * needed. Pure (sim/test_p2_glyphpack.py). */
#ifndef P2_GLYPHPACK_CORE_H
#define P2_GLYPHPACK_CORE_H
#include <stdint.h>
#ifndef GP_FN
#define GP_FN static inline
#endif
#define GP_CELL 16u
#define GP_HEAD 16u                                   /* "TGLP", version u16, bpp u8, cell u8, count u32, CRC-32 of everything after the header */
typedef struct { const uint8_t *base; uint32_t count, bpp, cell_bytes, len; } gp_t;

GP_FN uint32_t gp_le32(const uint8_t *p) { return (uint32_t)p[0] | (uint32_t)p[1] << 8 | (uint32_t)p[2] << 16 | (uint32_t)p[3] << 24; }
/* CRC-32 (the zlib one), four bits at a time */
GP_FN uint32_t gp_crc(const uint8_t *p, uint32_t n)
{
    static const uint32_t t[16] = { 0x00000000u, 0x1DB71064u, 0x3B6E20C8u, 0x26D930ACu, 0x76DC4190u, 0x6B6B51F4u, 0x4DB26158u, 0x5005713Cu,
                                    0xEDB88320u, 0xF00F9344u, 0xD6D6A3E8u, 0xCB61B38Cu, 0x9B64C2B0u, 0x86D3D2D4u, 0xA00AE278u, 0xBDBDF21Cu };
    uint32_t c = 0xFFFFFFFFu;
    for (uint32_t i = 0; i < n; i++) { c ^= p[i]; c = (c >> 4) ^ t[c & 15u]; c = (c >> 4) ^ t[c & 15u]; }
    return c ^ 0xFFFFFFFFu;
}
/* 1 = usable. Every offset is checked here, so gp_find never reads outside the pack; a damaged pack reads as no pack. */
GP_FN int gp_open(gp_t *g, const uint8_t *p, uint32_t len)
{
    g->count = 0;
    if (len < GP_HEAD || p[0] != 'T' || p[1] != 'G' || p[2] != 'L' || p[3] != 'P' || p[4] != 1u || p[5] || (p[6] != 1u && p[6] != 2u && p[6] != 4u) || p[7] != GP_CELL) return 0;
    const uint32_t n = gp_le32(p + 8), size = GP_CELL * GP_CELL * p[6] / 8u;
    if (n > (len - GP_HEAD) / (8u + size)) return 0;
    const uint32_t data = GP_HEAD + 8u * n;
    if (len != data + n * size || gp_crc(p + GP_HEAD, len - GP_HEAD) != gp_le32(p + 12)) return 0;
    for (uint32_t i = 0; i < n; i++) {
        const uint32_t off = gp_le32(p + GP_HEAD + 4u * n + 4u * i);
        if (off > len - data || len - data - off < size) return 0;
        if (i && gp_le32(p + GP_HEAD + 4u * i) <= gp_le32(p + GP_HEAD + 4u * (i - 1u))) return 0;      /* sorted: the search depends on it */
    }
    g->base = p; g->count = n; g->bpp = p[6]; g->cell_bytes = size; g->len = len;
    return 1;
}
/* the glyph's stored bytes, or 0 when the pack does not have the character */
GP_FN const uint8_t *gp_find(const gp_t *g, uint32_t cp)
{
    uint32_t lo = 0, hi = g->count;
    while (lo < hi) {
        const uint32_t mid = (lo + hi) / 2u, v = gp_le32(g->base + GP_HEAD + 4u * mid);
        if (v == cp) return g->base + GP_HEAD + 8u * g->count + gp_le32(g->base + GP_HEAD + 4u * g->count + 4u * mid);
        if (v < cp) lo = mid + 1u; else hi = mid;
    }
    return 0;
}
/* the i-th glyph in code point order, or 0: what a language file's two-byte codes name */
GP_FN const uint8_t *gp_at(const gp_t *g, uint32_t i)
{
    return i < g->count ? g->base + GP_HEAD + 8u * g->count + gp_le32(g->base + GP_HEAD + 4u * g->count + 4u * i) : 0;
}
/* 16 x 16 palette indices 0..15, row by row */
GP_FN void gp_expand(const gp_t *g, const uint8_t *cell, uint8_t *idx)
{
    const uint32_t bpp = g->bpp, max = (1u << bpp) - 1u;
    for (uint32_t i = 0; i < GP_CELL * GP_CELL; i++) {
        const uint32_t bit = i * bpp, v = (cell[bit >> 3] >> (8u - bpp - (bit & 7u))) & max;
        idx[i] = (uint8_t)(v * 15u / max);
    }
}
/* the palette that colours a glyph: entry 0 is the background, 15 the text colour */
GP_FN void gp_ramp(uint16_t fg, uint16_t bg, uint16_t *pal)
{
    for (uint32_t i = 0; i < 16u; i++) {
        const uint32_t r = ((uint32_t)(fg >> 11) * i + (uint32_t)(bg >> 11) * (15u - i) + 7u) / 15u;
        const uint32_t gr = ((uint32_t)((fg >> 5) & 63u) * i + (uint32_t)((bg >> 5) & 63u) * (15u - i) + 7u) / 15u;
        const uint32_t b = ((uint32_t)(fg & 31u) * i + (uint32_t)(bg & 31u) * (15u - i) + 7u) / 15u;
        pal[i] = (uint16_t)(r << 11 | gr << 5 | b);
    }
}
/* the next character of a UTF-8 string, 0 at its end; anything malformed is U+FFFD and one byte is consumed, so a bad string cannot stall or overrun */
GP_FN uint32_t gp_utf8(const char **s)
{
    const uint8_t *p = (const uint8_t *)*s;
    const uint32_t c = p[0];
    if (!c) return 0;
    uint32_t n, v, min;
    if (c < 0x80u) { *s += 1; return c; }
    if ((c & 0xE0u) == 0xC0u) { n = 1; v = c & 0x1Fu; min = 0x80u; }
    else if ((c & 0xF0u) == 0xE0u) { n = 2; v = c & 0x0Fu; min = 0x800u; }
    else if ((c & 0xF8u) == 0xF0u) { n = 3; v = c & 0x07u; min = 0x10000u; }
    else { *s += 1; return 0xFFFDu; }
    for (uint32_t i = 1; i <= n; i++) {
        if ((p[i] & 0xC0u) != 0x80u) { *s += 1; return 0xFFFDu; }
        v = v << 6 | (p[i] & 0x3Fu);
    }
    if (v < min || v > 0x10FFFFu || (v >= 0xD800u && v <= 0xDFFFu)) { *s += 1; return 0xFFFDu; }
    *s += n + 1u;
    return v;
}
/* ---- the cache of drawn glyphs: the least recently used slot is taken over. The slots are two free areas of the off-screen stash (the map is in gfx/gfx.h). ---- */
#define GC_SLOTS 190u
typedef struct { uint32_t tick, cp[GC_SLOTS], used[GC_SLOTS]; } gc_t;
GP_FN void gc_clear(gc_t *c) { c->tick = 1u; for (uint32_t i = 0; i < GC_SLOTS; i++) { c->cp[i] = 0; c->used[i] = 0; } }
/* -> the slot of `cp`. *fill = 1: the caller must write the glyph there; *evicted = 1: it held another character, so draw commands already queued may still read it (fence first). */
GP_FN uint32_t gc_get(gc_t *c, uint32_t cp, int *fill, int *evicted)
{
    uint32_t old = 0;
    for (uint32_t i = 0; i < GC_SLOTS; i++) {
        if (c->cp[i] == cp) { c->used[i] = c->tick++; *fill = 0; *evicted = 0; return i; }
        if (c->used[i] < c->used[old]) old = i;
    }
    *evicted = c->cp[old] != 0u; *fill = 1;
    c->cp[old] = cp; c->used[old] = c->tick++;
    return old;
}
/* where a slot is: 64 cells right of the cover art (columns 264..391, rows 400..527), then 126 right of the scope background (columns 112..399, rows 600..711) */
GP_FN void gc_slot_xy(uint32_t slot, uint32_t *x, uint32_t *y)
{
    if (slot < 64u) { *x = 264u + (slot % 8u) * GP_CELL; *y = 400u + (slot / 8u) * GP_CELL; }
    else { slot -= 64u; *x = 112u + (slot % 18u) * GP_CELL; *y = 600u + (slot / 18u) * GP_CELL; }
}
#endif
