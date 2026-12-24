// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/cue_seg_core.h -- the segment of a cue track inside its file: where it starts and ends, and how the transport stays inside it.
 *
 * A cue track is a track of the library index whose record has the CUE flag: `{start, end}` in source pairs at the file's own rate, `end` 0 = to the end of the file
 * (docs/specs/features/library/MEDIA_LIBRARY_0.4_SPEC.md section 17). This is the pure part of the transport that plays one (docs/specs/features/library/CUE_CHAPTERS_SCOPE.md
 * sections 5.3 and 6): no registers, no clock, no libc. A plain track is the same record with `cue` 0: it starts at 0, ends where the file ends, and every function here then
 * does exactly what the transport did before.
 *
 *   positions    the transport counts ABSOLUTE pairs of the file; everything the player shows and sends is RELATIVE to the track's start (cseg_rel / cseg_abs), so the Now Playing
 *                clock and bar, the scrub (scrub_core.h, unchanged) and MPA_SEEK_ABS need no idea that a track is a segment;
 *   the end      a segment that the next queue entry does NOT continue is cut at its end (cseg_cap); one that it DOES continue (same file, next.start == this end) is not cut:
 *                the decoder runs on, the pairs are accounted to the next track from there (cseg_take / cseg_advance): no re-open, no seek, no gap, no fade;
 *   the seeks    a relative seek and an absolute one are held inside the segment (cseg_seek_rel, cseg_seek_abs): never before its start, never past its end minus one second,
 *                and a forward seek past the end does not wrap to the start of the FILE (a plain track still wraps to its own start, as before). */
#ifndef CUE_SEG_CORE_H
#define CUE_SEG_CORE_H
#include <stdint.h>
#include "queue_core.h"

typedef struct {
    uint32_t start, end;          /* the index's marks, absolute source pairs; end 0 = to the file end (a plain track: 0, 0) */
    uint32_t total;               /* the file's length in pairs, 0 while it is not known (before the decoder has read the stream info) */
    uint32_t lim;                 /* the effective end: `end` held to the file's length, else the file's length; 0 while neither is known */
    uint32_t pos;                 /* the source position of the next pair to be put on the timeline */
    uint8_t  cue;                 /* this track is a cue segment */
    uint8_t  cont;                /* the queue's next entry continues it without a seam (cseg_peek) */
} cseg_t;

/* A new track: `cue` says the index marks are meaningful. The length of the file is set later (cseg_total) when it is known. */
static inline void cseg_begin(cseg_t *c, uint32_t cue, uint32_t start, uint32_t end)
{
    c->cue = cue ? 1u : 0u; c->start = cue ? start : 0u; c->end = cue ? end : 0u; c->total = 0u; c->lim = c->end; c->pos = c->start; c->cont = 0u;
}

/* The file's length is known. A cue end past it is held to it. */
static inline void cseg_total(cseg_t *c, uint32_t total)
{
    c->total = total;
    c->lim = (c->end && (!total || c->end <= total)) ? c->end : total;
}

/* A cue segment must start inside the file. (A plain track is always valid.) */
static inline int cseg_valid(const cseg_t *c) { return !c->cue || !c->total || c->start < c->total; }

static inline uint32_t cseg_len(const cseg_t *c) { return c->lim > c->start ? c->lim - c->start : 0u; }          /* the segment's length in pairs; 0 = not known */
static inline uint32_t cseg_abs(const cseg_t *c, uint32_t rel) { const uint32_t a = c->start + rel; return a < c->start ? 0xFFFFFFFFu : a; }
static inline uint32_t cseg_rel(const cseg_t *c, uint32_t abs) { return abs > c->start ? abs - c->start : 0u; }

/* The last position a seek may land on: one second (`rate` pairs) before the end, never before the start (the file's own end for a plain track). */
static inline uint32_t cseg_last(const cseg_t *c, uint32_t rate)
{
    const uint32_t t = c->lim > rate ? c->lim - rate : 0u;
    return t < c->start ? c->start : t;
}

