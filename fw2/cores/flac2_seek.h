// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/flac2_seek.h -- the SEEKTABLE and seeking without or between its points (part of the FLAC decoder core: fw2/cores/flac2_core.h includes every part). */
#ifndef FLAC2_SEEK_H
#define FLAC2_SEEK_H
#include "flac2_open.h"
/* ---- the SEEKTABLE (RFC 9639 section 8.5): 18-byte points { u64 first sample, u64 byte offset from the first frame, u16 samples in the frame }, placeholders (sample all ones) last ---- */
/* The last real point whose first sample is <= target. Returns 1 and fills the outputs, or 0 when there is none (no table, or the target precedes the first point's sample: use the first frame). */
static inline int f2_seekpoint(const uint8_t *tab, uint32_t points, uint32_t target, uint32_t *sample, uint32_t *offset, uint32_t *samples)
{
    int found = 0; uint32_t lo = 0, hi = points;                                   /* binary search over the real (non-placeholder) prefix; entries past 32 bits count as "after the target" */
    while (lo < hi) {
        uint32_t mid = (lo + hi) / 2u; const uint8_t *e = tab + 18u * mid;
        if (bytes_ld32be(e) != 0u) { hi = mid; continue; }                                 /* a sample number of 2^32 or more, or a placeholder (all ones) */
        uint32_t smp = bytes_ld32be(e + 4);
        if (smp <= target && bytes_ld32be(e + 8) == 0u) { lo = mid + 1u; found = 1; *sample = smp; *offset = bytes_ld32be(e + 12); *samples = ((uint32_t)e[16] << 8) | e[17]; }
        else hi = mid;
    }
    return found;
}


/* ---- seeking without (or between) seek-table points: interpolate, probe, bracket (spec 5.7) ----
 * Offsets are bytes from the first frame. The bracket [lo, hi): lo is a frame start whose first sample is <= target (offset 0 / sample 0 to begin with, or a seek-table point), hi a frame start (or the
 * end of the audio) beyond the target. Each probe reads a window at the guess, takes the first plausible frame header in it (CRC-8, STREAMINFO match, the stream's blocking strategy, a start sample
 * strictly inside the bracket -- a false sync word carries a random number and fails that), and either lands (the frame holds the target) or shrinks the bracket. The caller then decodes from the found
 * frame with a recovery decoder whose timeline is unknown (f2_rec_*, no f2_rec_set_timeline): the first VERIFIED frame sets the timeline, and the pairs before the target are discarded. */
enum { F2_SEEK_CONT = 0, F2_SEEK_DONE = 1, F2_SEEK_FAIL = 2 };
#define F2_SEEK_WIN 4096u                                               /* bytes the caller reads per probe */
#define F2_SEEK_MAXPROBES 64u
typedef struct {
    uint32_t target, lo_off, lo_s, hi_off, hi_s, ceil, probe, run_start, found_off, found_s;
    uint32_t probes, avg_frame; uint8_t state; int8_t want_var;
} f2_seek_t;
static inline uint32_t f2_muldiv_approx(uint32_t a, uint32_t b, uint32_t c)       /* a*b/c in 32-bit arithmetic (a probe guess needs no more precision): c is brought under 2^16, then the product is built from 16-bit halves of b */
{
    while (c >> 16) { a >>= 1; c >>= 1; }
    if (c == 0u) return 0u;
    if (a > c) a = c;                                                           /* (a <= c in every use: a fraction of the span) */
    uint32_t q = (a << 16) / c;                                                 /* the fraction a/c in 16.16 */
    return (b >> 16) * q + (((b & 0xFFFFu) * q) >> 16);
}/* Chooses the next probe offset p with lo_off < p < ceil (ceil <= hi_off bounds where an undiscovered frame start can still be). Returns 0 when there is no room left. */
static inline int f2_seek_aim(f2_seek_t *k)
{
    if (k->ceil <= k->lo_off + 1u) return 0;
    uint32_t p;
    if (k->hi_off - k->lo_off <= F2_SEEK_WIN) p = k->lo_off + 1u;                  /* a bracket the size of a window: read right after the frame we know and walk forward through its successors */
    else {
        uint32_t d = k->target - k->lo_s, span_s = k->hi_s - k->lo_s, span_o = k->hi_off - k->lo_off;
        p = k->lo_off + f2_muldiv_approx(d, span_o, span_s ? span_s : 1u);
        uint32_t back = span_s ? f2_muldiv_approx(k->avg_frame, span_o, span_s) : 0u;   /* aim one average frame early, so the first header found is the frame BEFORE or AT the target */
        p = p > back ? p - back : 0u;
        if (k->probes >= 4u && k->probes % 3u == 0u) p = k->lo_off + (k->ceil - k->lo_off) / 2u;   /* every third probe a plain bisection: the range at least halves, whatever the bitrate does */
    }
    if (p <= k->lo_off) p = k->lo_off + 1u;
    if (p >= k->ceil) p = k->ceil - 1u;
    k->probe = p; return 1;
}
/* total_samples: STREAMINFO's count (0 = unknown: the seek fails and the caller plays from the start). (lo_off, lo_s): a known frame start at or before the target, (0, 0) if none. audio_bytes: bytes from
 * the first frame to the end of the file. */
