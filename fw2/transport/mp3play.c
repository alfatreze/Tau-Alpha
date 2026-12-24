// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "../cores/settings_core.h"
#include "mp3play_internal.h"
#include "../stream/io_guard.h"
/* The parts of the unit (mp3play_internal.h). */
#include "gain_glue.c"
#include "tempo_glue.c"
#include "track_start.c"
#include "cue_glue.c"
#include "flac_glue.c"
#include "sleep_glue.c"

mp_t mp; tl_t mp_tl; gov_t mp_gov;
lp_t lp; stream_t lp_stream;
uint8_t mp3play_accept_all;                                      /* Settings > Diagnostics > Accept all rates: FLAC above 48 kHz is decoded (plays at 48 kHz speed: a measurement aid, not a feature) */

#if MERA_STAGES
/* Diagnostic Build of Mera: fold one mp3d_step's stage cycles (mera_st_cyc, read and cleared) into mp.st_* in units of 64 cycles / 64 instructions, the
 * remainder carried so the sums are exact (mp3play.h). The order of v[] is the order of the fields from st_step on. */
_Static_assert(__builtin_offsetof(mp_t, st_dct) - __builtin_offsetof(mp_t, st_step) == 8u * sizeof(uint32_t), "the nine st_* fields are contiguous, in v[]'s order");
static uint8_t stage_rem[9];
SMALL static void stage_fold(uint32_t step_cyc, uint32_t step_ins)
{
    uint32_t *c = mera_st_cyc, frame = c[MERA_ST_FRAME], imdct = c[MERA_ST_IMDCT] - c[MERA_ST_ALIAS];
    uint32_t inner = c[MERA_ST_FB] + c[MERA_ST_FC] + c[MERA_ST_IMDCT] + c[MERA_ST_DCT];
    uint32_t v[9] = { step_cyc, step_ins, step_cyc > frame ? step_cyc - frame : 0u, frame > inner ? frame - inner : 0u, c[MERA_ST_FB], c[MERA_ST_FC], c[MERA_ST_ALIAS], imdct, c[MERA_ST_DCT] };
    uint32_t *f = &mp.st_step;
    for (uint32_t i = 0; i < 9u; i++) { uint32_t t = v[i] + stage_rem[i]; f[i] += t >> 6; stage_rem[i] = (uint8_t)(t & 63u); }
    for (uint32_t i = 0; i < MERA_ST_N; i++) c[i] = 0;
}
#endif

SMALL void mp3play_init(int cymo_present)
{
    mp3_poly_hw_use(caps.poly ? 1 : 0);
#if P2_FLAC && TAU_LPC_FW
    flac_lpc_hw_use(caps.lpc ? 1 : 0);                               /* the window unit is used when the bitstream has it; any anomaly turns it off for the session */
#endif
    cymo_present_ = cymo_present;
    stream_init(&lp_stream, RING_SZ, 5u * CLK_HZ);
    library_load();
    aout_gain_unity();
    mp.volume = 94u; mp.rg_mode = RG_TRACK; mp.tempo_idx = TEMPO_IDX_ONE; mp.speed_idx = SPEED_IDX_ONE; mp.sel_pitch = 2u; mp.sel_stretch = 0u; mp.seek_idx = 0u;                              /* the default volume; ReplayGain on Track */
    gain_apply_heard(); REG_WR(R_GAIN_CTRL, 1u | (3u << 4) | 2u);       /* snap to the volume target: no ramp from a stale value */
    aout_snap_t s = aout_snap(); tl_init(&mp_tl, s.cnt); gov_init(&mp_gov, AOUT_USABLE);
    q.up = (un_t *)(uintptr_t)0xA4570400u; un_clear(q.up);                            /* Up next: in free PSRAM, lost at power-off */
    if (lib_state != 1) return;
    uint16_t *ids = library_queue_buf(), *orig = library_orig_buf();
    for (uint32_t i = 0; i < lib_n_tracks && i < 16384u; i++) ids[i] = orig[i] = (uint16_t)i;
    queue_set(&q, ids, lib_n_tracks); lp.qn = q.n;
}

