// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 S6 MP3 transport: the S4 list walker with a decoder: Mera through the frame driver into the real ring, a timeline segment per track (the P3 accounting runs
 * on the device), the governor deciding how much to decode per pass. A natural end into a next track of the SAME rate goes straight on (no flush: gapless by construction);
 * a different rate drains the ring first. Keys: A play, B hold/resume, Left/Right previous/next (flush), X shuffle. */
#ifndef P2_MP3PLAY_H
#define P2_MP3PLAY_H
#include <stdint.h>
#include "../cores/upnext_core.h"
#include "player_state.h"
#include "mp3play_status.h"
#include "../cores/timeline_core.h"
#include "../cores/governor_core.h"
#include "../cores/sleep_core.h"
typedef struct {
    uint32_t gen, rate, playing, held, cur_valid, cur_gen, cur_pos, acct_bad, stalls, gov_mode, degrade;
    uint32_t state, frames, errors, resyncs, pairs_out, pairs_total, seg_put, gapless_next, drain_next, rate_changes, ended, scrubs, seek_waits, scrub_on, scrub_pos;
    uint32_t dec_max_cyc, dec_steps, need_data, ch, init_fail, non_mp3, seeks, seek_fail, seek_ign, seek_to, volume, rg_mode, gain_tgt, rg_factor, rg_cap, dec_us, dec_blocks,
             dec_avg_us, poly_on, poly_slots, poly_mismatch, poly_timeout, tempo_idx, speed_idx, rate_mode, sel_pitch, sel_stretch, seek_idx, skip_on, skip_lead, skip_tail,
             skip_applied, skip_ign, tempo_out, flac_waits, flac_refused, flac_err, lpc_slots, lpc_timeout, seg_put_track,
             /* the new FLAC decoder (P2_FLAC): damaged frames, resyncs, silent pairs, bridge uses, seek probes, bytes skipped by repositioning */
             poly_fail, poly_silent, f2_ferr, f2_resync, f2_silent, f2_wraps, f2_probes, f2_repos, f2_staged_max, f2_rollbacks,
             /* cue tracks: hand-overs into the next segment without a seam, segments refused as invalid (start past the file end), cue tracks of a codec this build cannot cut refused */
             cue_hand, cue_bad, cue_refused;
#if P2_DIAG
    /* Diagnostic Build of Mera only (fw2/diag_features.json "mera_stage_counters"): cumulative sums over every mp3d_step, in units of 64 CPU cycles (0.96 us at
     * 66.67 MHz; exact: the remainder is carried) and, for st_instr, of 64 retired instructions; a 32-bit sum wraps after ~68 minutes of decoding, so the delta of a
     * 30-60 s JTAG watch window is never ambiguous. Divide by the delta of dec_blocks for per-block figures (tools/dbg/stage_report.py). st_step is every mp3d_step,
     * st_outside = st_step - the frame call (refill, stream copy, sync search, confirmation, trim), st_fa = the frame call - the other five stages (fw2/decode/mp3v2/mera_stages.h). */
    uint32_t st_step, st_instr, st_outside, st_fa, st_fb, st_fc, st_alias, st_imdct, st_dct;
#endif
} mp_t;
extern mp_t mp;
extern tl_t mp_tl;
extern gov_t mp_gov;
void mp3play_init(int cymo_present);
enum { MPA_PLAYPAUSE = 1, MPA_RESTART, MPA_NEXT, MPA_PREV, MPA_SEEK, MPA_VOL, MPA_ALBUM, MPA_REPEAT, MPA_SHUFFLE, MPA_TEMPO, MPA_SEEK_ABS,
       MPA_PLAY_MARK };                 /* MPA_PLAY_MARK: start the current track at the mark in `arg` (absolute source pairs of its file; an ID3 chapter start) */
