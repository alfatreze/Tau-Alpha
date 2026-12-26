// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The MP3/FLAC transport's private interface: the state and the functions its parts share. The transport is ONE translation unit, mp3play.c, which includes its parts
 * (never compiled on their own: fw2/build.sh compiles mp3play.c alone) so that the compiler keeps its view of the whole module, as when it was one file.
 *   mp3play.c       the unit: the shared state, init, the pump (decode -> ring), the commands, what is heard, settings, preferences, Now Playing
 *   track_start.c   opening a track (MP3 or FLAC), starting and flushing, the end of a track
 *   flac_glue.c     the FLAC decoder in the pump (P2_FLAC): its buffer, its pass
 *   gain_glue.c     volume x ReplayGain, the gain dip, the 16-bit slot switch
 *   tempo_glue.c    speed (varispeed) and time stretch (tempo)
 * Nothing else includes this header; the public interface is mp3play.h. */
#ifndef P2_MP3PLAY_INTERNAL_H
#define P2_MP3PLAY_INTERNAL_H
#ifndef P2_FLAC
#define P2_FLAC 0                                         /* fw2/build.sh FLAC=0 */
#endif
#include "mp3play.h"
#include "../platform/mmio.h"
#include "../platform/platform.h"
#include "../aout/aout.h"
#include "../aout/halcyon.h"
#include "../stream/slot.h"
#include "../stream/library.h"
#define MP3D_COLD P2_COLD_TEXT                             /* the seek planner (once per seek) runs from the cold image */
#include "../cores/mp3_frames_core.h"
#include "../cores/gain_core.h"
#include "../cores/nowplaying_core.h"
#include "../cores/scrub_core.h"
#include "../cores/cue_seg_core.h"
#include "../cores/browse_core.h"
#include "../cores/lastplayed_core.h"
#include "../stream/skiplist.h"
#include "../decode/mp3v2/mera_stages.h"                  /* the stage counters (Diagnostic Build only; empty otherwise) */
#include "../decode/mp3_poly_hw.h"
#if P2_FLAC
#include "../decode/flac2_unit.h"
#if TAU_LPC_FW
#include "../decode/flac_lpc_hw.h"
#endif
#include <stdlib.h>
#ifndef FLAC_CHUNK
#define FLAC_CHUNK 8192u
#endif
#define FLAC_CH0_WORDS 5120u                              /* 20 KB from the decoder arena (shared with Mera: one codec is live at a time); a file with larger blocks is refused */
#define F2_OUT_PAIRS 64u                                  /* pairs per decoder call (512 B of int32) */
#define F2_PASS_PAIRS 1024u                               /* pairs decoded per pump pass: about 6 ms of decode, inside the 8 ms atomic-step budget (spec 8) */
#define F2_RES_BUDGET 512u                                /* residuals per call */
#endif
/* The decoder's state. FLAC's lives ON TOP OF the MP3 decoder's (`DEC`, 6.3 KB): only one codec is live at a time, and the 192 KB link has no room for both (spec 4 of the
 * review). dec_live says whether `DEC` holds a live MP3 decoder; a FLAC track overwrites it, an MP3 track re-initialises it. */