static void io_service(void)
{
    stream_t *s = &lp_stream; io_req_t rq; io_result_t r = s->fl.active ? slot_read_poll() : IO_PENDING;
    if (stream_pump(s, cycles(), r, &rq)) slot_read_start(SLOT_MEDIA, rq.off, RING_OFF + rq.dst, rq.len);
}

/* +secs from where it is heard (wrapping to the start past the end). Only while the heard track is the one being decoded; across a gapless boundary the request is ignored and counted. */
/* Where a relative seek lands: forward past the end wraps to the start, backward past the start stops at 0. */
static uint32_t seek_target(int32_t secs, uint32_t total)
{
    return cue_seek_rel(total, secs);                                    /* a cue segment is held inside itself at both ends (cores/cue_seg_core.h); a plain track as before */
}
/* May a seek be sent now? Only while the heard track is the one being decoded; across a gapless boundary, before the first block or while a seek is still settling it waits. */
static uint32_t seek_ready(void)
{
#if P2_FLAC
    if (is_flac && ft_active) return mp.state == MPS_DEC && mp.cur_valid && mp.cur_gen == mp.gen && mp.rate && ft.phase == F2T_PH_PLAY && ft_total;
#endif
    return mp.state == MPS_DEC && mp.cur_valid && mp.cur_gen == mp.gen && dec_live && DEC.dec && mp.rate;
}
static uint32_t seek_total(void)
{
#if P2_FLAC
    if (is_flac && ft_active) return ft_total;
#endif
    return scrub_total_est(DEC.pairs_total, library_secs(lp.cur_id), DEC.rate);      /* an untagged MP3 has no decoder length: the library's seconds stand in */
}
/* Seek to `target` source pairs (the caller has checked seek_ready()). */
SMALL static void seek_apply(uint32_t target)
{
#if P2_FLAC
    if (is_flac && ft_active) {
        if (!mp.held) aout_mute_wait();
        aout_rollback(); aout_flush(); aout_snap_t s = aout_snap(); tl_flush(&mp_tl, s.cnt); seg_open_ = 0; ft_cyc = 0;
        if (!flac2_seek(&ft, &lp_stream, target)) { mp.seek_fail++; mp.state = MPS_IDLE; return; }
        mp.held = 0; aout_hold(0); fade_pending = 1; mp.seeks++; mp.seek_to = target;
        return;
    }
#endif
    mp3_seek_t pl;
    if (!mp3d_plan_seek(&DEC, target, &pl)) { mp.seek_fail++; return; }
    if (!mp.held) aout_mute_wait();
    aout_flush(); aout_snap_t s = aout_snap(); tl_flush(&mp_tl, s.cnt); seg_open_ = 0; tempo_active = 0;
    if (!mp3d_seek(&DEC, &lp_stream, &pl)) { mp.seek_fail++; mp.state = MPS_IDLE; return; }
    mp.held = 0; aout_hold(0); fade_pending = 1; mp.seeks++; mp.seek_to = target;
}
SMALL static void do_seek(int32_t secs)
{
    if (!seek_ready()) { mp.seek_ign++; return; }
    seek_apply(seek_target(secs, seek_total()));
}
/* The queued absolute seek, once per pump pass: sent when the transport is ready, dropped (and counted) when it never gets ready. The target is held 1 s before the end. */
SMALL static void seek_req_poll(void)
{
    uint32_t t;
    const int r = seek_req_take(&sreq, seek_ready(), &t);
    if (r < 0) { mp.seek_ign++; return; }
    if (r == 0) { if (sreq.pending) mp.seek_waits++; return; }
    const uint32_t tot = seek_total();
    seek_apply(cue_seek_abs(tot, t));                          /* `t` is relative to the track's start */
}
SMALL void mp3play_scrub_set(uint32_t on, uint32_t pos_pairs)
{
    if (on && !mp.scrub_on) mp.scrubs++;
    if (on) scrub_hold_stop(&shold);
    else if (mp.scrub_on) scrub_hold_start(&shold, mp.scrub_pos, mp.gen, cycles());        /* released: keep showing the target until the seek has landed */
    mp.scrub_on = on ? 1u : 0u; mp.scrub_pos = pos_pairs;
}

