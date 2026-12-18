// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "mp3play_internal.h"

/* Cue tracks in the transport (cores/cue_seg_core.h has the rules; docs/specs/features/library/CUE_CHAPTERS_SCOPE.md sections 5.3, 5.5 and 6). Everything here runs once per track or once per
 * segment boundary, so it lives in the cold image (P2_COLD_TEXT); the hot paths only test `cs.cue`. */
#if P2_FLAC
#define CUE_IS_FLAC is_flac
#else
#define CUE_IS_FLAC 0
#endif
P2_COLD_TEXT static int cue_lk(void *c, uint32_t id, uint32_t *s, uint32_t *e) { (void)c; return library_cue(id, s, e); }
P2_COLD_TEXT static int cue_same(void *c, uint32_t a, uint32_t b) { (void)c; return library_same_file(a, b); }

/* A track is about to open: its segment (a plain track: the whole file), the lead seek (a cue start, or the one-shot chapter mark of MPA_PLAY_MARK). 0 = this build cannot play it. */
P2_COLD_TEXT static int cue_open(uint32_t id)
{
    uint32_t s = 0, e = 0;
    const int cue = library_cue(id, &s, &e);
    cseg_begin(&cs, (uint32_t)cue, s, e);
    cue_lead = mark_lead_p > cs.start ? mark_lead_p : cs.start; mark_lead_p = 0; cue_end = 0;
    const uint32_t cod = library_codec(id);
    /* a codec this build cannot cut is refused (the builder only marks MP3 cue tracks of constant-bitrate files, tools/mp3_landing.py) */
    if (cue && !(cod == 1u || (P2_FLAC && cod == 2u))) { cs.cue = 0; cue_lead = 0; mp.cue_refused++; return 0; }
    return 1;
}

/* The queue changed (shuffle, repeat): does the next entry still continue this segment? */
/* (an MP3 under a tempo change cuts at the segment's end and re-opens: the stretcher is not handed over) */
P2_COLD_TEXT static void cue_repeek(void)
{
    if (cs.cue) cs.cont = (uint8_t)(cseg_peek(&cs, &q, cue_lk, cue_same, 0) && (CUE_IS_FLAC || tempo_q8[mp.tempo_idx] == Q8_ONE));
}

/* The segment's last pair has been accounted (cseg_done). Continued: the queue moves on, the timeline gets a new segment from here, no flush and no fade. Returns 0 when it is not continued. */
P2_COLD_TEXT static int cue_boundary(void)
{
    const uint16_t nx = cseg_advance(&cs, &q, cue_lk, cue_same, 0);
    if (nx == Q_NONE) return 0;
    if (seg_open_) { if (tl_close(&mp_tl)) mp.acct_bad++; seg_open_ = 0; }
    lp.cur_id = nx; rg_for_track(nx); last_note(nx);
    mp.gen++; mp.cue_hand++;
    tl_seg_t *g = tl_open(&mp_tl, mp.gen, cs.pos, cs.lim > cs.pos ? cs.lim - cs.pos : 0u, 0u, 1u, 1u, 0u);
    if (!g) { mp.cue_bad++; return 1; }                                      /* the pump keeps a free slot for this; if it did not, the next pairs open one (their source position is cs.pos) */
    seg_open_ = 1; seg_gain[g->gen & 3u].gen = g->gen; seg_gain[g->gen & 3u].g = dec_g; seg_gain[g->gen & 3u].id = nx; seg_gain[g->gen & 3u].rel0 = cs.start;
    return 1;
}

/* `n` pairs of the decoder's output were committed to the ring: put them on the timeline, split at the segment's end (a cue track), and hand over or end the segment there. */
P2_COLD_TEXT static void cue_account(uint32_t n)
{
    if (!cs.cue) { tl_put(&mp_tl, n); mp.seg_put += n; return; }
    for (;;) {
        const uint32_t k = cseg_take(&cs, n);
        if (k) { tl_put(&mp_tl, k); mp.seg_put += k; n -= k; }
        if (!cseg_done(&cs)) break;
        if (!cue_boundary()) { if (n) { tl_put(&mp_tl, n); mp.seg_put += n; } cue_end = 1; break; }
    }
}

/* Where seeks land (cores/cue_seg_core.h): cold, so the hot seek code stays as small as it was. `total` is the file's length. */
P2_COLD_TEXT static uint32_t cue_seek_rel(uint32_t total, int32_t secs) { cseg_total(&cs, total); return cseg_seek_rel(&cs, mp.cur_pos, secs, mp.rate); }
P2_COLD_TEXT static uint32_t cue_seek_abs(uint32_t total, uint32_t rel) { cseg_total(&cs, total); return cseg_seek_abs(&cs, rel, mp.rate); }

/* MP3, the first block of a track is decoded and a lead seek is pending (skip silence, a chapter mark or a cue start): the tail now (it needs the length), the lead as a seek. Returns 1 when the
 * seek was made and this first block is to be dropped. Once per track, so cold (it was inline in the pump). */
P2_COLD_TEXT static int skip_first_block(stream_t *s)
{
    skip_pending = 0; mp.skip_lead = skip_lead_p; mp.skip_tail = skip_tail_p;
    int ok = 0;
    if (skip_tail_p && mp3d_set_tail(&DEC, skip_tail_p)) ok = 1;
    if (skip_lead_p) { mp3_seek_t pl; if (mp3d_plan_seek(&DEC, skip_lead_p, &pl) && mp3d_seek(&DEC, s, &pl)) { mp.skip_applied++; return 1; } mp.skip_ign++; }
    if (ok) mp.skip_applied++;
    return 0;
}
/* MP3, a cue track: the block `b` is about to be put. When it is the first of a stretch (after the open or a seek, `first`) the segment is held to the file's length and looks at what follows
 * (`cs.lim` is then the end the stretch's timeline entry runs to). Returns how many pairs of the block may be put (the segment is cut at its end unless the next entry continues it); 0 = the
 * track cannot be played. */
P2_COLD_TEXT static uint32_t cue_mp3_pre(const pcm_blk_t *b, uint32_t total, int first)
{
    if (first) {
        cseg_total(&cs, total);
        if (!cseg_valid(&cs)) { mp.cue_bad++; return 0; }
        cs.pos = b->src_pos; cue_repeek();
    }
    return cseg_cap(&cs, cs.pos, b->pairs);
}
/* MP3 under a tempo change: `n` source pairs went through the stretcher (it puts its own output); the segment ends (nothing continues it) when they were its last. */
P2_COLD_TEXT static void cue_mp3_tempo_took(uint32_t n) { cseg_take(&cs, n); if (cseg_done(&cs)) cue_end = 1; }

#if P2_FLAC
/* The FLAC stream is open (F2T_OPENED): the file's length is known; hold the segment to it, seek to its start (or the chapter mark), look at what follows. 0 = the track cannot be played. */
P2_COLD_TEXT static int cue_opened(uint32_t total)
{
    cseg_total(&cs, total);
    if (!cseg_valid(&cs)) { mp.cue_bad++; return 0; }
    if (cue_lead) { const uint32_t l = cue_lead; cue_lead = 0; if (!flac2_seek(&ft, &lp_stream, l)) { mp.seek_fail++; return 0; } }
    cue_repeek();
    return 1;
}
/* Of `np` pairs just decoded, how many belong to this track: none past the end of a segment that the next entry does not continue. */
P2_COLD_TEXT static uint32_t cue_cap(uint32_t np) { return cseg_cap(&cs, cs.pos + aout_staged(), np); }
#endif
