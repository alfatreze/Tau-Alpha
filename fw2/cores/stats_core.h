// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Play statistics rules (docs/specs/features/playback/PLAY_STATISTICS_SPEC.md section 2). PURE, host-tested by sim/test_p2_stats.py.
 * A track counts as PLAYED once it has been heard for half its length or 30 seconds, whichever comes first, in real time of audio output: scrubbing and seeking add nothing. A track left before that
 * is not counted (skips are dropped, owner 2026-12-22). */
#ifndef STATS_CORE_H
#define STATS_CORE_H
#include <stdint.h>
#define ST_PLAY_MS   30000u
#define ST_STEP_MAX  1000u                  /* a longer gap between two steps is not listening time we can vouch for */
#define ST_TOP       50u                    /* the length of MOST PLAYED and RECENT */
typedef struct { uint32_t id, pos, heard_ms, acc_ms; uint8_t on, counted; } st_t;       /* acc_ms: listened time not yet written to the file */

/* One step: the track heard, its position (samples at `rate`), whether audio is advancing, the time since the last step, its length in seconds (0 = unknown). 1 = this play counts, now.
 * A counted track that starts again from its first second is a new play (repeat one, or played again). */
static inline int st_step(st_t *s, uint32_t id, uint32_t pos, uint32_t rate, int playing, uint32_t dt_ms, uint32_t len_s)
{
    if (!s->on || id != s->id || (s->counted && pos < s->pos && pos < rate)) { s->on = 1; s->id = id; s->heard_ms = 0; s->counted = 0; }
    s->pos = pos;
    if (!playing) return 0;
    if (dt_ms > ST_STEP_MAX) dt_ms = ST_STEP_MAX;
    s->heard_ms += dt_ms; s->acc_ms += dt_ms;
    const uint32_t need = (len_s && len_s * 500u < ST_PLAY_MS) ? len_s * 500u : ST_PLAY_MS;
    if (s->counted || s->heard_ms < need) return 0;
    s->counted = 1;
    return 1;
}
/* Keeps the best `max` of the ids offered, highest key first; equal keys stay in the order offered. ids[] and keys[] hold n entries; -> the new n. */
static inline uint32_t st_top(volatile uint16_t *ids, volatile uint32_t *keys, uint32_t n, uint32_t max, uint32_t id, uint32_t key)
{
    if (n == max && key <= keys[n - 1u]) return n;
    uint32_t i = n < max ? n : max - 1u;
    for (; i && keys[i - 1u] < key; i--) { ids[i] = ids[i - 1u]; keys[i] = keys[i - 1u]; }
    ids[i] = (uint16_t)id; keys[i] = key;
    return n < max ? n + 1u : n;
}
#endif