extern uint8_t mp3play_accept_all;               /* Settings > Diagnostics > Accept all rates (FLAC above 48 kHz is decoded); read by Settings and Info, changed only through the setter */
static inline void mp3play_accept_all_set(uint8_t on) { mp3play_accept_all = on; }
void mp3play_dip_begin(void);                     /* a gain dip around a change that would be heard as a step (Halcyon recall) */
void mp3play_dip_end(void);
uint32_t mp3play_xfeed_get(void);                 /* headphone crossfeed, 0 off .. 3 strong; the choice is kept on a bitstream without it */
void mp3play_xfeed_set(uint32_t mode);
int mp3play_xfeed_present(void);
void mp3play_act(uint32_t act, int32_t arg);      /* arg: seconds (seek), source pairs (seek_abs: queued, latest wins), steps (volume, tempo), +1/-1 (album) */
void mp3play_scrub_set(uint32_t on, uint32_t pos_pairs);   /* a scrub in progress: the clock and bar show pos_pairs; nothing is sought until the release */
void mp3play_pump(void);
void mp3play_heard(void);
/* What the Now Playing view shows, refreshed by mp3play_heard() (text only when the heard track changes). */
typedef struct {
    char title[64], artist[64], album[64], quality[32], cover[120];   /* 64: the index keeps up to 63 characters; the Now Playing text scrolls when it is wider than its box (issue 020) */
    uint32_t gen, id, pos, total, rate;          /* pos/total in source pairs of the HEARD track; total 0 = unknown; gen changes with the track */
    uint32_t scrub, pos_shown;                   /* a scrub is in progress; the position the clock and the bar show (the scrub's, else pos) */
    uint32_t playing, held, volume, rg_mode, repeat, shuffle, tempo_q8, varispeed, valid, gov, degrade, fault;       /* fault: the required MP3 window unit is missing or failed (stereo MP3 would be silent) */
} np_info_t;
const np_info_t *mp3play_np(void);
uint32_t mp3play_library(uint32_t *err, uint32_t *n_tracks);   /* the library's state (0 not loaded, 1 loaded, 2 failed), its LIB_E_* code and its track count: the Now Playing fallback screens need them */
/* Track-start latency (cores/stream_core.h P2_STREAM_LAT=1 only; written by transport/track_start.c): starts, the ones that waited for a read in flight, the longest such wait, the longest start (cycles). */
extern uint32_t bt_n, bt_wait_n, bt_wait_max, bt_max;
/* Play a queue the library just built (u16 ids in library_queue_buf()): n tracks, starting at `start`. `src_kind`/`src_parent` remember how to rebuild its natural order (X shuffle off). */
void mp3play_mark_arm(uint32_t pairs);                 /* the next track started begins at this many source pairs into its file (a chapter mark); call before mp3play_play_queue */
void mp3play_play_queue(uint32_t n, uint32_t start, uint32_t src_kind, uint32_t src_parent, int shuffled, uint32_t seed);
/* The persisted values (cores/settings_core.h order: volume, repeat, ReplayGain mode). */
extern uint32_t last_state, last_boot[2];             /* Info: the restore's outcome and the three words read at boot */
void mp3play_last_get(uint32_t *w2);                  /* the last played track as two persisted words (cores/lastplayed_core.h): what to save */
void mp3play_last_restore(const uint32_t *w2);        /* at boot, after the library is loaded: queue the saved track (stopped; A plays it) if the two words are a valid record that still matches the library */
uint32_t mp3play_sleep_get(sleep_rec_t *r);            /* Pocket sleep (transport/sleep_glue.c): the player as a resume record, 0 when there is nothing to record now */
void     mp3play_sleep_now(uint32_t *id, uint32_t *pos, uint32_t *started, uint32_t *rate);
uint32_t mp3play_sleep_apply(const sleep_rec_t *r);    /* rebuild the queue and start the track at the record's pair (held if it was); 0 when the library does not fit */
void mp3play_settings_get(uint32_t *vals);
void mp3play_settings_set(const uint32_t *vals);
/* The preferences the Settings menu edits (the first three of cores/settings_core.h are also persisted). Values: volume 0..100, ReplayGain 0..2, time stretch mode 0..2
 * (Normal, Pitch, Stretch), speed 0..7 (Pitch: 0.85 .. 2.00x) or 0..4 (Stretch: 1.10 .. 2.00x) in the mode's own list, repeat 0..2, shuffle 0..1, seek step index 0..3
 * (10/30/60/120 s). */
enum { PREF_VOLUME = 0, PREF_RG, PREF_STRETCH, PREF_REPEAT, PREF_SHUFFLE, PREF_SEEKSTEP, PREF_SKIPSIL, PREF_SPEED, PREF_COUNT };
void     mp3play_a16_set(uint32_t on);        /* Diagnostics: the 16-bit I2S slot (gain dips around the change) */
uint32_t mp3play_a16_get(void);
uint32_t mp3play_is_flac(void);
uint32_t mp3play_pref_get(uint32_t id);
void     mp3play_pref_set(uint32_t id, uint32_t v);
/* Up next: a temporary list played before the queue goes on (cores/upnext_core.h). */
enum { UNE_REMOVE, UNE_CLEAR, UNE_UP, UNE_DOWN };
uint32_t mp3play_upnext_add(const uint16_t *ids, uint32_t n, int next);      /* -> how many fitted */
const un_t *mp3play_upnext(void);
const uint16_t *mp3play_queue(uint32_t *n);                       /* the play queue in its current order (for "save as playlist") */
uint32_t mp3play_upnext_edit(int op, uint32_t i);    /* -> the entry's place after a move */
void mp3play_ulist_deleted(uint32_t i);        /* user playlist i was removed: the queue's source and the last-played word follow */
void mp3play_upnext_play(uint32_t i);                                       /* play entry i now; the entries before it are dropped */
uint32_t mp3play_queue_src(uint32_t *parent);                               /* the browser level (BK_*) the play queue was made from, or LQ_ALL_NATURAL */
uint32_t mp3play_upnext_then(void);                                         /* the queue's track after Up next, 0xFFFFFFFF = none */
#endif
