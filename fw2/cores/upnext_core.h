// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The temporary "Up next" list (docs/specs/features/playback/UPNEXT_QUEUE_SPEC.md): up to 256 library track ids played before the main queue goes on, consumed as they play. PURE, host-tested by
 * sim/test_p2_upnext.py. `front` counts the "play next" entries at the head, so several of them play in the order they were asked for, ahead of what was added with "add to queue". */
#ifndef UPNEXT_CORE_H
#define UPNEXT_CORE_H
#include <stdint.h>
#define UN_MAX 256u
typedef struct { uint16_t n, front; uint16_t id[UN_MAX]; } un_t;

static inline void un_clear(un_t *u) { u->n = 0; u->front = 0; }
/* 1 = added; 0 = the list is full. next = 1: after the earlier "play next" entries; 0: at the end. */
static inline int un_add(un_t *u, uint16_t id, int next)
{
    if (u->n >= UN_MAX) return 0;
    const uint32_t at = next ? u->front : u->n;
    for (uint32_t i = u->n; i > at; i--) u->id[i] = u->id[i - 1u];
    u->id[at] = id; u->n++;
    if (next) u->front++;
    return 1;
}
static inline void un_remove(un_t *u, uint32_t i)
{
    if (i >= u->n) return;
    for (uint32_t k = i; k + 1u < u->n; k++) u->id[k] = u->id[k + 1u];
    u->n--;
    if (i < u->front) u->front--;
}
/* drop the first k entries (playing the k-th now) */
static inline void un_drop(un_t *u, uint32_t k) { while (k-- && u->n) un_remove(u, 0); }
/* the head, removed; the list must not be empty */
static inline uint16_t un_take(un_t *u) { const uint16_t id = u->id[0]; un_remove(u, 0); return id; }
/* moves entry i one place up (d < 0) or down; -> where it is now. A moved list no longer keeps a "play next" group apart. */
static inline uint32_t un_move(un_t *u, uint32_t i, int d)
{
    if (i >= u->n || (d < 0 && !i) || (d > 0 && i + 1u >= u->n)) return i;
    const uint32_t j = d < 0 ? i - 1u : i + 1u;
    const uint16_t t = u->id[i]; u->id[i] = u->id[j]; u->id[j] = t;
    u->front = 0;
    return j;
}
#endif
