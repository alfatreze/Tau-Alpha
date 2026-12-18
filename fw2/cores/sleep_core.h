// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/sleep_core.h -- the resume record that Pocket sleep carries (docs/specs/features/playback/SLEEP_RESUME_SPEC.md, decision D-S01). Pure: no registers. Host-tested (sim/test_p2_sleep.py).
 *
 * The Pocket's sleep is built on its "save state" commands: at sleep it reads a blob from the core, at wake it writes it back. TAU's blob is a small RECORD of what the player is doing: the
 * queue (how it was built, its order, the position in it), the track, the exact source pair, the transport state and a few settings. It lives in a 64-word RAM (tau_sleep_ctl.sv + tau_save_ram.sv at
 * bridge 0x40000000) that the CPU keeps current; the Pocket copies it out and in over the bridge. The blob is two GENERATIONS of 32 words (128 bytes each): the CPU writes the older one, the newest
 * valid one (magic, version, CRC, same bitstream, same library) wins, so a copy taken while the CPU writes is never trusted half written.
 * The CPU's words are little-endian as the MMIO window gives them.
 *
 * Words of one generation: 0 magic 'TSLP', 1 version | words << 8, 2 sequence, 3 CORE_VERSION, 4 library build id, 5 flags, 6 queue source (kind | parent << 8), 7 queue position | length << 16,
 * 8 shuffle seed, 9 shuffle anchor track (or SLEEP_NO_ANCHOR), 10 track id, 11 position in source pairs of the file (absolute, a cue track counts from its file start), 12 settings,
 * 13..30 reserved (zero), 31 CRC-32 of words 0..30. */
#ifndef SLEEP_CORE_H
#define SLEEP_CORE_H
#include <stdint.h>
#include "queue_core.h"
/* In the firmware (build.sh defines P2_COLD) these functions go to the cold image: only cold code calls them, and an out-of-line copy in the
 * hot text costs hot RAM (the heap-gap ratchet, tools/check_heap_gap.py). */
#ifndef SLEEP_FN
#if defined(P2_COLD) && P2_COLD
#define SLEEP_FN __attribute__((section(".cold_text"), noinline)) static
#else
#define SLEEP_FN static inline
#endif
#endif

#define SLEEP_MAGIC     0x54534C50u             /* 'TSLP' */
#define SLEEP_VERSION   1u
#define SLEEP_GEN_WORDS 32u
#define SLEEP_WORDS     64u                     /* two generations */
#define SLEEP_NO_ANCHOR 0xFFFFu
enum { SLF_STARTED = 1u, SLF_PLAYING = 2u, SLF_HELD = 4u, SLF_SHUFFLE = 8u, SLF_KEEP = 16u, SLF_EXACT = 32u };      /* flag bits; the repeat mode is bits 8..9 */

typedef struct {
    /* a track was started; the transport; repeat 0..2; shuffled; the shuffle kept the playing track first (anchor); the order is reproducible (no reshuffle at a wrap) */
    uint32_t started, playing, held, repeat, shuffle, keep, exact;
    uint32_t kind, parent, qpos, qn, seed, anchor;                   /* the queue: how it is rebuilt, position, length, seed, anchor */
    uint32_t id, pos;                                                /* the track and the source pair */
    uint32_t volume, rg_mode, rate_mode, sel_pitch, sel_stretch;     /* settings that change what is heard */
} sleep_rec_t;

SLEEP_FN uint32_t sleep_crc(const uint32_t *w, uint32_t n)
{
    uint32_t c = 0xFFFFFFFFu;
    for (uint32_t i = 0; i < n; i++)
        for (uint32_t b = 0; b < 32u; b += 8u) {
            c ^= (w[i] >> b) & 0xFFu;
            for (uint32_t k = 0; k < 8u; k++) c = (c >> 1) ^ (0xEDB88320u & (0u - (c & 1u)));
        }
    return ~c;
}

/* one generation (32 words) of record `r` with sequence number `seq` for this bitstream and library */
SLEEP_FN void sleep_encode(const sleep_rec_t *r, uint32_t seq, uint32_t core_version, uint32_t build_id, uint32_t *w)
{
    for (uint32_t i = 0; i < SLEEP_GEN_WORDS; i++) w[i] = 0u;
    w[0] = SLEEP_MAGIC; w[1] = SLEEP_VERSION | (SLEEP_GEN_WORDS << 8); w[2] = seq; w[3] = core_version; w[4] = build_id;
    w[5] = (r->started ? SLF_STARTED : 0u) | (r->playing ? SLF_PLAYING : 0u) | (r->held ? SLF_HELD : 0u) | (r->shuffle ? SLF_SHUFFLE : 0u)
         | (r->keep ? SLF_KEEP : 0u) | (r->exact ? SLF_EXACT : 0u) | ((r->repeat & 3u) << 8);
    w[6] = (r->kind & 0xFFu) | ((r->parent & 0xFFFFu) << 8);
    w[7] = (r->qpos & 0xFFFFu) | ((r->qn & 0xFFFFu) << 16);
    w[8] = r->seed; w[9] = r->anchor; w[10] = r->id; w[11] = r->pos;
    w[12] = (r->volume & 0xFFu) | ((r->rg_mode & 15u) << 8) | ((r->rate_mode & 3u) << 12) | ((r->sel_pitch & 15u) << 16) | ((r->sel_stretch & 15u) << 20);
    w[31] = sleep_crc(w, SLEEP_GEN_WORDS - 1u);
}

