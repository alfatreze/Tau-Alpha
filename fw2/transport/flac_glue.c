// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "mp3play_internal.h"

/* The FLAC decoder in the pump: its channel buffer from the decoder arena and one pass of decoding into the ring. */
#if P2_FLAC
static void flac_release(void) { if (flac_ch0) { free(flac_ch0); flac_ch0 = 0; } ft_active = 0; }
SMALL static int flac_begin(void)
{
    flac_release();
    flac_ch0 = (int32_t *)malloc(FLAC_CH0_WORDS * 4u);
    if (!flac_ch0) { mp.init_fail++; return 0; }
    flac2_init(&ft, ft_seek_buf, sizeof ft_seek_buf, flac_ch0, FLAC_CH0_WORDS);
    lp_stream.chunk = FLAC_CHUNK;                                    /* a 24-bit stream needs about 200 KB/s: fewer, larger card reads */
    flac2_begin(&ft, &lp_stream, lp.expect);                         /* (re)opens the stream at byte 0; the metadata is read by the pump */
    ft_active = 1; ft_cyc = 0; ft_total = 0; ft_rate = 0;
    return 1;
}

/* One pump pass of the FLAC decoder (about 1,024 pairs, 6 ms): off the hot path and compiled for size. Returns 1 when the caller's loop should end (no track open). */
SMALL static int flac_pass(stream_t *s)
{
    if (!ft_active) return 1;
    for (uint32_t done = 0; done < F2_PASS_PAIRS; ) {
        if (ft.phase == F2T_PH_PLAY && aout_room() < ft.op.si.max_bs + F2_OUT_PAIRS) { mp.stalls++; break; }      /* a frame in progress holds its staged pairs in the ring: room for the rest of it and one more call */
        if (!seg_open_ && mp_tl.n >= TL_MAX) { mp.stalls++; break; }          /* no free timeline slot for the pairs of a new stretch: wait for the heard side to pop one */
        if (cs.cont && mp_tl.n >= TL_MAX) { mp.stalls++; break; }              /* a cue segment handed on to the next one needs a free slot at the boundary */
        uint32_t np = 0, t0f = cycles(); int ev = 0;
        int r = flac2_step(&ft, s, RING_PTR, fl_out, F2_OUT_PAIRS, F2_RES_BUDGET, &np, &ev);
        uint32_t dtf = cycles() - t0f; ft_cyc += dtf; if (dtf > mp.dec_max_cyc) mp.dec_max_cyc = dtf; mp.dec_steps++;
        if (r == F2T_NEED) { mp.need_data++; break; }
        if (r == F2T_OPENED) {
            const f2_info_t *si = &ft.op.si;
            if ((si->rate > 48000u && !mp3play_accept_all) || si->channels > 2u || si->bps > 24u || si->max_bs > FLAC_CH0_WORDS) { mp.flac_refused++; bad_run++; track_ended(); break; }
            ft_total = (uint32_t)si->total; ft_rate = si->rate; mp.ch = si->channels; mp.pairs_total = ft_total;
            if (!cue_opened(ft_total)) { bad_run++; track_ended(); break; }       /* the segment, the lead seek of a cue track or a chapter mark */
            continue;
        }
        if (r == F2T_END) { track_ended(); break; }
        if (r == F2T_FAIL) { mp.errors++; mp.flac_err = ft.why; if (ft.why == F2T_WHY_NOTFLAC || ft.why == F2T_WHY_UNSUPPORTED) mp.flac_refused++; bad_run++; aout_rollback(); track_ended(); break; }
        if (r != F2T_PAIRS) continue;                                              /* F2T_WORK: metadata, scanning, a seek probe */
        const uint32_t bps = ft.op.si.bps;
        if (!seg_open_ && np) {                                                    /* the first pairs of a stretch: its source position and length are known now (after a seek, `base` is the target) */
            if (!cur_rate || ft.op.si.rate != cur_rate) { aout_set_rate(ft.op.si.rate, cymo_present_); cur_rate = ft.op.si.rate; mp.rate = ft.op.si.rate; mp.rate_changes++; }
            uint32_t b0 = (uint32_t)ft.base, rest = cs.lim > b0 ? cs.lim - b0 : 0u; cs.pos = b0;
            tl_seg_t *g = tl_open(&mp_tl, mp.gen, b0, rest, 0u, 1u, 1u, 0u);
            if (!g) { aout_rollback(); ft.staged = 0; break; }
            seg_open_ = 1; seg_gain[g->gen & 3u].gen = g->gen; seg_gain[g->gen & 3u].g = dec_g; seg_gain[g->gen & 3u].id = lp.cur_id; seg_gain[g->gen & 3u].rel0 = cs.start;
            if (fade_pending) { fade_pending = 0; heard_g = dec_g; heard_gain_gen = mp.gen; gain_apply_heard(); aout_fade_in(mp.gain_tgt); }
        }
        if (seg_open_ && mp_tl.n) {                                                 /* a seek whose first frame was damaged: the core recomputed the base against the next one; correct the still-empty segment */
            tl_seg_t *g0 = tl_at(&mp_tl, (uint8_t)(mp_tl.n - 1u)); uint32_t b1 = (uint32_t)ft.base;
            if (!g0->put && g0->src_start != b1) { g0->src_start = b1; g0->expect = cs.lim > b1 ? cs.lim - b1 : 0u; cs.pos = b1; }
        }
        if (ev & F2_EV_FRAME_BAD) { aout_rollback(); mp.f2_rollbacks++; mp.errors++; continue; }
        const uint32_t npa = cs.cue ? cue_cap(np) : np;                                         /* a cue segment is cut at its end unless the next entry continues it */
        if (np) {
            for (uint32_t i = 0; i < 2u * np; i++) {                              /* int32 -> the 16-bit ring (the rounding of the 24-bit path; a valid 16-bit stream needs none) */
                int32_t v = fl_out[i];
                if (bps > 16u) { const int sh = (int)(bps - 16u); v = (v + (1 << (sh - 1))) >> sh; } else if (bps < 16u) v <<= (int)(16u - bps);
                if (v > 32767) v = 32767; else if (v < -32768) v = -32768;
                fl_pcm[i] = (int16_t)v;
            }
            uint32_t acc = (ev & F2_EV_SILENCE) ? aout_put(fl_pcm, npa, 1) : aout_put_staged(fl_pcm, npa, 1);
            if (acc < npa) { mp.stalls++; mp.acct_bad++; }
            if (ev & F2_EV_SILENCE) cue_account(acc);
            done += np;
        }
        if (ev & F2_EV_FRAME_OK) {
            uint32_t n2 = aout_staged(); if (n2 > mp.f2_staged_max) mp.f2_staged_max = n2;
            aout_commit(); cue_account(n2);
            bad_run = 0; mp.frames++; mp.dec_us += ft_cyc / (CLK_HZ / 1000000u); mp.dec_blocks++; mp.dec_avg_us = mp.dec_us / mp.dec_blocks; ft_cyc = 0; mp.pairs_out = mp.seg_put;
        }
        if (cue_end) { cue_end = 0; track_ended(); break; }                       /* a cue segment that nothing continues ends here, not at the end of the file */
    }
    return 0;
}
#endif
