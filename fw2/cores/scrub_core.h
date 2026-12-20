// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/scrub_core.h -- Now Playing seek by scrubbing: a held Left/Right moves a virtual position along the track, and ONE seek goes to it on release.
 *
 * Why: the old hold made a real seek (mute, flush, reopen the stream, pre-roll, fade in) four times a second, which starves the SD stream and drops requests that arrive
 * before the previous one has settled. Here nothing touches the decoder while the key is down; the bar and the clock follow `scrub_pos()`, and the transport is asked once.
 * Spec: docs/specs/features/playback/SCRUB_SEEK_SPEC.md. Pure: no registers, no clock (the caller passes elapsed milliseconds), integer maths only (no float on this CPU).
 *
 * Time unit: milliseconds of TRACK time (a uint32 holds 49 days). Speeds are milliseconds of track per second of real time. Three parts:
 *   1. scrub_t      begin (the step jump), tick (the velocity curve), commit target. The step jump happens at begin, so a short hold shows its result at once.
 *   2. scrub_ms_to_pairs  milliseconds to sample pairs without a 64-bit multiply.
 *   3. seek_req_t   a one-slot, latest-wins seek request that survives a transport that is not ready yet (the old code dropped it and counted `seek_ign`). */
#ifndef SCRUB_CORE_H
#define SCRUB_CORE_H
#include <stdint.h>

#define SCRUB_HOLD_MS     400u        /* a key held this long is no longer a track-change tap: the scrub begins (and the step jump is applied) */
#define SCRUB_DELAY_MS    600u        /* after the begin, the position stays at the step jump this long; then it starts to move (so a short hold is a pure step) */
#define SCRUB_RAMP_MS     3000u       /* from first movement, the speed climbs from SCRUB_VMIN to the track's own top speed in this time */
#define SCRUB_VMIN        5000u       /* ms of track per second at first movement: 5 s of track per second */
#define SCRUB_VFLOOR      10000u      /* the lowest top speed: a short track never crawls (10 s per second) */
#define SCRUB_VCAP        8000000u    /* the highest top speed: 8000 s per second (keeps speed * dt inside 32 bits) */
#define SCRUB_CROSS_DIV   8u          /* top speed = track length / 8: at full speed any track is crossed in about 8 s */
#define SCRUB_DT_MAX      250u        /* a tick longer than this (a stalled frame) is counted as this long, so one slow frame cannot throw the position */
#define SCRUB_STEP_DIV    8u          /* the step jump is at most track length / 8 (a 70 s track jumps 8.75 s at most, not 30 s) */
#define SCRUB_STEP_MIN    3000u       /* ... but the cap is never below 3 s */
#define SCRUB_END_MS      1000u       /* a scrub never goes past the end minus this: it parks 1 s before the end (the commit is then a normal seek) */

/* Settings > PLAYBACK > SEEK STEP: the jump of a short hold, in seconds (the menu text is cores/menupages_core.h mg_sk_opt: 10 S, 30 S, 60 S, 120 S). */
static const uint16_t scrub_step_s[4] = { 10u, 30u, 60u, 120u };

typedef struct {
    uint32_t total;                   /* track length, ms */
    uint32_t pos;                     /* the virtual position, ms */
    uint32_t held;                    /* ms since begin */
    uint32_t vmax;                    /* this track's top speed, ms per s */
    uint32_t acc;                     /* fractional carry of speed * dt / 1000 */
    uint8_t  dir;                     /* 1 forward, 0 backward */
    uint8_t  octs;                    /* octaves between SCRUB_VMIN and vmax, rounded up (>= 1) */
} scrub_t;

/* 2^(k/32) in Q16, k = 0..32. */
static const uint32_t scrub_exp2_tab[33] = {
    65536, 66971, 68438, 69936, 71468, 73032, 74632, 76266, 77936, 79642, 81386, 83169, 84990, 86851, 88752, 90696, 92682,
    94711, 96785, 98905, 101070, 103283, 105545, 107856, 110218, 112631, 115098, 117618, 120194, 122825, 125515, 128263, 131072 };