/* 1 and the record when the 32 words are a complete generation of THIS bitstream and library; *seq is its sequence number */
SLEEP_FN int sleep_decode(const uint32_t *w, uint32_t core_version, uint32_t build_id, sleep_rec_t *r, uint32_t *seq)
{
    if (w[0] != SLEEP_MAGIC || w[1] != (SLEEP_VERSION | (SLEEP_GEN_WORDS << 8))) return 0;
    if (w[31] != sleep_crc(w, SLEEP_GEN_WORDS - 1u)) return 0;
    if (w[3] != core_version || w[4] != build_id) return 0;
    const uint32_t f = w[5];
    r->started = (f & SLF_STARTED) != 0u; r->playing = (f & SLF_PLAYING) != 0u; r->held = (f & SLF_HELD) != 0u;
    r->shuffle = (f & SLF_SHUFFLE) != 0u; r->keep = (f & SLF_KEEP) != 0u; r->exact = (f & SLF_EXACT) != 0u;
    r->repeat = (f >> 8) & 3u;
    r->kind = w[6] & 0xFFu; r->parent = (w[6] >> 8) & 0xFFFFu; r->qpos = w[7] & 0xFFFFu; r->qn = w[7] >> 16;
    r->seed = w[8]; r->anchor = w[9]; r->id = w[10]; r->pos = w[11];
    r->volume = w[12] & 0xFFu; r->rg_mode = (w[12] >> 8) & 15u; r->rate_mode = (w[12] >> 12) & 3u; r->sel_pitch = (w[12] >> 16) & 15u; r->sel_stretch = (w[12] >> 20) & 15u;
    *seq = w[2];
    return 1;
}

/* the newest valid generation of the 64-word blob: 1 and the record, else 0. A sequence number that is ahead by less than 2^31 is newer (it wraps). */
SLEEP_FN int sleep_pick(const uint32_t *blob, uint32_t core_version, uint32_t build_id, sleep_rec_t *r, uint32_t *seq)
{
    sleep_rec_t a, b; uint32_t sa = 0, sb = 0;
    const int ka = sleep_decode(blob, core_version, build_id, &a, &sa);
    const int kb = sleep_decode(blob + SLEEP_GEN_WORDS, core_version, build_id, &b, &sb);
    if (ka && kb) { if ((int32_t)(sb - sa) > 0) { *r = b; *seq = sb; } else { *r = a; *seq = sa; } return 1; }
    if (ka) { *r = a; *seq = sa; return 1; }
    if (kb) { *r = b; *seq = sb; return 1; }
    return 0;
}

/* has anything changed that is worth writing at once (everything but the position, which is written on a timer) */
SLEEP_FN int sleep_differs(const sleep_rec_t *a, const sleep_rec_t *b)
{
    return a->started != b->started || a->playing != b->playing || a->held != b->held || a->repeat != b->repeat || a->shuffle != b->shuffle || a->keep != b->keep || a->exact != b->exact
        || a->kind != b->kind || a->parent != b->parent || a->qpos != b->qpos || a->qn != b->qn || a->seed != b->seed || a->anchor != b->anchor || a->id != b->id
        || a->volume != b->volume || a->rg_mode != b->rg_mode || a->rate_mode != b->rate_mode || a->sel_pitch != b->sel_pitch || a->sel_stretch != b->sel_stretch;
}

/* the player is already where the record says (the Pocket restored state into a core that never stopped): the same track within `slack` pairs.
 * Applying it would only jump back. */
SLEEP_FN int sleep_already(const sleep_rec_t *r, uint32_t cur_id, uint32_t cur_pos, uint32_t cur_started, uint32_t slack)
{
    if (!r->started || !cur_started || r->id != cur_id) return 0;
    const uint32_t d = r->pos > cur_pos ? r->pos - cur_pos : cur_pos - r->pos;
    return d <= slack;
}

/* Rebuild the queue of a record from its NATURAL order (`ids`, n tracks, built by the library for r->kind and r->parent) into `q`: apply the shuffle
 * exactly as it was made, find the playing track, set the repeat mode. 1 when the queue holds r->id at q->pos; 0 when the library no longer fits the record
 * (a different length, a track that is not there). With a reshuffle in between (r->exact == 0) the order may differ from what was heard, the playing track
 * is still found by id. */
SLEEP_FN int sleep_rebuild(queue_t *q, uint16_t *ids, uint32_t n, const sleep_rec_t *r)
{
    if (!n || n != r->qn) return 0;
    queue_set(q, ids, n);
    if (r->shuffle) {
        if (r->keep) {
            uint32_t a = 0; for (; a < n; a++) if (ids[a] == r->anchor) break;
            if (a == n) return 0;
            q->pos = a; queue_shuffle(q, r->seed, 1);
        } else queue_shuffle(q, r->seed, 0);
    }
    q->repeat = (uint8_t)r->repeat;
    uint32_t p = r->qpos;
    if (p >= n || ids[p] != (uint16_t)r->id) { for (p = 0; p < n; p++) if (ids[p] == (uint16_t)r->id) break; if (p == n) return 0; }
    q->pos = p;
    return 1;
}
#endif