/* Cold: a toggle in a menu, not a playback path (it rebuilds the queue from the library). */
P2_COLD_TEXT static void shuffle_set(uint32_t on)
{
    if ((on ? 1u : 0u) == (lp.shuffle ? 1u : 0u) || lib_state != 1) return;
    if (!on) { uint32_t st = 0, n = library_build_queue((uint8_t)qsrc_kind, qsrc_parent, 0, library_orig_buf(), 16384u, &st, 0); if (n) queue_restore(&q, library_orig_buf(), n); }
    else { sl_note_queue(1u); queue_shuffle(&q, cycles() | 1u, 1); }
    lp.shuffle = on ? 1u : 0u; cue_repeek();
}

/* The player's commands, called by the input layer (fw2/app/main_player.c) once it has turned presses, taps and holds into intents. */
P2_COLD_TEXT void mp3play_act(uint32_t act, int32_t arg)      /* key presses only: a fetch from slow memory is not felt */
{
    if (lib_state != 1) return;
    switch (act) {
    case MPA_PLAYPAUSE:
        if (mp.state == MPS_IDLE) { flush_and_start(queue_cur(&q)); break; }
        if (!mp.held) { aout_mute_wait(); mp.held = 1; aout_hold(1); }
        else { mp.held = 0; aout_hold(0); aout_fade_in(mp.gain_tgt); }
        break;
    case MPA_RESTART: flush_and_start(queue_cur(&q)); break;
    case MPA_NEXT: flush_and_start(queue_next(&q, 0)); break;
    case MPA_PREV: flush_and_start(queue_prev(&q)); break;
    case MPA_SEEK: do_seek(arg); break;
    case MPA_SEEK_ABS: seek_req_post(&sreq, (uint32_t)arg); break;
    case MPA_PLAY_MARK: mark_lead_p = (uint32_t)arg; flush_and_start(queue_cur(&q)); break;
    case MPA_VOL: { int v = (int)mp.volume + arg; mp.volume = (uint32_t)(v < 0 ? 0 : v > 100 ? 100 : v); gain_apply_heard(); break; }
    case MPA_ALBUM: {                                                      /* previous / next album */
        uint32_t first = library_album_jump(queue_cur(&q), arg > 0 ? 1 : -1);
        if (first != 0xFFFFFFFFu && queue_goto(&q, (uint16_t)first)) flush_and_start((uint16_t)first);
        break; }
    case MPA_REPEAT: q.repeat = (uint8_t)((q.repeat + 1u) % 3u); lp.repeat = q.repeat; cue_repeek(); break;
    case MPA_SHUFFLE: shuffle_set(!lp.shuffle); break;
    case MPA_TEMPO: tempo_step(arg); break;
    }
}


