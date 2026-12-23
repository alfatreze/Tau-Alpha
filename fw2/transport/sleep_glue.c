// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/transport/sleep_glue.c -- included into mp3play.c (like cue_glue.c): what Pocket sleep needs from the player. A snapshot of the player as a resume record (cores/sleep_core.h) and the
 * way back: rebuild the queue the way it was, start the track at the exact source pair, hold it if it was held. The register side (the record RAM, the Pocket's 00A0/00A4) is
 * transport/sleep_resume.c. Docs: docs/specs/features/playback/SLEEP_RESUME_SPEC.md. */

/* How the queue was shuffled (cores/queue_core.h keeps the seed but not the anchor): set where a shuffle is made, so the record can rebuild the same order. */
#ifdef P2_HOST
#define SL_COLD_DATA
#else
#define SL_COLD_DATA __attribute__((section(".cold_data")))       /* writable, in the cold image: no hot RAM */
#endif
SL_COLD_DATA static uint32_t sl_anchor = 0xFFFFu, sl_wraps0, sl_keep;
/* keep: the shuffle (made now, from the playing track) keeps that track first; 0 = a shuffle-all or no shuffle. The anchor is the track playing now. */
P2_COLD_TEXT static void sl_note_queue(uint32_t keep) { sl_keep = keep; sl_anchor = keep ? queue_cur(&q) : 0xFFFFu; sl_wraps0 = q.wraps; }

/* The player as a record. 0 when there is nothing to resume (no queue) or the heard position is not known right now (a track change in progress): the caller keeps the previous record. */
P2_COLD_TEXT uint32_t mp3play_sleep_get(sleep_rec_t *r)
{
    if (!q.n || lib_state != 1) return 0u;
    const uint32_t started = mp.state != MPS_IDLE ? 1u : 0u;
    if (started && !mp.cur_valid) return 0u;
    r->started = started; r->playing = mp.playing ? 1u : 0u; r->held = mp.held ? 1u : 0u; r->repeat = q.repeat;
    r->shuffle = lp.shuffle ? 1u : 0u; r->keep = (r->shuffle && sl_keep) ? 1u : 0u; r->exact = q.wraps == sl_wraps0 ? 1u : 0u;
    r->kind = qsrc_kind; r->parent = qsrc_parent; r->qpos = q.pos; r->qn = q.n; r->seed = r->shuffle ? q.seed : 0u; r->anchor = r->keep ? sl_anchor : 0xFFFFu;
    r->id = started ? lp.cur_id : queue_cur(&q); r->pos = started ? mp.cur_pos : 0u;
    if (q.over1) { r->id = q.ids[q.pos]; r->pos = 0u; }                  /* an Up next track is not part of the queue and is not kept: wake on the queue's own track */
    r->volume = mp.volume; r->rg_mode = mp.rg_mode; r->rate_mode = mp.rate_mode; r->sel_pitch = mp.sel_pitch; r->sel_stretch = mp.sel_stretch;
    return 1u;
}

/* The track of the player now (for "already there") and whether one is playing; the heard position in source pairs. */
P2_COLD_TEXT void mp3play_sleep_now(uint32_t *id, uint32_t *pos, uint32_t *started, uint32_t *rate)
{
    *started = (mp.state != MPS_IDLE && mp.cur_valid) ? 1u : 0u; *id = lp.cur_id; *pos = mp.cur_pos; *rate = mp.rate;
}

/* 1 when the record was applied (the queue rebuilt; the track started at its pair, or only queued when the player had not started one), 0 when the library does not fit it. */
P2_COLD_TEXT uint32_t mp3play_sleep_apply(const sleep_rec_t *r)
{
    if (lib_state != 1) return 0u;
    uint16_t *qb = library_queue_buf(); uint32_t st = 0;
    const uint32_t n = library_build_queue((uint8_t)r->kind, r->parent, 0, qb, 16384u, &st, 0);
    if (!sleep_rebuild(&q, qb, n, r)) return 0u;
    qsrc_kind = r->kind; qsrc_parent = r->parent; lp.qn = q.n; lp.cur_pos = q.pos; lp.shuffle = r->shuffle; lp.repeat = r->repeat;
    sl_note_queue(0u); sl_keep = r->keep; sl_anchor = r->anchor; if (!r->exact) sl_wraps0 = q.wraps - 1u;
    mp.volume = r->volume > 100u ? 100u : r->volume;
    if (mp.rg_mode != r->rg_mode && r->rg_mode < 3u) mp.rg_mode = r->rg_mode;
    if (r->rate_mode < 3u && (r->rate_mode != mp.rate_mode || r->sel_pitch != mp.sel_pitch || r->sel_stretch != mp.sel_stretch)) {
        mp.rate_mode = r->rate_mode; mp.sel_pitch = r->sel_pitch; mp.sel_stretch = r->sel_stretch; rate_apply_mode();
    }
    if (!r->started) { np_refresh(0, r->id); np.valid = 1; return 1u; }                                        /* nothing was playing: the queue is back, A plays it */
    mark_lead_p = r->pos;                                                                                      /* the absolute source pair of the file */
    flush_and_start(queue_cur(&q));
    gain_apply_heard();
    if (!r->playing || r->held) { mp.held = 1; aout_hold(1); }                                                 /* a held (or stopped) player wakes held */
    return 1u;
}
