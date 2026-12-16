// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/flac2_open.h -- finding a frame, the sample timeline, recovery, and opening a file (ID3v2, fLaC, the metadata blocks) (part of the FLAC decoder core: fw2/cores/flac2_core.h includes every part). */
#ifndef FLAC2_OPEN_H
#define FLAC2_OPEN_H
#include "flac2_frame.h"
/* ---- finding a frame, the sample timeline, and recovery (spec 5.6, 5.7) ---- */
/* The first sample a frame carries: its coded number for a variable-block-size stream, number x block size for a fixed one. Returns 1 and *s; 0 when it cannot be known (a fixed stream whose STREAMINFO
 * block sizes differ: the timeline is not tracked); -1 when it lies past this player's 32-bit sample counts, which no real frame does: a false sync. */
static inline int f2_frame_sample(const f2_info_t *si, const f2_fh_t *h, uint32_t *s)
{
    if ((uint32_t)(h->number >> 32)) return -1;
    uint32_t n = (uint32_t)h->number;
    if (h->variable) { *s = n; return 1; }
    if (si->min_bs != si->max_bs) return 0;
    if (n > 0xFFFFFFFFu / si->min_bs) return -1;
    *s = n * si->min_bs; return 1;
}
typedef struct { uint32_t next; uint8_t have; } f2_tl_t;                  /* next = the first sample the next frame must carry */
#define F2_MAXGAP_SAMPLES 1048576u                                      /* a header claiming a start further ahead than this (about 22 s at 48 kHz) is taken for a false sync */

/* Scans in[from..avail) for a frame header that passes CRC-8 and matches STREAMINFO, has the expected blocking strategy (want_var: -1 any, 0 fixed, 1 variable) and, when the timeline is known,
 * starts at or soon after the expected sample. F2_OK: *off is its offset. F2_NEED: no candidate yet; *off = how many bytes can be thrown away (a header might straddle the window end). */
static inline int f2_find_frame(const uint8_t *in, uint32_t avail, uint32_t from, const f2_info_t *si, int want_var, const f2_tl_t *tl, uint32_t *off)
{
    for (uint32_t i = from; i + 1u < avail; i++) {
        if (in[i] != 0xFFu || (in[i + 1] & 0xFEu) != 0xF8u) continue;
        f2_fh_t h; int r = f2_frame_header(in + i, avail - i, si, &h);
        if (r == F2_NEED) { *off = i; return F2_NEED; }                   /* a valid prefix at the end of the window: keep it */
        if (r != F2_OK) continue;
        if (want_var >= 0 && (int)h.variable != want_var) continue;     /* the 0xFFF8 / 0xFFF9 sync codes must not mix within a stream */
        uint32_t smp;
        { int fs = f2_frame_sample(si, &h, &smp); if (fs < 0) continue; if (tl && tl->have && fs > 0) { if (smp < tl->next || smp - tl->next > F2_MAXGAP_SAMPLES) continue; } }
        *off = i; return F2_OK;
    }
    *off = avail > 16u ? avail - 16u : 0u;                              /* the last 15 bytes could start a header */
    if (*off < from) *off = from;
    return F2_NEED;
}

enum { F2_EV_NONE = 0, F2_EV_FRAME_OK = 1, F2_EV_FRAME_BAD = 2, F2_EV_SILENCE = 4, F2_EV_GIVEUP = 8 };
enum { F2_RM_NORMAL = 0, F2_RM_SCAN = 1, F2_RM_DEAD = 2 };
#define F2_MAX_FAILS 8u                                                 /* consecutive failures before the segment is given up */
typedef struct {
    f2_dec_t d; f2_tl_t tl;
    uint8_t mode, want_var; uint32_t fails, skip_first, scanned;
    uint32_t owed;                                                      /* silent pairs still to deliver */
    uint32_t frame_errors, resyncs, silent_pairs;
    uint8_t in_frame;                                                   /* a frame's header has been accepted and its pairs are staged by the caller */
    uint8_t tl_pending;                                                 /* the timeline is unknown and this frame's start is on trial: only a verified frame may establish it */
    uint32_t frame_start_s, frame_bs; uint8_t frame_known;     /* the accepted frame's start sample and size, for the timeline */
} f2_rec_t;
/* The stream starts at a known sample (0 at the start of a track): lost audio from there on is owed as silence. After a seek the start is NOT known and the timeline is left to the first verified frame. */
static inline void f2_rec_set_timeline(f2_rec_t *r, uint32_t first_sample) { r->tl.have = 1; r->tl.next = first_sample; }
static inline void f2_rec_init(f2_rec_t *r, const f2_info_t *si, int32_t *buf, uint32_t cap, uint32_t flags)
{
    uint8_t *z = (uint8_t *)r; for (uint32_t i = 0; i < sizeof *r; i++) z[i] = 0;
    f2_dec_init(&r->d, si, buf, cap, flags); r->want_var = 0xFFu;
}
/* A recovery-aware step. Returns F2_OK, F2_NEED or F2_ERR (only for a give-up). *ev says what happened:
 *   F2_EV_NONE        pairs (np may be 0) belong to the frame in progress: STAGE them;
 *   F2_EV_FRAME_OK    the frame finished and verified: COMMIT the staged pairs (those of this call included);
 *   F2_EV_FRAME_BAD   the frame failed: DISCARD everything staged for it; its duration will arrive as silence;
 *   F2_EV_SILENCE     np zero pairs, to be committed at once (lost or damaged audio, keeps `put == timeline`);
 *   F2_EV_GIVEUP      too many consecutive failures or nothing found: end the segment.
 * `start_known` tells the first frame of a stream or after a seek: the timeline adopts its start sample instead of measuring a gap. */