void mp3play_pump(void)
{
    stream_t *s = &lp_stream;
    dip_poll();
    io_service();
    lp.qn = q.n; lp.cur_pos = q.pos;
    seek_req_poll();
    if (mp.state != MPS_DEC) gov_publish(&mp_gov, 0, 0u, &mp.gov_mode, &mp.degrade);          /* idle, stopped, between tracks: the audio is not at risk, the meters and the UI get their full speed back at once */
    if (mp.state == MPS_WAITRATE || mp.state == MPS_ENDDRAIN) {           /* everything put must be heard before the rate may change or the list may end */
        aout_snap_t sn = aout_snap();
        if ((int32_t)(aout_heard(&sn) - mp_tl.put_total) >= 0) {
            if (mp.state == MPS_ENDDRAIN) { mp.state = MPS_IDLE; mp.playing = 0; lp.state = 0; }
            else { aout_flush(); aout_snap_t s2 = aout_snap(); tl_flush(&mp_tl, s2.cnt); start_from(queue_cur(&q)); }
        }
        return;
    }
    if (tempo_pend && mp.state == MPS_DEC && mp.cur_valid && mp.cur_gen == mp.gen) {
        const uint32_t s0 = mp.seeks; do_seek(0);
        if (mp.seeks != s0 || ++tempo_tries > TEMPO_SEEK_TRIES) tempo_pend = 0u;
    }
    if (mp.state != MPS_DEC) return;
    for (uint32_t k = 0; k < PUMP_DECODE_STEPS; k++) {
        aout_snap_t sn = aout_snap(); uint32_t fill = aout_fill(&sn);
        gov_publish(&mp_gov, 1, fill, &mp.gov_mode, &mp.degrade);
        if (!gov_decode_wanted(&mp_gov, fill)) break;
#if P2_FLAC
        if (is_flac) { if (flac_pass(s)) break; continue; }
#endif
        /* a cue segment handed on to the next one needs a free timeline slot at the boundary */
        if ((cs.cont && mp_tl.n >= TL_MAX) ||
            aout_room() < (tempo_q8[mp.tempo_idx] == Q8_ONE ? MP3_BLOCK_PAIRS : TEMPO_OUT_CAP)) { mp.stalls++; break; }      /* the whole output of one decoded block must fit before it is decoded */
        pcm_blk_t b;
#if MERA_STAGES
        const uint32_t sc0 = mera_rdcycle(), si0 = mera_rdinstret();
#endif
        uint32_t t0 = cycles();
        mp3d_step_t st = mp3d_step(&DEC, s, RING_PTR, &b);
        uint32_t dt = cycles() - t0; if (dt > mp.dec_max_cyc) mp.dec_max_cyc = dt; mp.dec_steps++;
#if MERA_STAGES
        stage_fold(mera_rdcycle() - sc0, mera_rdinstret() - si0);
#endif
        if (st == MS_BLOCK) { mp.dec_us += dt / (CLK_HZ / 1000000u); mp.dec_blocks++; mp.dec_avg_us = mp.dec_us / mp.dec_blocks; }
        mp.frames = DEC.frame_idx; mp.errors = DEC.errors; mp.resyncs = DEC.resyncs; mp.pairs_out = DEC.pairs_out; mp.pairs_total = DEC.pairs_total; mp.ch = DEC.ch;
        if (st == MS_BLOCK && skip_pending && skip_first_block(s)) continue;         /* skip silence / a chapter mark or cue start: the lead seek, dropping this first block */
        if (st == MS_BLOCK) {
            const uint32_t q8 = tempo_q8[mp.tempo_idx], neutral = q8 == Q8_ONE;
            if (!neutral && !tempo_active) { tempo_start(&tempo_st, DEC.rate, (uint8_t)b.ch, q8); tempo_active = 1; }      /* (re)start the stretcher at the first block of a segment */
            uint32_t npb = b.pairs;                                                  /* the pairs of this block that belong to the track */
            if (cs.cue && !(npb = cue_mp3_pre(&b, DEC.pairs_total, !seg_open_))) { bad_run++; track_ended(); break; }
            if (!seg_open_) {
                if (!cur_rate || DEC.rate != cur_rate) {                 /* a rate we are not at: only legal on an empty ring (flushed or drained) */
                    aout_set_rate(DEC.rate, cymo_present_); cur_rate = DEC.rate; mp.rate = DEC.rate; mp.rate_changes++;
                }
                const uint32_t lim = cs.cue ? cs.lim : DEC.pairs_total;                  /* a cue segment's stretch ends at the segment's end */
                const uint32_t rest = lim > b.src_pos ? lim - b.src_pos : 0u;
                tl_seg_t *g = tl_open(&mp_tl, mp.gen, b.src_pos, neutral ? rest : (uint32_t)(((uint64_t)rest * Q8_ONE) / q8), neutral ? 0u : TEMPO_SEG_TOL, neutral ? 1u : Q8_ONE, neutral ? 1u : (uint16_t)q8, neutral ? 0u : TLF_TEMPO);
                if (!g) break;
                seg_open_ = 1; seg_gain[g->gen & 3u].gen = g->gen; seg_gain[g->gen & 3u].g = dec_g; seg_gain[g->gen & 3u].id = lp.cur_id; seg_gain[g->gen & 3u].rel0 = cs.start;
            }
            if (fade_pending) { fade_pending = 0; heard_g = dec_g; heard_gain_gen = mp.gen; gain_apply_heard(); aout_fade_in(mp.gain_tgt); }
            uint32_t acc;
            if (neutral) acc = aout_put(b.pcm, npb, b.ch == 2u);
            else {
                tempo_n = 0; tempo_total = 0; tempo_acc = 0;
                tempo_frame(&tempo_st, b.pcm, npb * b.ch, b.ch == 2u); tempo_flush();
                acc = 0; mp.tempo_out = tempo_total;       /* (tl_put was done block by block) */
            }
            if (neutral) { cue_account(acc); if (acc < npb) mp.stalls++; }
            else if (cs.cue) cue_mp3_tempo_took(npb);
            if (cue_end) { cue_end = 0; track_ended(); break; }                      /* a cue segment that nothing continues ends here, not at the end of the file */
        } else if (st == MS_EOF) { track_ended(); break; }
        else if (st == MS_ERROR) { mp.state = MPS_IDLE; break; }
        else { mp.need_data++; break; }
    }
}

