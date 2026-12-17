// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/chapters_core.h -- the chapters of a track (ID3v2 CHAP, docs/specs/features/library/CUE_CHAPTERS_SCOPE.md section 5.5): the CHAPTERS list (a windowed list that is as fast for 16,384
 * chapters as for 5: it moves a selection and a window, and only the rows of the window are ever asked for) and "which chapter is this position in" for Now Playing (a binary search, remembered
 * until the position leaves the chapter, so a playing track costs nothing per frame). Pure: the table is reached through one callback. Host-tested (sim/test_p2_chapters.py). */
#ifndef CHAPTERS_CORE_H
#define CHAPTERS_CORE_H
#include <stdint.h>
#define CH_NONE 0xFFFFFFFFu

/* The start (source pairs) of chapter index k: the index counts across the whole library, a track's chapters are first .. first + n - 1. */
typedef uint32_t (*ch_start_fn)(void *ctx, uint32_t k);


/* ---- the list ---- */
typedef struct { uint32_t first, n, sel, top; uint8_t rows; } chl_t;
static inline void chl_fix(chl_t *c)
{
    if (!c->n) { c->sel = c->top = 0; return; }
    if (c->sel >= c->n) c->sel = c->n - 1u;
    if (c->sel < c->top) c->top = c->sel;
    if (c->sel >= c->top + c->rows) c->top = c->sel + 1u - c->rows;
    const uint32_t maxtop = c->n > c->rows ? c->n - c->rows : 0u;
    if (c->top > maxtop) c->top = maxtop;
}
/* Opens the list on a track's chapters with chapter `sel` (0-based within the track) selected. */
static inline void chl_open(chl_t *c, uint32_t first, uint32_t n, uint32_t rows, uint32_t sel)
{
    c->first = first; c->n = n; c->rows = (uint8_t)rows; c->sel = sel; c->top = 0; chl_fix(c);
}
static inline void chl_move(chl_t *c, int delta)                 /* wraps both ways */
{
    if (!c->n) return;
    if (delta > 0) c->sel = c->sel + 1u >= c->n ? 0u : c->sel + 1u; else c->sel = c->sel == 0u ? c->n - 1u : c->sel - 1u;
    chl_fix(c);
}
static inline void chl_page(chl_t *c, int dir)                   /* a page at a time, stopping at the ends */
{
    if (!c->n) return;
    if (dir > 0) c->sel = c->sel + c->rows >= c->n ? c->n - 1u : c->sel + c->rows; else c->sel = c->sel < c->rows ? 0u : c->sel - c->rows;
    chl_fix(c);
}
/* The start of the selected chapter (what A plays from). */
static inline uint32_t chl_sel_start(const chl_t *c, ch_start_fn st, void *ctx) { return c->n ? st(ctx, c->first + c->sel) : 0u; }
/* The library footer's "Y CHAPTERS" hint: shown only while the highlighted row is a track that has chapters.
 * has_ch[i] describes visible row i; sel is the list index of the highlighted row, top that of the first visible row. */
static inline int ch_hint(const uint8_t *has_ch, uint32_t n, uint32_t top, uint32_t sel)
{
    return sel >= top && sel - top < n && has_ch[sel - top] != 0;
}

/* ---- the chapter being heard ---- */
typedef struct { uint32_t id, first, n, cur, lo, hi; uint8_t ok; } chn_t;     /* cur = index within the track, [lo, hi) its span in source pairs; ok = the cache answers */

/* The chapter of `n` chapters from `first` that holds `pos`: the last one that starts at or before it; CH_NONE before the first one starts. Binary search. */
static inline uint32_t ch_find(uint32_t first, uint32_t n, uint32_t pos, ch_start_fn st, void *ctx)
{
    if (!n || st(ctx, first) > pos) return CH_NONE;
    uint32_t lo = 0, hi = n;                                      /* the answer is in [lo, hi): st(lo) <= pos, and st(hi) > pos or hi == n */
    while (hi - lo > 1u) { const uint32_t mid = lo + (hi - lo) / 2u; if (st(ctx, first + mid) <= pos) lo = mid; else hi = mid; }
    return lo;
}
/* Now Playing's lookup: the chapter holding `pos` of track `id`. Answers from the remembered span while the position stays in it (and the track is the same); otherwise searches again. */
static inline uint32_t chn_update(chn_t *c, uint32_t id, uint32_t first, uint32_t n, uint32_t pos, ch_start_fn st, void *ctx)
{
    if (c->ok && c->id == id && c->first == first && c->n == n && pos >= c->lo && pos < c->hi) return c->cur;
    const uint32_t k = ch_find(first, n, pos, st, ctx);
    c->id = id; c->first = first; c->n = n; c->ok = 1;
    if (k == CH_NONE) { c->cur = CH_NONE; c->lo = 0; c->hi = n ? st(ctx, first) : 0xFFFFFFFFu; return CH_NONE; }       /* before the first chapter: valid until it starts */
    c->cur = k; c->lo = st(ctx, first + k); c->hi = k + 1u < n ? st(ctx, first + k + 1u) : 0xFFFFFFFFu;
    return k;
}
#endif