static inline int f2_rec_step(f2_rec_t *r, const uint8_t *in, uint32_t avail, int32_t *out, uint32_t outcap, uint32_t maxres, uint32_t *used, uint32_t *np, int *ev)
{
    f2_dec_t *d = &r->d; *used = 0; *np = 0; *ev = F2_EV_NONE;
    if (r->mode == F2_RM_DEAD) { *ev = F2_EV_GIVEUP; return F2_ERR; }
    if (r->owed && !r->in_frame) {                                      /* silence first: it belongs before whatever comes next */
        uint32_t n = r->owed < outcap ? (uint32_t)r->owed : outcap;
        for (uint32_t i = 0; i < 2u * n; i++) out[i] = 0;
        r->owed -= n; r->silent_pairs += n; *np = n; *ev = F2_EV_SILENCE; return F2_OK;
    }
    if (r->mode == F2_RM_SCAN) {
        uint32_t off = 0, from = r->skip_first; r->skip_first = 0;
        int rc = f2_find_frame(in, avail, from, &d->si, r->want_var == 0xFFu ? -1 : (int)r->want_var, &r->tl, &off);
        *used = off; r->scanned += off;
        if (rc == F2_OK) { r->mode = F2_RM_NORMAL; r->resyncs++; r->scanned = 0; f2_dec_abort(d); return F2_OK; }
        if (r->scanned > 262144u) { r->mode = F2_RM_DEAD; *ev = F2_EV_GIVEUP; return F2_ERR; }
        return F2_NEED;
    }
    if (d->phase == F2_PH_HDR && !r->in_frame) {                        /* a frame is about to start: look at its header first for the timeline */
        f2_fh_t h; int rc = f2_frame_header(in, avail, &d->si, &h);
        if (rc == F2_NEED) return F2_NEED;
        if (rc == F2_ERR || h.chans > 2u || h.bs > d->cap) {            /* not a frame: scan from the next byte */
            r->frame_errors++; r->fails++; if (r->fails > F2_MAX_FAILS) { r->mode = F2_RM_DEAD; *ev = F2_EV_GIVEUP; return F2_ERR; }
            r->mode = F2_RM_SCAN; r->skip_first = 1; return F2_OK;
        }
        uint32_t smp; int fs = f2_frame_sample(&d->si, &h, &smp); r->frame_known = fs > 0;
        if (fs < 0) { r->frame_errors++; r->fails++; if (r->fails > F2_MAX_FAILS) { r->mode = F2_RM_DEAD; *ev = F2_EV_GIVEUP; return F2_ERR; } r->mode = F2_RM_SCAN; r->skip_first = 1; return F2_OK; }       /* a start past 32 bits: a false sync */
        if (r->want_var == 0xFFu) r->want_var = h.variable;
        else if (r->want_var != h.variable) { r->frame_errors++; r->fails++; r->mode = F2_RM_SCAN; r->skip_first = 1; return F2_OK; }
        if (r->frame_known) {
            if (!r->tl.have) { r->tl_pending = 1; }
            else if (smp > r->tl.next + F2_MAXGAP_SAMPLES) {               /* a start that far ahead is a false sync, not 22 seconds of lost audio */
                r->frame_errors++; r->fails++;
                if (r->fails > F2_MAX_FAILS) { r->mode = F2_RM_DEAD; *ev = F2_EV_GIVEUP; return F2_ERR; }
                r->mode = F2_RM_SCAN; r->skip_first = 1; return F2_OK; }
            else if (smp > r->tl.next) { r->owed = smp - r->tl.next; r->tl.next = smp; return F2_OK; }          /* the lost audio goes out first */
            else if (smp < r->tl.next) { r->frame_errors++; r->fails++; r->mode = F2_RM_SCAN; r->skip_first = 1; return F2_OK; }   /* behind the timeline: not ours */
            r->frame_start_s = smp;
        }
        r->frame_bs = h.bs; r->in_frame = 1;
    }
    int st = f2_dec_step(d, in, avail, out, outcap, maxres, used, np);
    if (d->frame_done && d->frame_ok) {
        *ev = F2_EV_FRAME_OK; r->in_frame = 0; r->fails = 0; if (r->frame_known)
        { r->tl.have = 1; r->tl_pending = 0; r->tl.next = r->frame_start_s + r->frame_bs; }
        return F2_OK;
    }
    if (st == F2_ERR) {                                                 /* the frame failed: its pairs so far are void, its duration is owed as silence, and we look for the next frame */
        *ev = F2_EV_FRAME_BAD; r->frame_errors++; r->fails++;
        if (r->in_frame && r->tl.have) { r->owed += r->frame_bs; if (r->frame_known) r->tl.next = r->frame_start_s + r->frame_bs; }
        r->tl_pending = 0;
        r->in_frame = 0; f2_dec_abort(d);
        if (r->fails > F2_MAX_FAILS) { r->mode = F2_RM_DEAD; *ev |= F2_EV_GIVEUP; return F2_ERR; }
        r->mode = F2_RM_SCAN; r->skip_first = 0;
        return F2_OK;
    }
    return st;
}