SMALL void mp3play_heard(void)
{
#if P2_FLAC
    if (ft_active) { mp.f2_ferr = ft.rec.frame_errors; mp.f2_resync = ft.rec.resyncs; mp.f2_silent = (uint32_t)ft.rec.silent_pairs; mp.f2_wraps = ft.wraps; mp.f2_probes = ft.seek_probes; mp.f2_repos = ft.repositioned; }
#endif
#if P2_FLAC && TAU_LPC_FW
    mp.lpc_slots = tau_lpc_stat_samples; mp.lpc_timeout = tau_lpc_stat_timeout;
#endif
    mp.poly_silent = tau_poly_stat_silent; mp.poly_fail = (tau_poly_stat_silent || !caps.poly) ? 1u : 0u;
    mp.poly_on = (uint32_t)tau_poly_hw_enable; mp.poly_slots = tau_poly_stat_slots; mp.poly_mismatch = tau_poly_stat_mismatch; mp.poly_timeout = tau_poly_stat_timeout;
    aout_snap_t s = aout_snap(); uint32_t h = aout_heard(&s);
    tl_advance(&mp_tl, h);
    const tl_seg_t *g = tl_current(&mp_tl, h);
    mp.cur_valid = g != 0;
    if (g) {
        mp.cur_gen = g->gen; mp.cur_pos = tl_pos(g, h);
        { uint32_t hid = seg_gain[g->gen & 3u].gen == g->gen ? seg_gain[g->gen & 3u].id : lp.cur_id;
          if (!np.valid || np.id != hid || np.gen == 0u) { np_refresh(g, hid); np.valid = 1; }
          const uint32_t r0 = seg_gain[g->gen & 3u].gen == g->gen ? seg_gain[g->gen & 3u].rel0 : 0u;       /* a cue track counts from its own start */
          np.pos = mp.cur_pos > r0 ? mp.cur_pos - r0 : 0u; np.rate = mp.rate;
          np.total = g->expect ? (g->num == g->den ? g->src_start + g->expect : g->src_start + (uint32_t)(((uint64_t)g->expect * g->den) / g->num)) - r0 : 0u;
          if (!np.total && r0 == 0u && !is_flac) np.total = scrub_total_est(0u, library_secs(hid), mp.rate); }      /* an untagged MP3: the library's length (bar, scrub, seek) */
        if (g->gen != heard_gain_gen && seg_gain[g->gen & 3u].gen == g->gen) {      /* SEG_ENTER: the track now heard brings its own ReplayGain; the stage ramps over 5 ms */
            heard_gain_gen = g->gen; heard_g = seg_gain[g->gen & 3u].g; gain_apply_heard();
        }
    }
}