static inline int f2_seek_begin(f2_seek_t *k, const f2_info_t *si, uint32_t target, uint32_t total_samples, uint32_t audio_bytes, uint32_t lo_off, uint32_t lo_s, int want_var)
{
    uint8_t *z = (uint8_t *)k; for (uint32_t i = 0; i < sizeof *k; i++) z[i] = 0;
    k->want_var = (int8_t)want_var; k->avg_frame = si->max_bs ? si->max_bs : 4096u;
    if (total_samples == 0u || audio_bytes < 2u) { k->state = F2_SEEK_FAIL; return F2_SEEK_FAIL; }
    if (target >= total_samples) target = total_samples - 1u;
    k->target = target; k->lo_off = lo_off; k->lo_s = lo_s; k->hi_off = audio_bytes; k->hi_s = total_samples; k->ceil = audio_bytes;
    k->found_off = lo_off; k->found_s = lo_s;
    if (lo_s > target || !f2_seek_aim(k)) { k->state = F2_SEEK_DONE; return F2_SEEK_DONE; }
    return F2_SEEK_CONT;
}
/* Feed the window read at the probe offset (k->probe), `avail` bytes (up to F2_SEEK_WIN; fewer at the end of the file). One window is walked as far as it goes: every plausible header in it is classified
 * -- wholly before the target moves the lower bound up and the walk continues, the frame holding the target ends the search, wholly after ends the window. */
static inline int f2_seek_feed(f2_seek_t *k, const f2_info_t *si, const uint8_t *win, uint32_t avail)
{
    if (k->state != F2_SEEK_CONT) return (int)k->state;
    uint32_t from = 0; int progressed = 0; k->probes++;
    for (;;) {
        uint32_t off = 0; f2_fh_t h; uint32_t smp;
        if (f2_find_frame(win, avail, from, si, k->want_var, 0, &off) != F2_OK) break;
        if (f2_frame_header(win + off, avail - off, si, &h) != F2_OK || f2_frame_sample(si, &h, &smp) <= 0) { from = off + 1u; continue; }
        uint32_t aoff = k->probe + off;
        if (smp < k->lo_s || smp >= k->hi_s || aoff <= k->lo_off || aoff >= k->hi_off) { from = off + 1u; continue; }         /* implausible: a false sync */
        if (smp <= k->target && k->target < smp + h.bs) { k->found_off = aoff; k->found_s = smp; k->state = F2_SEEK_DONE; return F2_SEEK_DONE; }
        if (smp + h.bs <= k->target) { k->lo_off = aoff; k->lo_s = smp; k->found_off = aoff; k->found_s = smp; progressed = 1; from = off + 1u; continue; }   /* wholly before the target */
        k->hi_off = aoff; k->hi_s = smp; progressed = 1; break;                                                               /* wholly after */
    }
    if (k->ceil > k->hi_off) k->ceil = k->hi_off;
    if (!progressed) {                                                  /* nothing usable in this window: step on, or, at the end of the range, look EARLIER (the frame starts before where this run began) */
        if (k->run_start == 0u) k->run_start = k->probe;
        uint32_t nxt = k->probe + (avail > 32u ? avail - 16u : 1u);
        if (nxt < k->ceil) { k->probe = nxt; return F2_SEEK_CONT; }
        k->ceil = k->run_start; k->run_start = 0u;
    } else k->run_start = 0u;
    if (k->probes >= F2_SEEK_MAXPROBES || !f2_seek_aim(k)) { k->state = F2_SEEK_DONE; return F2_SEEK_DONE; }    /* decode forward from the last frame known to precede the target */
    return F2_SEEK_CONT;
}
#endif