/* ---- opening a file: ID3v2 prefix, "fLaC", the metadata blocks (RFC 9639 section 8) ---- */
enum { F2_OP_START = 0, F2_OP_ID3, F2_OP_MAGIC, F2_OP_BHDR, F2_OP_BODY, F2_OP_SKIP, F2_OP_DONE };
typedef struct {
    uint8_t state, last, btype, hn, have_si, have_seek, have_vc, seek_trunc, vc_trunc, err;
    uint8_t hdr[10]; uint32_t blen, left, pos;                  /* pos: file offset of the next byte to be consumed */
    uint8_t si_raw[34]; f2_info_t si;
    uint8_t *seek_buf; uint32_t seek_cap, seek_len, seek_total, seek_off;     /* SEEKTABLE: the first seek_cap bytes, its total size, its file offset */
    uint8_t *vc_buf;   uint32_t vc_cap, vc_len, vc_total, vc_off;             /* VORBIS_COMMENT, same (ReplayGain tags live here) */
    uint32_t audio_off;                                                  /* the file offset of the first frame, once state == F2_OP_DONE */
} f2_open_t;
static inline void f2_open_init(f2_open_t *o, uint8_t *seek_buf, uint32_t seek_cap, uint8_t *vc_buf, uint32_t vc_cap)
{
    uint8_t *z = (uint8_t *)o; for (uint32_t i = 0; i < sizeof *o; i++) z[i] = 0;
    o->seek_buf = seek_buf; o->seek_cap = seek_cap; o->vc_buf = vc_buf; o->vc_cap = vc_cap;
}
/* Bytes the walker would only skip (a PICTURE, padding, an unwanted block): a caller that can move its stream cheaply may skip them without reading and then call f2_open_skipped(). */
static inline uint32_t f2_open_skippable(const f2_open_t *o) { return o->state == F2_OP_SKIP ? o->left : 0u; }
static inline int f2_open_finish_block(f2_open_t *o);
static inline int f2_open_skipped(f2_open_t *o, uint32_t n) { if (n > o->left) n = o->left; o->left -= n; o->pos += n; return o->left == 0u ? f2_open_finish_block(o) : F2_OK; }
static inline int f2_open_finish_block(f2_open_t *o)
{
    if (o->last) {
        if (!o->have_si || f2_streaminfo(o->si_raw, &o->si) != F2_OK) { o->err = 1; return F2_ERR; }
        o->audio_off = o->pos; o->state = F2_OP_DONE;
    } else { o->state = F2_OP_BHDR; o->hn = 0; }
    return F2_OK;
}
/* Consumes bytes from in[0..avail). F2_OK: done (o->state == F2_OP_DONE, o->audio_off valid) or progress made with more to come (call again with the following bytes); F2_NEED: needs more bytes (all of `in`
 * has been consumed); F2_ERR: not a FLAC file / malformed metadata (o->err). *used = bytes consumed. */