void mp3play_last_get(uint32_t *w) { w[0] = lastw[0]; w[1] = lastw[1]; }
void mp3play_last_restore(const uint32_t *w)
{
    lastp_t l; lastw[0] = lastw[1] = 0u; last_boot[0] = w[0]; last_boot[1] = w[1];
    if (lib_state != 1) { last_state = 5u; return; }
    if (!lastp_unpack(w, &l)) { last_state = (w[0] & 0x40000000u) ? 3u : 2u; return; }
    uint16_t *qb = library_queue_buf(); uint32_t st = 0;
    const uint32_t n = library_build_queue((uint8_t)l.kind, l.parent, 0, qb, 16384u, &st, 0);
    const int32_t pos = n ? lastp_find(qb, n, l.id) : -1;
    if (pos < 0) { last_state = 4u; return; }                            /* the library changed: the track is not in that queue any more */
    qsrc_kind = l.kind; qsrc_parent = l.parent;
    queue_set(&q, qb, n); q.pos = (uint32_t)pos; lp.qn = q.n; lp.cur_pos = q.pos; lp.shuffle = 0u;
    lastw[0] = w[0]; lastw[1] = w[1];
    np_refresh(0, l.id); np.valid = 1; last_state = 1u;                 /* Now Playing shows it, stopped */
}
void mp3play_settings_get(uint32_t *v) { v[0] = mp.volume; v[1] = q.repeat; v[2] = mp.rg_mode; v[3] = halcyon_saved; v[SF_XFEED] = mp3play_xfeed_get(); }
SMALL void mp3play_settings_set(const uint32_t *v)
{
    mp.volume = v[0]; q.repeat = (uint8_t)v[1]; lp.repeat = v[1];
    if (mp.rg_mode != v[2]) { mp.rg_mode = v[2]; rg_for_track(lp.cur_id); heard_g = dec_g; }
    gain_apply_heard();
    halcyon_restore(v[3]);                                       /* the saved preset (or one chosen in Core Settings) */
    mp3play_xfeed_set(v[SF_XFEED]);
}