/* The highest position a scrub may reach: the end minus SCRUB_END_MS (0 for a track shorter than that). */
static inline uint32_t scrub_last(uint32_t total) { return total > SCRUB_END_MS ? total - SCRUB_END_MS : 0u; }

/* pos moved by `d` ms forward (dir 1) or backward, held to 0 .. scrub_last(total), in unsigned arithmetic (no overflow, no 64-bit). */
static inline uint32_t scrub_move(uint32_t pos, uint32_t d, uint32_t dir, uint32_t total)
{
    const uint32_t hi = scrub_last(total);
    if (dir) { const uint32_t p = pos + d; return (p < pos || p > hi) ? hi : p; }
    return d > pos ? 0u : (pos - d > hi ? hi : pos - d);
}

/* This track's top speed, ms per s: length / 8, never below the floor nor above the cap. */
static inline uint32_t scrub_vmax(uint32_t total)
{
    uint32_t v = total / SCRUB_CROSS_DIV;
    return v < SCRUB_VFLOOR ? SCRUB_VFLOOR : (v > SCRUB_VCAP ? SCRUB_VCAP : v);
}

/* The speed t ms after the first movement: SCRUB_VMIN * 2^(t * octs / SCRUB_RAMP_MS), a geometric climb, reaching vmax at the end of the ramp (clamped to it). */
static inline uint32_t scrub_speed(const scrub_t *s, uint32_t t)
{
    if (t >= SCRUB_RAMP_MS) return s->vmax;
    const uint32_t e = (t * s->octs * 256u) / SCRUB_RAMP_MS;          /* octaves in Q8 */
    const uint32_t k = (e & 255u) >> 3, f = e & 7u;                   /* table slot and the 3 bits between two slots */
    const uint32_t m = scrub_exp2_tab[k] + (((scrub_exp2_tab[k + 1u] - scrub_exp2_tab[k]) * f) >> 3);
    const uint32_t v = ((SCRUB_VMIN * m) >> 16) << (e >> 8);
    return v > s->vmax ? s->vmax : v;
}

/* Start a scrub from the heard position `pos` ms of a track `total` ms long, going `dir` (1 forward, 0 backward). The step jump (`step` ms, the SEEK STEP setting) is applied here. */
static inline void scrub_begin(scrub_t *s, uint32_t pos, uint32_t total, uint32_t dir, uint32_t step)
{
    uint32_t r;
    s->total = total; s->dir = dir ? 1u : 0u; s->held = 0u; s->acc = 0u; s->vmax = scrub_vmax(total);
    for (s->octs = 1u, r = SCRUB_VMIN * 2u; r < s->vmax; r <<= 1) s->octs++;     /* ceil(log2(vmax / vmin)), at least 1 */
    if (total) { uint32_t cap = total / SCRUB_STEP_DIV; if (cap < SCRUB_STEP_MIN) cap = SCRUB_STEP_MIN; if (step > cap) step = cap; }     /* a short track never jumps by most of its length */
    s->pos = scrub_move(pos, step, dir, total);
}

/* Advance by dt ms of real time; returns the new virtual position. Nothing moves until SCRUB_DELAY_MS after the begin. */
static inline uint32_t scrub_tick(scrub_t *s, uint32_t dt)
{
    if (dt > SCRUB_DT_MAX) dt = SCRUB_DT_MAX;
    uint32_t from = s->held;
    s->held += dt;
    if (s->held <= SCRUB_DELAY_MS) return s->pos;
    if (from < SCRUB_DELAY_MS) { dt = s->held - SCRUB_DELAY_MS; from = SCRUB_DELAY_MS; }    /* only the part of this tick after the delay moves */
    const uint32_t v = scrub_speed(s, from - SCRUB_DELAY_MS + dt / 2u);   /* the speed in the middle of the tick */
    s->acc += v * dt;                                                  /* v <= 8e6, dt <= 250: 2e9, plus a carry under 1000 */
    const uint32_t mv = s->acc / 1000u;
    s->acc -= mv * 1000u;
    s->pos = scrub_move(s->pos, mv, s->dir, s->total);
    return s->pos;
}