/* Where an absolute seek to `rel` (relative to the track's start) lands, in absolute pairs. */
static inline uint32_t cseg_seek_abs(const cseg_t *c, uint32_t rel, uint32_t rate)
{
    uint32_t t = cseg_abs(c, rel);
    if (c->lim && (t >= c->lim || c->lim - t <= rate)) t = cseg_last(c, rate);
    return t < c->start ? c->start : t;
}

/* Where a relative seek of `secs` from the heard position `cur` (absolute) lands. A plain track: forward past the end wraps to the start, backward past the start stops at 0
 * (the transport's rule so far). A cue segment: held inside the segment at both ends. */
static inline uint32_t cseg_seek_rel(const cseg_t *c, uint32_t cur, int32_t secs, uint32_t rate)
{
    uint32_t t;
    if (secs >= 0) {
        t = cur + (uint32_t)secs * rate;
        if (c->lim && (t >= c->lim || c->lim - t <= rate)) t = c->cue ? cseg_last(c, rate) : 0u;
    } else {
        const uint32_t d = (uint32_t)(-secs) * rate;
        t = (cur < c->start || d > cur - c->start) ? c->start : cur - d;
    }
    return t;
}

/* Of `np` pairs a decoder call delivers, starting at absolute position `at`, how many may be staged: all of them, unless the segment ends here and the next entry does not
 * continue it, in which case none past its end. */
static inline uint32_t cseg_cap(const cseg_t *c, uint32_t at, uint32_t np)
{
    if (!c->cue || c->cont || !c->lim) return np;
    return at >= c->lim ? 0u : (np > c->lim - at ? c->lim - at : np);
}

/* Of `n` committed pairs, how many belong to this segment (all of them for a plain track); the position moves on by them. */
static inline uint32_t cseg_take(cseg_t *c, uint32_t n)
{
    uint32_t k = n;
    if (c->cue && c->lim) k = c->pos >= c->lim ? 0u : (n > c->lim - c->pos ? c->lim - c->pos : n);
    c->pos += k;
    return k;
}

/* Every pair of the segment has been accounted. */
static inline int cseg_done(const cseg_t *c) { return c->cue && c->lim && c->pos >= c->lim; }

/* What the transport asks the library (stream/library.c): the marks of a track id (1 = a cue track), and whether two ids are tracks of one file. */
typedef int (*cseg_lookup_fn)(void *ctx, uint32_t id, uint32_t *start, uint32_t *end);
typedef int (*cseg_same_fn)(void *ctx, uint32_t a, uint32_t b);

/* Does the queue's next entry continue this segment? Only a cue segment with an end, whose next entry (without a wrap, and not repeat-one: those are another track) is a cue
 * track of the same file that starts exactly there. Up next comes first: with an entry waiting or playing, nothing continues. */
static inline int cseg_peek(const cseg_t *c, const queue_t *q, cseg_lookup_fn lk, cseg_same_fn same, void *ctx)
{
    if (!c->cue || !c->end || c->lim != c->end || !q->n || q->repeat == RPT_ONE || q->pos + 1u >= q->n || q->over1 || (q->up && q->up->n)) return 0;
    uint32_t s = 0u, e = 0u;
    const uint32_t cur = q->ids[q->pos], nx = q->ids[q->pos + 1u];
    return lk(ctx, nx, &s, &e) && s == c->end && same(ctx, cur, nx);
}

/* The segment's last pair has been accounted. If the next entry continues it (asked again now: the queue may have changed), the queue moves on, the next entry's marks become the
 * segment (the position stays) and its id is returned; otherwise Q_NONE and nothing changes. */
static inline uint16_t cseg_advance(cseg_t *c, queue_t *q, cseg_lookup_fn lk, cseg_same_fn same, void *ctx)
{
    uint32_t s = 0u, e = 0u;
    if (!cseg_peek(c, q, lk, same, ctx)) return Q_NONE;
    const uint16_t nx = queue_next(q, 1);
    if (nx == Q_NONE || !lk(ctx, nx, &s, &e)) return Q_NONE;                    /* cannot happen after a successful peek */
    c->start = s; c->end = e; cseg_total(c, c->total);
    c->cont = (uint8_t)cseg_peek(c, q, lk, same, ctx);
    return nx;
}
#endif