/* ---- Now Playing data ---- */
static void np_copy(char *d, const char *s, uint32_t cap) { uint32_t i = 0; for (; s[i] && i + 1u < cap; i++) d[i] = s[i]; d[i] = 0; }
SMALL static void np_refresh(const tl_seg_t *g, uint32_t id)
{
    char t[64], a[64], b[64], q[32]; uint32_t cod = 0, ch = 0, kb = 0, hz = 0;
    library_meta(id, t, sizeof t, a, sizeof a, b, sizeof b);
    np_copy(np.title, t, sizeof np.title); np_copy(np.artist, a, sizeof np.artist); np_copy(np.album, b, sizeof np.album);
    uint32_t n = 0; q[0] = 0;
    if (library_facts(id, &cod, &ch, &kb, &hz)) {
        const char *cn = cod == 2u ? "FLAC " : "MP3 "; while (*cn) q[n++] = *cn++;
        if (kb && cod != 2u) { if (kb >= 100u) q[n++] = (char)('0' + kb / 100u); q[n++] = (char)('0' + (kb / 10u) % 10u); q[n++] = (char)('0' + kb % 10u); q[n++] = 'K'; q[n++] = ' '; }
        char k[8]; np_khz(k, hz); for (uint32_t i = 0; k[i]; i++) q[n++] = k[i]; q[n++] = ' ';
        const char *c = ch == 1u ? "MONO" : "STEREO"; while (*c) q[n++] = *c++;
        q[n] = 0;
    }
    np_copy(np.quality, q, sizeof np.quality);
    np.cover[0] = 0; if (!library_cover_path(id, np.cover, sizeof np.cover)) np.cover[0] = 0;
    np.id = id; np.gen++; (void)g;
}
uint32_t mp3play_degrade_now(void) { return mp.degrade; }
uint32_t mp3play_paused_now(void) { return (!mp.playing || mp.held) ? 1u : 0u; }
SMALL uint32_t mp3play_library(uint32_t *err, uint32_t *n_tracks) { *err = lib_err; *n_tracks = lib_n_tracks; return lib_state; }
SMALL const np_info_t *mp3play_np(void)
{
    np.fault = (uint32_t)(mp.poly_fail ? 1u : 0u);
    np.playing = mp.playing; np.held = mp.held; np.volume = mp.volume; np.rg_mode = mp.rg_mode; np.repeat = q.repeat; np.shuffle = lp.shuffle;
    const uint32_t hold = scrub_hold_active(&shold, np.pos, np.rate, mp.gen, cycles(), CLK_HZ / 1000u);
    np.scrub = mp.scrub_on || hold; np.pos_shown = mp.scrub_on ? mp.scrub_pos : hold ? shold.pos : np.pos;
    np.varispeed = mp.speed_idx != SPEED_IDX_ONE;
    np.tempo_q8 = np.varispeed ? (uint32_t)speed_num[mp.speed_idx] * Q8_ONE / speed_den[mp.speed_idx] : tempo_q8[mp.tempo_idx];
    np.gov = mp.gov_mode; np.degrade = mp.degrade;
    return &np;
}

/* Up next (the library's QUEUE tab). */
P2_COLD_TEXT uint32_t mp3play_upnext_add(const uint16_t *ids, uint32_t n, int next)
{
    uint32_t i = 0;
    while (i < n && un_add(q.up, ids[i], next)) i++;
    cue_repeek();
    return i;
}
P2_COLD_TEXT uint32_t mp3play_queue_src(uint32_t *parent) { *parent = qsrc_parent; return qsrc_kind; }
P2_COLD_TEXT void mp3play_ulist_deleted(uint32_t i)
{
    if (qsrc_kind != BK_ULIST || qsrc_parent < i) return;
    if (qsrc_parent > i) qsrc_parent--;
    else { qsrc_kind = LQ_ALL_NATURAL; qsrc_parent = 0; }              /* the list being played is gone: the queue goes on, shuffle off rebuilds from the whole library */
    lastp_t l; if (lastp_unpack(lastw, &l)) { l.kind = qsrc_kind; l.parent = qsrc_parent; lastp_pack(&l, lastw); }
}
P2_COLD_TEXT const un_t *mp3play_upnext(void) { return q.up; }
P2_COLD_TEXT const uint16_t *mp3play_queue(uint32_t *n) { *n = q.n; return q.ids; }
P2_COLD_TEXT uint32_t mp3play_upnext_edit(int op, uint32_t i)
{
    if (op == UNE_REMOVE) un_remove(q.up, i);
    else if (op == UNE_CLEAR) un_clear(q.up);
    else i = un_move(q.up, i, op == UNE_UP ? -1 : 1);
    cue_repeek();
    return i;
}
P2_COLD_TEXT void mp3play_upnext_play(uint32_t i)
{
    if (i >= q.up->n || !q.n) return;
    un_drop(q.up, i);
    flush_and_start(queue_next(&q, 0));
}
/* the queue's own track that follows once Up next is done; 0xFFFFFFFF at its end */
P2_COLD_TEXT uint32_t mp3play_upnext_then(void)
{
    if (!q.n) return 0xFFFFFFFFu;
    if (q.pos + 1u < q.n) return q.ids[q.pos + 1u];
    return q.repeat == RPT_ALL ? q.ids[0] : 0xFFFFFFFFu;
}

