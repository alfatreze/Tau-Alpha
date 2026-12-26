// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "mp3play_internal.h"

/* Opening a track (MP3 or FLAC), starting from a queue position, flushing, and the end of a track (gapless into the same rate, else drain first). */
static void last_note(uint32_t id) { lastp_t l = { 1u, qsrc_kind, qsrc_parent, id }; lastp_pack(&l, lastw); }

/* the index's seek table of the track about to play (spec section 18): cold code, once per track */
P2_COLD_TEXT static void seek_table_attach(void) { DEC.stab_n = library_seek_table(lp.cur_id, &DEC.stab); }

#if P2_STREAM_LAT
uint32_t bt_n, bt_wait_n, bt_wait_max, bt_max;     /* track starts, the ones that had to wait for a read in flight, the longest such wait, the longest whole start (cycles; Info BT *) */
SMALL static int begin_track_impl(void);
SMALL static int begin_track(void)
{
    const uint32_t t0 = cycles(); bt_n++;
    const int ok = begin_track_impl();
    const uint32_t dt = (uint32_t)(cycles() - t0); if (dt > bt_max) bt_max = dt;
    return ok;
}
SMALL static int begin_track_impl(void)
{
#else
SMALL static int begin_track(void)
{
#endif
    lp.cur_id = queue_cur(&q); lp.expect = library_size(lp.cur_id); rg_for_track(lp.cur_id); if (!q.over1) last_note(lp.cur_id);
    if (!cue_open(lp.cur_id)) { lp.skipped++; return 0; }               /* the segment of a cue track, the lead seek; a cue track this build cannot play is skipped */
    char path[LIBP_MAX_PATH]; uint32_t n = library_path(lp.cur_id, path, sizeof path);
    stream_close(&lp_stream);
    uint32_t t0 = cycles();
#if P2_STREAM_LAT
    if (lp_stream.fl.active) bt_wait_n++;
#endif
    while (lp_stream.fl.active) {                                       /* the one command channel: wait the in-flight read out */
        io_result_t r = slot_read_poll(); io_req_t rq; stream_pump(&lp_stream, cycles(), r, &rq);
        if ((uint32_t)(cycles() - t0) > 6u * CLK_HZ) break;
    }
#if P2_STREAM_LAT
    { const uint32_t w = (uint32_t)(cycles() - t0); if (w > bt_wait_max) bt_wait_max = w; }
#endif
    skip_pending = 0; skip_lead_p = skip_tail_p = 0;
    if (mp.skip_on && n) { uint32_t a = 0, b2 = 0; if (skiplist_lookup(path, &a, &b2)) { skip_lead_p = a; skip_tail_p = b2; skip_pending = 1; } }      /* the card channel is free here */
    if (cue_lead && !(P2_FLAC && library_codec(lp.cur_id) == 2u)) { skip_lead_p = cue_lead; skip_pending = 1; }      /* an MP3 chapter mark: the lead seek of skip silence */
    if (!n || !slot_open_path(SLOT_MEDIA, path)) { lp.open_err++; lp.skipped++; return 0; }
    if (dec_live && DEC.dec) { mp3d_dec_free(DEC.dec); DEC.dec = 0; }  /* the arena holds exactly one decoder (Mera's state or FLAC's buffer): a skip must free the old one first */
    dec_live = 0;
#if P2_FLAC
    flac_release();
    is_flac = library_codec(lp.cur_id) == 2u;
    speed_apply();
    if (is_flac) { if (!flac_begin()) return 0; }
    else
#endif
    {
        lp_stream.chunk = 0; stream_open(&lp_stream, 0, lp.expect, 0);
        if (!mp3d_open(&DEC, mp3d_dec_new())) { mp.init_fail++; return 0; }   /* Mera: init (unit self-test, M-209) per track (M-203); pre-gain unity (M-506) */
        dec_live = 1;
        DEC.file_size = lp.expect;                                          /* for the seek plan (the library knows the size) */
        seek_table_attach();      /* the index's seek table (spec section 18), if this file has one */
    }
    seg_open_ = 0; tempo_active = 0; mp.gen++; sreq.pending = 0u; mp.scrub_on = 0u; scrub_hold_stop(&shold); mp.state = MPS_DEC; mp.playing = 1; lp.state = 1;
    return 1;
}

SMALL static void start_from(uint16_t id)
{
    for (uint32_t guard = 0; id != Q_NONE && guard < 8u; guard++) {
        if (library_codec(id) != 1u && !(P2_FLAC && library_codec(id) == 2u)) { mp.non_mp3++; id = queue_next(&q, 1); continue; }
        if (begin_track()) return;
        id = queue_next(&q, 1);
    }
    mp.state = MPS_IDLE; mp.playing = 0; lp.state = 0;
}

SMALL static void flush_and_start(uint16_t id)
{
    if (mp.playing && !mp.held) aout_mute_wait();                       /* the old tail fades out through the gain stage, then is dropped unheard */
    aout_flush(); aout_snap_t s = aout_snap(); tl_flush(&mp_tl, s.cnt); seg_open_ = 0;
    mp.held = 0; aout_hold(0); fade_pending = 1;                         /* the new audio fades in from silence at its first put */
    start_from(id);
}

SMALL static void track_ended(void)
{
    if (seg_open_) { if (tl_close(&mp_tl)) mp.acct_bad++; seg_open_ = 0; }
    mp.ended++;
    if (dec_live && DEC.dec) { mp3d_dec_free(DEC.dec); DEC.dec = 0; }
    dec_live = 0;
#if P2_FLAC
    flac_release();
#endif
    if (bad_run >= 8u) { bad_run = 0; mp.state = MPS_IDLE; return; }
    uint16_t nx = queue_next(&q, 1);
    if (nx == Q_NONE) { mp.state = MPS_ENDDRAIN; return; }
    /* the next track's rate comes from the index details (no card access): the same rate continues without a flush; anything else drains first */
    uint32_t nrate = library_rate(nx);
    if (nrate && nrate == cur_rate) { mp.gapless_next++; start_from(nx); }
    else { mp.drain_next++; mp.state = MPS_WAITRATE; }
}