/* The position to seek to on release. */
static inline uint32_t scrub_pos(const scrub_t *s) { return s->pos; }

/* Milliseconds to sample pairs at `rate` pairs per second, exact, without a 64-bit multiply (3 h at 48 kHz stays inside 32 bits). */
static inline uint32_t scrub_ms_to_pairs(uint32_t ms, uint32_t rate) { return (ms / 1000u) * rate + ((ms % 1000u) * rate) / 1000u; }

/* Sample pairs to milliseconds at `rate` pairs per second (the floor), without a 64-bit multiply; 0 for an unknown rate. */
static inline uint32_t scrub_pairs_to_ms(uint32_t pairs, uint32_t rate) { return rate ? (pairs / rate) * 1000u + ((pairs % rate) * 1000u) / rate : 0u; }

/* ---- the Left/Right keys of Now Playing: tap, short hold, long hold, as a pure state machine (once per pass) ------------------------------ */
typedef struct {
    scrub_t  sc;
    uint32_t key, t0, last, rate, gen;      /* the held key bit, the press time and the last tick time (CPU cycles), the heard track's rate and generation */
    uint8_t  on, seeked;                    /* a scrub is running; this hold is no longer a tap */
} scrub_keys_t;
typedef struct { uint32_t tap, show, commit, pairs; } scrub_out_t;   /* tap: the key bit of a completed tap (change track); show: a scrub is running, `pairs` is where; commit: seek to `pairs` now */
typedef struct { uint32_t valid, pos, total, rate, gen; } scrub_np_t;  /* the heard track: position and length in source pairs */

/* keys/edge/rel: the pad now, its new presses and its releases; `lr` the Left|Right mask, `right` the Right bit; free_keys: Now Playing is up and neither Select nor Start is down;
 * now: CPU cycles, cyc_ms: cycles per millisecond; np: the heard track; step_ms: the SEEK STEP. A key held for SCRUB_HOLD_MS is never a tap, whether or not the track can scrub. */
static inline scrub_out_t scrub_keys(scrub_keys_t *g, uint32_t keys, uint32_t edge, uint32_t rel, uint32_t now, uint32_t cyc_ms, uint32_t free_keys,
                                        uint32_t lr, uint32_t right, const scrub_np_t *np, uint32_t step_ms)
{
    scrub_out_t o = { 0u, 0u, 0u, 0u };
    if (free_keys) {
        if (!g->key && (edge & lr)) { g->key = edge & lr; g->t0 = now; g->seeked = 0u; g->on = 0u; }
        if (g->key && (keys & g->key)) {
            if (!g->on && !g->seeked && (now - g->t0) / cyc_ms >= SCRUB_HOLD_MS) {
                g->seeked = 1u;
                if (np->valid && np->total && np->rate) {
                    scrub_begin(&g->sc, scrub_pairs_to_ms(np->pos, np->rate), scrub_pairs_to_ms(np->total, np->rate), (g->key & right) ? 1u : 0u, step_ms);
                    g->on = 1u; g->last = now; g->gen = np->gen; g->rate = np->rate;
                }
            } else if (g->on) {
                const uint32_t dt = (now - g->last) / cyc_ms;
                g->last += dt * cyc_ms;
                if (np->gen != g->gen) g->on = 0u;                                   /* the track changed under the scrub: forget it */
                else (void)scrub_tick(&g->sc, dt);
            }
        }
    }
    if (g->key && (rel & g->key)) {
        if (g->on && free_keys && np->gen == g->gen) { o.commit = 1u; o.pairs = scrub_ms_to_pairs(scrub_pos(&g->sc), g->rate); }
        else if (!g->seeked && free_keys) o.tap = g->key;
        g->on = 0u; g->key = 0u;
    } else if (g->key && (!(keys & g->key) || !free_keys)) { g->on = 0u; g->key = 0u; }          /* cancelled (another key, another view, the screen woke): nothing is sought */
    if (g->on) { o.show = 1u; o.pairs = scrub_ms_to_pairs(scrub_pos(&g->sc), g->rate); }
    return o;
}