/* The next track to start begins at `pairs` of its file (an ID3 chapter): armed before mp3play_play_queue, used once by begin_track (cue_open). */
void mp3play_mark_arm(uint32_t pairs) { mark_lead_p = pairs; }

SMALL void mp3play_play_queue(uint32_t n, uint32_t start, uint32_t src_kind, uint32_t src_parent, int shuffled, uint32_t seed)
{
    if (!n) return;
    qsrc_kind = src_kind == LQ_ALL_SHUFFLED ? LQ_ALL_NATURAL : src_kind; qsrc_parent = src_parent;
    queue_set(&q, library_queue_buf(), n); q.pos = start < n ? start : 0u; q.seed = seed; q.shuffled = shuffled ? 1u : 0u; lp.shuffle = shuffled ? 1u : 0u; sl_note_queue(0u);
    flush_and_start(queue_cur(&q));
}

SMALL void mp3play_io_quiesce(void)
{
    uint32_t t0 = cycles();
    while (lp_stream.fl.active) {
        if (stream_wait_idle(&lp_stream, cycles(), slot_read_poll())) break;
        if ((uint32_t)(cycles() - t0) > IO_QUIESCE_MAX_S * CLK_HZ) break;
    }
}
/* The stream's foreground-read guard (fw2/stream/io_guard.h) is these two: aliases, so the port costs nothing. */
uint32_t stream_io_degrade(void) __attribute__((alias("mp3play_degrade_now")));
void stream_io_quiesce(void) __attribute__((alias("mp3play_io_quiesce")));

SMALL uint32_t mp3play_is_flac(void)
{
#if P2_FLAC
    return is_flac;
#else
    return 0;
#endif
}

SMALL uint32_t mp3play_pref_get(uint32_t id)
{
    switch (id) {
    case PREF_VOLUME: return mp.volume; case PREF_RG: return mp.rg_mode; case PREF_STRETCH: return mp.rate_mode;
    case PREF_SPEED: return mp.rate_mode == 1u ? mp.sel_pitch : mp.rate_mode == 2u ? mp.sel_stretch : 0u; case PREF_REPEAT: return q.repeat;
                  case PREF_SHUFFLE: return lp.shuffle ? 1u : 0u; case PREF_SEEKSTEP: return mp.seek_idx; case PREF_SKIPSIL: return mp.skip_on; }
    return 0;
}
SMALL void mp3play_pref_set(uint32_t id, uint32_t v)
{
    switch (id) {
    case PREF_VOLUME: mp.volume = v > 100u ? 100u : v; gain_apply_heard(); break;
    case PREF_RG: if (v < 3u && v != mp.rg_mode) { mp.rg_mode = v; rg_for_track(lp.cur_id); heard_g = dec_g; gain_apply_heard(); } break;
    case PREF_STRETCH: if (v < 3u && v != mp.rate_mode) { mp.rate_mode = v; rate_apply_mode(); } break;
    case PREF_SPEED: if (mp.rate_mode == 1u && v < 8u) { mp.sel_pitch = v; rate_apply_mode(); } else if (mp.rate_mode == 2u && v < 5u) { mp.sel_stretch = v; rate_apply_mode(); } break;
    case PREF_REPEAT: if (v < 3u) { q.repeat = (uint8_t)v; lp.repeat = v; } break;
    case PREF_SHUFFLE: shuffle_set(v); break;
    case PREF_SEEKSTEP: if (v < 4u) mp.seek_idx = v; break;
    case PREF_SKIPSIL: mp.skip_on = v ? 1u : 0u; break;                 /* takes effect at the next track opened */
    }
}