static inline int f2_open_step(f2_open_t *o, const uint8_t *in, uint32_t avail, uint32_t *used)
{
    uint32_t i = 0; *used = 0;
    while (i < avail && o->state != F2_OP_DONE) {
        uint8_t c = in[i];
        switch (o->state) {
        case F2_OP_START:
            o->hdr[o->hn++] = c; i++; o->pos++;
            if (o->hn >= 3u && o->hdr[0] == 'I' && o->hdr[1] == 'D' && o->hdr[2] == '3') { if (o->hn == 10u) {
                    if ((o->hdr[6] | o->hdr[7] | o->hdr[8] | o->hdr[9]) & 0x80u) { o->err = 2; *used = i; return F2_ERR; }
                    o->left = ((uint32_t)o->hdr[6] << 21) | ((uint32_t)o->hdr[7] << 14) | ((uint32_t)o->hdr[8] << 7) | o->hdr[9];
                    if (o->hdr[5] & 0x10u) o->left += 10u;                                  /* a footer */
                    o->state = F2_OP_ID3; o->hn = 0; } }
            else if (o->hn == 4u) { if (o->hdr[0] == 'f' && o->hdr[1] == 'L' && o->hdr[2] == 'a' && o->hdr[3] == 'C') { o->state = F2_OP_BHDR; o->hn = 0; } else { o->err = 3; *used = i; return F2_ERR; } }
            break;
        case F2_OP_ID3: {                                                    /* skip the tag body, then expect the magic */
            uint32_t n = o->left < avail - i ? o->left : avail - i; i += n; o->left -= n; o->pos += n;
            if (o->left == 0u) { o->state = F2_OP_MAGIC; o->hn = 0; }
            break; }
        case F2_OP_MAGIC:
            o->hdr[o->hn++] = c; i++; o->pos++;
            if (o->hn == 4u) { if (o->hdr[0] == 'f' && o->hdr[1] == 'L' && o->hdr[2] == 'a' && o->hdr[3] == 'C') { o->state = F2_OP_BHDR; o->hn = 0; } else { o->err = 3; *used = i; return F2_ERR; } }
            break;
        case F2_OP_BHDR:
            o->hdr[o->hn++] = c; i++; o->pos++;
            if (o->hn == 4u) {
                o->last = o->hdr[0] >> 7; o->btype = o->hdr[0] & 0x7Fu; 
                o->blen = ((uint32_t)o->hdr[1] << 16) | ((uint32_t)o->hdr[2] << 8) | o->hdr[3];
                o->hn = 0;
                if (o->btype == 127u || (!o->have_si && (o->btype != 0u || o->blen != 34u)) || (o->btype == 0u && (o->have_si || o->blen != 34u))) { o->err = 4; *used = i; return F2_ERR; }
                if (o->btype == 3u && o->blen % 18u) { o->err = 5; *used = i; return F2_ERR; }
                o->left = o->blen;
                if (o->btype == 3u) { o->have_seek = 1; o->seek_off = o->pos; o->seek_total = o->blen; o->seek_len = 0; }
                if (o->btype == 4u) { o->have_vc = 1; o->vc_off = o->pos; o->vc_total = o->blen; o->vc_len = 0; }
                if (o->blen == 0u) { if (f2_open_finish_block(o) != F2_OK) { *used = i; return F2_ERR; } }
                else o->state = (o->btype == 0u || o->btype == 3u || o->btype == 4u) ? F2_OP_BODY : F2_OP_SKIP;
            }
            break;
        case F2_OP_BODY: {
            uint32_t n = o->left < avail - i ? o->left : avail - i; const uint8_t *src = in + i;
            if (o->btype == 0u) { for (uint32_t k = 0; k < n; k++) o->si_raw[34u - o->left + k] = src[k]; if (o->left == n) o->have_si = 1; }
            else if (o->btype == 3u) { for (uint32_t k = 0; k < n; k++) { if (o->seek_len < o->seek_cap) o->seek_buf[o->seek_len++] = src[k];
                    else o->seek_trunc = 1;
                     } }
            else { for (uint32_t k = 0; k < n; k++) { if (o->vc_len < o->vc_cap) o->vc_buf[o->vc_len++] = src[k]; else o->vc_trunc = 1; } }
            i += n; o->left -= n; o->pos += n;
            if (o->left == 0u && f2_open_finish_block(o) != F2_OK) { *used = i; return F2_ERR; }
            break; }
        default: {                                                           /* F2_OP_SKIP */
            uint32_t n = o->left < avail - i ? o->left : avail - i; i += n; o->left -= n; o->pos += n;
            if (o->left == 0u && f2_open_finish_block(o) != F2_OK) { *used = i; return F2_ERR; }
            break; }
        }
    }
    *used = i;
    return o->state == F2_OP_DONE ? F2_OK : F2_NEED;
}

#endif