static union {
    mp3d_t m;
#if P2_FLAC
    struct { f2t_t t; uint8_t seek[1024]; int32_t out[2u * F2_OUT_PAIRS]; int16_t pcm[2u * F2_OUT_PAIRS]; } f;
#endif
} dv;
#define DEC (dv.m)
static uint8_t dec_live;
static scrub_hold_t shold;                                /* after a scrub's release: the target stays on screen until the seek has landed (cores/scrub_core.h) */
static seek_req_t sreq;                                   /* the absolute seek waiting for the transport (latest wins, cores/scrub_core.h) */
#if P2_FLAC
static int32_t *flac_ch0; static uint8_t is_flac, ft_active, dec_live; static uint32_t ft_total, ft_rate;
static uint32_t ft_cyc;                                   /* decode cycles since the last verified frame (for the per-frame average) */
#define ft (dv.f.t)
#define ft_seek_buf (dv.f.seek)
#define fl_out (dv.f.out)
#define fl_pcm (dv.f.pcm)
#endif
/* Tempo (spec 8.3): the Tau-written stretcher and funnel are reused unchanged. Staging ring: the PSRAM window at +6 MiB, planar (the library image, queue and dead-track bitmap are below it). */
#define TEMPO_PS_L ((volatile uint32_t *)(uintptr_t)0xA4600000u)
#define TEMPO_PS_R ((volatile uint32_t *)(uintptr_t)0xA4610000u)
#define MP3_BLOCK_PAIRS 1152u                             /* output pairs of the largest decoded MP3 block (one MPEG-1 Layer III frame): the room a block needs at tempo 1.00 */
#define Q8_ONE 256u                                       /* 1.00 in Q8 fixed point: the neutral tempo factor (tempo_q8[] entries are speed x 256) */
#define TEMPO_SEG_TOL 4096u                               /* pairs a stretched segment's put total may differ from its expected length (tl_open tol; neutral segments: 0, exact) */
#define PUMP_DECODE_STEPS 2u                              /* decode steps one pump pass may take (each re-asks the governor): the UI gets the CPU in between */
#define IO_QUIESCE_MAX_S 4u                               /* seconds mp3play_io_quiesce waits for the stream's read in flight at most */
#define TEMPO_SEEK_TRIES 20u                              /* pump passes the tempo restart's re-seek is retried before it is given up */
#define TEMPO_OUT_CAP 2100u                               /* output pairs one decoded block can yield: 1152 / 0.75 = 1536 at the slowest offered speed, plus a hop (512) */
#define TEMPO_SLICE 1                                     /* the RAM diet's slice mode (host-equivalent): about 1.75 KB less on-chip RAM */
/* The stretched output goes to the ring in blocks of 128 pairs as it is produced; the room for the whole output of a decoded block is checked BEFORE decoding it, so no block is ever refused. */
#define TEMPO_BLK 128u
static int16_t tempo_buf[2u * TEMPO_BLK]; static uint32_t tempo_n, tempo_total, tempo_acc, tempo_over;
static void tempo_flush(void);
#define TEMPO_PUSH(l, r) tempo_push((l), (r))
static inline int tempo_push(int16_t l, int16_t r) { tempo_buf[2u * tempo_n] = l; tempo_buf[2u * tempo_n + 1u] = r; tempo_n++; tempo_total++; if (tempo_n == TEMPO_BLK) tempo_flush(); return 1; }
#define WS_DATA
#include "../cores/tempo_core.h"
static tempo_t tempo_st; static uint8_t tempo_active;
static uint8_t tempo_pend, tempo_tries;              /* a tempo change waits for its re-seek; the pump passes it has been tried (TEMPO_SEEK_TRIES) */
#define SMALL __attribute__((optimize("Os")))      /* not on the decode path: smaller code is what the 192 KB link needs */
#include "../platform/linker_syms.h"
#define RING_PTR ((const uint8_t *)(uintptr_t)(0xC0000000u + (uint32_t)(uintptr_t)&_ring_start))
#define RING_OFF ((uint32_t)(uintptr_t)&_ring_start)
#define RING_SZ  0x6000u
enum { MPS_IDLE = 0, MPS_DEC = 1, MPS_ENDDRAIN = 2, MPS_WAITRATE = 3 };
static queue_t q;
static int cymo_present_; static uint32_t cur_rate;
static int seg_open_; static uint8_t fade_pending;
static uint32_t skip_lead_p, skip_tail_p; static uint8_t skip_pending;       /* skip silence: the numbers for the track being opened, applied at its first decoded block */
static uint32_t qsrc_kind = LQ_ALL_NATURAL, qsrc_parent;      /* how the current queue was made (to rebuild its natural order)*/
static np_info_t np;
/* cue tracks (cores/cue_seg_core.h, transport/cue_glue.c): the segment being DECODED, the lead seek the track opens with (a cue start or a chapter mark), a one-shot mark from MPA_PLAY_MARK */
static cseg_t cs; static uint32_t cue_lead, mark_lead_p; static uint8_t cue_end;
static int cue_open(uint32_t id);
uint32_t last_state, last_boot[LASTP_WORDS];                                  /* Info: how the restore went (0 not tried, 1 restored, 2 no record, 3 check failed, 4 the track is not in that queue, 5 no library) and the three words read at boot */
static uint32_t lastw[LASTP_WORDS];                                         /* the last played track as persisted words (cores/lastplayed_core.h) */
/* The gain of each segment (volume x ReplayGain) is applied when the segment is HEARD; the table is keyed by the segment's generation. */
static struct { uint32_t gen; gain_trk_t g; uint32_t id, rel0; } seg_gain[4]; static gain_trk_t dec_g, heard_g = { 32768u, 32768u }; static uint32_t heard_gain_gen;
static uint8_t bad_run;                                   /* consecutive tracks that produced no verified frame (refused or failed): the list stops after 8 instead of cycling forever */

/* across the parts */
static void tempo_flush(void);
static void speed_apply(void);
static void tempo_set(uint32_t i);
static void rate_apply_mode(void);
static void tempo_step(int dir);
static void gain_apply_heard(void);
static void rg_for_track(uint32_t id);
static void dip_poll(void);
static void start_from(uint16_t id);
static void flush_and_start(uint16_t id);
static void track_ended(void);
static void np_refresh(const tl_seg_t *g, uint32_t id);
#if P2_FLAC
static void flac_release(void);
static int flac_begin(void);
static int flac_pass(stream_t *s);
#endif
#endif