/* ---- the length of a track the decoder cannot measure ------------------------------------------------------------------------------------------------------------------------- */
/* An MP3 with no Xing/Info tag and no gapless data has no length in the decoder (pairs_total 0), so the bar, the scrub and the seek had none either. The library knows the length in
 * whole seconds: `pairs` when the decoder has it, else secs * rate (the bar is right to about a second; the seek lands as the landing gate says, exact only on a constant-bitrate file).
 * 0 when neither is known. An MP3 never runs above 48 kHz and secs is 16 bits, so the product stays inside 32 bits. */
static inline uint32_t scrub_total_est(uint32_t pairs, uint32_t secs, uint32_t rate) { return pairs ? pairs : secs * rate; }

/* ---- after the release: keep showing the seek target until the seek has landed ------------------------------------------------------------------------------------------------ */
#define SCRUB_HOLD_NEAR_MS 2000u      /* the heard position is "there" when it is within this of the target */
#define SCRUB_HOLD_MAX_MS  3000u      /* give up showing the target after this long (a seek that never landed) */
typedef struct { uint32_t on, pos, gen, t0; } scrub_hold_t;
static inline void scrub_hold_start(scrub_hold_t *h, uint32_t pos, uint32_t gen, uint32_t now) { h->on = 1u; h->pos = pos; h->gen = gen; h->t0 = now; }
static inline void scrub_hold_stop(scrub_hold_t *h) { h->on = 0u; }
/* 1 while the target is still to be shown in place of the heard position `heard` (the track `gen`, `rate` pairs a second, `now` in cycles, `cyc_ms` cycles a millisecond);
 * clears itself when the seek has landed, the track changed or SCRUB_HOLD_MAX_MS passed. Without it the bar and clock jump back to the old heard position for the moment the seek takes. */
static inline uint32_t scrub_hold_active(scrub_hold_t *h, uint32_t heard, uint32_t rate, uint32_t gen, uint32_t now, uint32_t cyc_ms)
{
    if (!h->on) return 0u;
    const uint32_t d = heard > h->pos ? heard - h->pos : h->pos - heard;
    if (h->gen != gen || (rate && d < scrub_ms_to_pairs(SCRUB_HOLD_NEAR_MS, rate)) || (now - h->t0) / cyc_ms > SCRUB_HOLD_MAX_MS) h->on = 0u;
    return h->on;
}

/* ---- the one-slot seek request -------------------------------------------------------------------------------------------------------------------------------------- */
#define SEEK_REQ_TRIES 200u           /* polls to wait for a transport that is not ready before the request is given up (the caller counts it) */
typedef struct { uint32_t target; uint32_t tries; uint8_t pending; } seek_req_t;

static inline void seek_req_post(seek_req_t *r, uint32_t target) { r->target = target; r->tries = 0u; r->pending = 1u; }   /* a newer request replaces an older one */

/* Poll: returns 1 and the target when the request may be sent now (`ready`), 0 while it waits or when nothing is pending, -1 when it has waited too long and is dropped. */
static inline int seek_req_take(seek_req_t *r, uint32_t ready, uint32_t *target)
{
    if (!r->pending) return 0;
    if (ready) { r->pending = 0u; *target = r->target; return 1; }
    if (++r->tries > SEEK_REQ_TRIES) { r->pending = 0u; return -1; }
    return 0;
}
#endif
