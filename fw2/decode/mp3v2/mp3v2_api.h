// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/decode/mp3v2/mp3v2_api.h -- MP3 decoder v2 ("Mera"): the decoder interface (work package WP-10; state layout version 2 from WP-18).
 *
 * The behaviour behind every declaration is docs/specs/reference/MP3_V2_CONTRACT.md (rules M-xxx); a field or function whose comment cites a rule means that rule.
 * Implemented by fw2/decode/mp3v2/mp3v2_decode.c (WP-18) with the stages front_a/b/c.c, imdct.c, dct32.c and unit_glue.c; no firmware build includes it yet
 * (WP-19; sim/test_mp3v2_api_header.py checks that nothing outside Mera's own sources does). It must compile standalone with -std=c11 on the
 * host and on rv32 (riscv-none-elf-gcc -march=rv32im -mabi=ilp32); it includes nothing but <stdint.h> and <stddef.h>, and it holds no definitions.
 * Changing a type, a constant or an enum value here is a contract change: bump MP3V2_API_VERSION and record it in docs/project/AUDIT_TRAIL.md.
 *
 * Layers (contract section 2): the FRAME DRIVER (fw2/cores/mp3_frames_core.h: tags, sync, Xing/Info/LAME, trim, skip, seek plan, P3) calls this DECODER with one whole
 * frame in a linear buffer; the decoder writes one frame of untrimmed int16 PCM and reports a status. The driver's output block is mp3v2_blk_t below. */
#ifndef FW2_DECODE_MP3V2_MP3V2_API_H
#define FW2_DECODE_MP3V2_MP3V2_API_H
#include <stdint.h>
#include <stddef.h>

#define MP3V2_API_VERSION 2u          /* 2 (WP-18, 2026-12-02): the state regions of the real back end (full-storage overlap, out-of-place subband buffer), stats.mixed8k */

/* ---------------------------------------------------------------- compile-time feature flags (D-C02 D2). 1 = built; the shipped default follows D2. */
#ifndef MP3V2_LSF
#define MP3V2_LSF 1                       /* MPEG-2 LSF (16/22.05/24 kHz, 576 samples per frame) */
#endif
#ifndef MP3V2_MPEG25
#define MP3V2_MPEG25 1                    /* MPEG-2.5 (8/11.025/12 kHz); needs MP3V2_LSF; NEW against Helix as built (12-bit sync), contract M-704 */
#endif
#ifndef MP3V2_INTENSITY
#define MP3V2_INTENSITY 1                 /* intensity stereo (cold code) */
#endif
#ifndef MP3V2_MIXED
#define MP3V2_MIXED 1                     /* mixed blocks (cold set-up) */
#endif

/* ---------------------------------------------------------------- sizes from the frame layout of ISO/IEC 11172-3 and 13818-3 (checked by the test) */
#define MP3V2_SPF_MPEG1 1152u             /* samples per channel per MPEG-1 Layer III frame (2 granules) */
#define MP3V2_SPF_LSF 576u                /* MPEG-2 and MPEG-2.5 (1 granule) */
#define MP3V2_GRANULE_SAMPLES 576u
#define MP3V2_SUBBANDS 32u
#define MP3V2_SLOTS_PER_GRANULE 18u       /* 18 slots of 32 samples per granule and channel */
#define MP3V2_MAX_CH 2u
#define MP3V2_PCM_SAMPLES_MAX 2304u       /* int16 values one frame call may write (1152 x 2) */
#define MP3V2_HDR_BYTES 4u
#define MP3V2_CRC_BYTES 2u
#define MP3V2_SIDE_MPEG1_MONO 17u
#define MP3V2_SIDE_MPEG1_STEREO 32u
#define MP3V2_SIDE_LSF_MONO 9u
#define MP3V2_SIDE_LSF_STEREO 17u
#define MP3V2_MAX_FRAME_BYTES 1441u       /* MPEG-1 320 kb/s at 32 kHz padded, and MPEG-2.5 160 kb/s at 8 kHz padded */
#define MP3V2_MIN_FRAME_BYTES 24u         /* MPEG-2 8 kb/s at 24 kHz */
#define MP3V2_MAX_PAYLOAD_BYTES 1428u     /* frame minus header and side information: MPEG-2.5 8 kHz 160 kb/s mono */
#define MP3V2_RESERVOIR_MPEG1 511u        /* main_data_begin is 9 bits */
#define MP3V2_RESERVOIR_LSF 255u          /* 8 bits */
#define MP3V2_MAIN_DATA_BYTES 1932u       /* max over versions of reservoir + payload (MPEG-1 mono: 511 + 1420 = 1931), rounded up to 4 */
#define MP3V2_GRANULE_WORDS 1157u         /* spectrum.h mp3v2_granule_t: xr[2][576], meta[2] (8 B each), nch and padding = 4,628 B */
#define MP3V2_IMDCT_STATE_WORDS 578u      /* imdct.h mp3v2_imdct_state_t per channel: prev[32][18] (FULL storage, WP-16), wide, sat = 2,312 B */
#define MP3V2_SUB_WORDS 576u              /* channel 0's subband samples [18][32] (the WP-16 IMDCT writes out of place); the front end's scratch before that */
#define MP3V2_WORK_WORDS 64u              /* one slot's 32 window-unit words for each of the two channels */
#define MP3V2_SCF_BYTES 64u               /* per channel: long scale factors [22] and short [13][3] (61 used) */
#define MP3V2_DECODER_DELAY 529u          /* the standard filterbank's delay; mp3_trim.h relies on it (M-401) */
#define MP3V2_PREGAIN_UNITY 32768u        /* Q15 1.0 (M-502) */
#define MP3V2_STATE_BYTES_BUDGET 10240u   /* the expected state size (plan 2.3: 9.7-10.5 KB) */
#define MP3V2_STATE_BYTES_CAP 14336u      /* the hard gate (plan 2.3: arena at most 14 KB) */
#define MP3V2_STACK_BYTES_MAX 1536u       /* worst stack of one decode call (plan gate; Helix peak 1,672 B) */
#define MP3V2_PREROLL_MAX_FRAMES 24u      /* cap of mp3v2_preroll_frames() (M-603) */

/* ---------------------------------------------------------------- status of a frame call (M-301..M-312) */
typedef enum {
    MP3V2_ST_OK = 0,              /* frame decoded; spf x ch samples written; position + spf */
    MP3V2_ST_WARMUP = 1,          /* main_data_begin reaches before the bytes received since the last restart: spf samples of silence, position + spf, not an error */
    MP3V2_ST_CONCEALED = 2,       /* the frame could not be decoded: spf samples from a zero spectrum through the back end, position + spf, error counted (D13) */
    MP3V2_ST_DROPPED = 3,         /* an unconfirmed final frame (MP3V2_IN_UNCONFIRMED) could not be decoded: frame bytes consumed, no samples written */
    MP3V2_ST_NEED_DATA = -1,      /* fewer bytes than the header's frame length: nothing consumed, no state change */
    MP3V2_ST_SYNC_BAD = -2,       /* no valid Layer III header at in[0]: nothing consumed, no state change */
    MP3V2_ST_UNSUPPORTED = -3,    /* a valid header of a format this build does not decode (Layer I/II, free format, a version compiled out): nothing consumed */
    MP3V2_ST_BAD_ARG = -4         /* a null pointer or an uninitialised state */
} mp3v2_status_t;

/* ---------------------------------------------------------------- input flags (what the driver knows about the frame it passes) */
#define MP3V2_IN_TAG_FRAME   (1u << 0)   /* the driver found a Xing/Info/VBRI tag in this frame: decode it as one silent frame (M-402) */
#define MP3V2_IN_UNCONFIRMED (1u << 1)   /* accepted only by the end-of-stream rule (no following header seen): failure gives DROPPED, not CONCEALED (M-308) */

/* ---------------------------------------------------------------- output flags (frame info and driver block) */
#define MP3V2_F_DISCONT         (1u << 0)   /* the first frame after init or a restart, or after a state reset caused by a header change (M-205, M-311) */
#define MP3V2_F_CONCEALED       (1u << 1)
#define MP3V2_F_WARMUP          (1u << 2)
#define MP3V2_F_RATE_CHANGED    (1u << 3)   /* sample rate, version or channel count differs from the previous frame (M-311) */
#define MP3V2_F_TAG_FRAME       (1u << 4)
#define MP3V2_F_UNIT_SILENT     (1u << 5)   /* at least one slot was output as silence because the window unit is missing or failed (M-208) */
#define MP3V2_F_SATURATED       (1u << 6)   /* a saturation counter moved in this frame (M-805) */
#define MP3V2_F_PREGAIN_CHANGED (1u << 7)   /* the pre-gain differs from the previous frame's (M-503) */

/* ---------------------------------------------------------------- concealment reason (frame info `conceal`, M-306) */
typedef enum {
    MP3V2_CONCEAL_NONE = 0,
    MP3V2_CONCEAL_SIDE_INFO,      /* side information out of range (block_type 0 with window switching, big_values > 288, region counts past 576) */
    MP3V2_CONCEAL_SCALEFAC,       /* scale factors read past part2_3_length or past the main data */
    MP3V2_CONCEAL_HUFFMAN,        /* a Huffman code not in the table, or decoding past part2_3_length or past line 576 */
    MP3V2_CONCEAL_TOOL_OFF,       /* the frame uses intensity stereo or mixed blocks and this build has the tool compiled out */
    MP3V2_CONCEAL_MAIN_DATA       /* part2_3_length of the frame exceeds the main data available (reservoir + payload) */
} mp3v2_conceal_t;

/* ---------------------------------------------------------------- MPEG version and channel mode codes (Helix uses the same version numbers) */
enum { MP3V2_VER_MPEG1 = 0, MP3V2_VER_MPEG2 = 1, MP3V2_VER_MPEG25 = 2 };
enum { MP3V2_MODE_STEREO = 0, MP3V2_MODE_JOINT = 1, MP3V2_MODE_DUAL = 2, MP3V2_MODE_MONO = 3 };
enum { MP3V2_FMT_PCM16 = 0, MP3V2_FMT_PCM24_RESERVED = 1 };

/* ---------------------------------------------------------------- a parsed frame header (M-701..M-704): pure, shared by the driver and the decoder */
typedef struct {
    uint32_t rate_hz;
    uint16_t kbps;              /* never 0: free format is UNSUPPORTED */
    uint16_t frame_bytes;       /* header-declared length including padding and CRC */
    uint16_t spf;               /* 1152 or 576 */
    uint16_t side_bytes;        /* 17/32 (MPEG-1), 9/17 (LSF) */
    uint8_t  version;           /* MP3V2_VER_MPEG1 / _MPEG2 / _MPEG25 */
    uint8_t  layer;             /* always 3 when parsed OK */
    uint8_t  ch;                /* 1 for mono mode, else 2 (dual channel is decoded as two channels) */
    uint8_t  mode;              /* MP3V2_MODE_* */
    uint8_t  mode_ext;
    uint8_t  crc;               /* 1 = a 16-bit CRC follows the header (stepped over, not checked: D-C02 D2) */
    uint8_t  padding;
    uint8_t  emphasis;          /* reported, not applied (as Helix) */
} mp3v2_hdr_t;

/* ---------------------------------------------------------------- what one frame call reports (M-302) */
typedef struct {
    uint32_t consumed;          /* bytes of the input used: frame_bytes for every status >= 0, 0 for every status < 0 */
    uint32_t rate_hz;           /* source rate tag (8000..48000); the decoder never converts rates (D-C01) */
    uint16_t spf;               /* samples per channel written (status OK, WARMUP, CONCEALED) */
    uint16_t flags;             /* MP3V2_F_* */
    uint16_t pregain_q15;       /* the pre-gain applied to THIS frame (M-503) */
    uint16_t kbps;
    uint16_t main_data_begin;   /* from the side information (0 when the side information was unreadable) */
    uint8_t  ch;                /* 1 or 2, as decoded: the layout of `pcm` (M-202) */
    uint8_t  version;
    uint8_t  conceal;           /* mp3v2_conceal_t; MP3V2_CONCEAL_NONE unless CONCEALED or DROPPED */
    uint8_t  mode;
    uint16_t reserved;          /* 0 */
} mp3v2_frame_info_t;

/* ---------------------------------------------------------------- counters (M-801..M-806); zeroed by mp3v2_init, kept by mp3v2_reset */
typedef struct {
    uint32_t frames;            /* calls that consumed a frame (status >= 0) */
    uint32_t ok, warmup, concealed, dropped, tag_frames;
    uint32_t restarts;          /* mp3v2_reset calls plus state resets caused by a header change */
    uint32_t rate_changes;
    uint32_t sat_requant;       /* values clamped at the requantiser's format limit */
    uint32_t sat_imdct;         /* values clamped in antialias / IMDCT / overlap */
    uint32_t sat_word;          /* window-unit words clamped to +-(2^31 - 1) (unit ABI wrap rule) */
    uint32_t unit_silent_slots; /* slots output as silence (unit missing, timed out or disabled); mirrors tau_poly_stat_silent */
    uint32_t rail_samples;      /* output samples at -32768 or 32767: counted only by the registered diagnostic feature (rule 5), else 0 */
    uint32_t pregain_frames;    /* frames decoded with a pre-gain below unity */
    uint32_t warmup_run_max;    /* longest run of consecutive WARMUP frames */
    uint32_t last_conceal;      /* mp3v2_conceal_t of the latest CONCEALED or DROPPED frame */
    uint32_t mixed8k;           /* granules with an MPEG-2.5 8 kHz mixed block, decoded safely but not exactly (warning, M-314, D-C12); never concealed */
} mp3v2_stats_t;

/* ---------------------------------------------------------------- side information as the standard defines it (M-102) */
typedef struct {
    uint16_t part2_3_length, big_values, global_gain, scalefac_compress;
    uint8_t  window_switching, block_type, mixed_block, preflag, scalefac_scale, count1table_select;
    uint8_t  table_select[3], subblock_gain[3], region0_count, region1_count;
} mp3v2_gr_info_t;

typedef struct {
    uint16_t main_data_begin;
    uint8_t  private_bits, reserved;
    uint8_t  scfsi[MP3V2_MAX_CH][4];
    mp3v2_gr_info_t gr[2][MP3V2_MAX_CH];
} mp3v2_side_info_t;

/* ---------------------------------------------------------------- the decoder state: one object, no heap, no pointer inside (M-101..M-106).
 * Version 2 (WP-18): the regions of the back end as WP-16/WP-17 built it. spec, overlap and sub are typed by the stage headers (spectrum.h, imdct.h), which this
 * header may not include; mp3v2_decode.c maps them with static asserts on size and alignment, and only the decoder touches them (one type per region).
 * The budget of plan 2.3 (10,240 B) assumed a half-storage overlap and an in-place back end; the built back end needs 4,624 B of overlap and a 2,304-B subband
 * buffer, so the state is over that budget and under the cap (docs/specs/features/mera/MP3_V2_GRANULE_LOOP_NOTES.md, an owner decision). */
typedef struct {
    int32_t  spec[MP3V2_GRANULE_WORDS];                  /* 4,628 B: mp3v2_granule_t: the current granule's spectrum and metadata; the IMDCT consumes it in place */
    int32_t  overlap[MP3V2_MAX_CH][MP3V2_IMDCT_STATE_WORDS]; /* 4,624 B: mp3v2_imdct_state_t per channel */
    int32_t  sub[MP3V2_SUB_WORDS];                       /* 2,304 B: channel 0's subband samples (channel 1's go into spec's xr[0], consumed by then); the front end's
                                                            scratch (front C's reorder buffer, the per-channel geometry, bands and results) before the back end runs */
    int32_t  work[MP3V2_WORK_WORDS];                     /*   256 B: the words of one slot for the window unit (both channels) */
    uint8_t  main_data[MP3V2_MAIN_DATA_BYTES];           /* 1,932 B: reservoir (at the START, res_bytes long) + this frame's payload after it */
    uint8_t  scf[MP3V2_MAX_CH][MP3V2_SCF_BYTES];         /*   128 B: scale factors (granule 1 reuses granule 0 through scfsi) */
    mp3v2_side_info_t side;
    mp3v2_hdr_t hdr, prev_hdr;
    mp3v2_stats_t stats;
    uint16_t res_bytes;          /* valid reservoir bytes at the start of main_data (<= 511 / 255) */
    uint16_t since_restart;      /* payload bytes appended since the last restart, saturating at 511 (WARMUP rule M-304) */
    uint16_t pregain_q15;        /* applied from the next frame (M-503) */
    uint16_t pregain_last;       /* the value applied to the previous frame */
    uint8_t  have_prev;          /* prev_hdr is valid */
    uint8_t  discont_pending;    /* the next frame carries MP3V2_F_DISCONT */
    uint8_t  unit_ok;            /* the window unit passed its self-test at the last init or reset (M-209) */
    uint8_t  magic;              /* MP3V2_MAGIC after mp3v2_init (BAD_ARG otherwise) */
    uint8_t  reset_pending;      /* bit c: the next granule of channel c carries MP3V2_GRF_RESET (init, reset, header change) */
    uint8_t  reserved8[3];
    uint32_t warmup_run;
} mp3v2_state_t;
#define MP3V2_MAGIC 0xA5u

/* ---------------------------------------------------------------- the driver's output block: today's pcm_blk_t (mp3_frames_core.h) plus the v2 fields (M-901..M-905).
 * The first four fields keep pcm_blk_t's types and order so the driver shape does not change. */
typedef struct {
    const int16_t *pcm;          /* interleaved L,R when ch == 2; one value per pair when ch == 1 (the consumer duplicates, as aout_put(.., stereo = 0) does) */
    uint32_t pairs;              /* after trim, skip_before and end_at */
    uint32_t ch;
    uint32_t src_pos;            /* source pair index of pcm[0] in the track's own coordinates (after the gapless trim): THE position rule (M-901) */
    uint32_t rate_hz;
    uint16_t spf;
    uint16_t flags;              /* MP3V2_F_* of the frame these pairs came from */
    uint16_t pregain_q15;
    uint8_t  fmt;                /* MP3V2_FMT_PCM16; PCM24 is reserved and never produced in release 1 */
    uint8_t  reserved;
} mp3v2_blk_t;

/* ---------------------------------------------------------------- static checks (C11; host and rv32) */
_Static_assert((-1 >> 1) == -1, "the decoder relies on arithmetic right shift of negative values (M-1003)");
_Static_assert(sizeof(int) == 4 && sizeof(int32_t) == 4, "32-bit int assumed by the fixed-point code (M-1003)");
_Static_assert(MP3V2_PCM_SAMPLES_MAX == MP3V2_SPF_MPEG1 * MP3V2_MAX_CH, "PCM bound");
_Static_assert(MP3V2_SPF_MPEG1 == 2u * MP3V2_GRANULE_SAMPLES && MP3V2_SPF_LSF == MP3V2_GRANULE_SAMPLES, "granules per frame");
_Static_assert(MP3V2_GRANULE_SAMPLES == MP3V2_SUBBANDS * MP3V2_SLOTS_PER_GRANULE, "18 slots of 32");
_Static_assert(MP3V2_MAX_PAYLOAD_BYTES == MP3V2_MAX_FRAME_BYTES - MP3V2_HDR_BYTES - MP3V2_SIDE_LSF_MONO, "largest payload");
_Static_assert(MP3V2_MAIN_DATA_BYTES >= MP3V2_RESERVOIR_MPEG1 + (MP3V2_MAX_FRAME_BYTES - MP3V2_HDR_BYTES - MP3V2_SIDE_MPEG1_MONO), "main data: MPEG-1 reservoir + largest MPEG-1 payload");
_Static_assert(MP3V2_MAIN_DATA_BYTES >= MP3V2_RESERVOIR_LSF + MP3V2_MAX_PAYLOAD_BYTES, "main data: LSF reservoir + largest LSF payload");
_Static_assert(MP3V2_MAIN_DATA_BYTES % 4u == 0u, "word-aligned regions");
_Static_assert(MP3V2_GRANULE_WORDS * 4u == 2u * MP3V2_GRANULE_SAMPLES * 4u + 2u * 8u + 4u, "granule region = spectrum.h mp3v2_granule_t");
_Static_assert(MP3V2_IMDCT_STATE_WORDS == MP3V2_SUBBANDS * MP3V2_SLOTS_PER_GRANULE + 2u, "overlap region = imdct.h mp3v2_imdct_state_t (full storage)");
_Static_assert(MP3V2_SUB_WORDS == MP3V2_GRANULE_SAMPLES, "one channel of subband samples");
_Static_assert(MP3V2_WORK_WORDS == MP3V2_SUBBANDS * MP3V2_MAX_CH, "one slot of words per channel");
_Static_assert(MP3V2_STATE_BYTES_BUDGET <= MP3V2_STATE_BYTES_CAP, "budget within the cap");
_Static_assert(sizeof(mp3v2_state_t) <= MP3V2_STATE_BYTES_CAP, "decoder state over its cap (M-101); the budget is measured and reported by the tests (WP-18: missed, owner item)");
_Static_assert(sizeof(mp3v2_state_t) % 4u == 0u, "state is word-sized");
_Static_assert(sizeof(mp3v2_hdr_t) == 20u, "header layout");
_Static_assert(sizeof(mp3v2_frame_info_t) == 24u, "frame info layout");
_Static_assert(sizeof(mp3v2_stats_t) == 68u, "stats layout");
_Static_assert(offsetof(mp3v2_blk_t, pairs) == sizeof(const int16_t *), "pcm_blk_t prefix: pairs follows pcm");
_Static_assert(offsetof(mp3v2_blk_t, ch) == offsetof(mp3v2_blk_t, pairs) + 4u && offsetof(mp3v2_blk_t, src_pos) == offsetof(mp3v2_blk_t, pairs) + 8u, "pcm_blk_t prefix");
_Static_assert(MP3V2_PREGAIN_UNITY == 32768u, "Q15 unity");
_Static_assert(MP3V2_MPEG25 == 0 || MP3V2_LSF, "MPEG-2.5 needs LSF");

/* ---------------------------------------------------------------- functions (contract section 3: the call sequence) */

/* Zero the whole state, pre-gain unity, clear the window unit (tau_poly_hw_clear) and run its self-test (WP-17). Returns OK, or BAD_ARG. A missing or failed unit is NOT
 * an error here: frames then decode with counted silence (D-C02 D3, M-208). Call once per track (M-203). */
mp3v2_status_t mp3v2_init(mp3v2_state_t *st);

/* A restart point (a seek, or the driver's decision): zero overlap, reservoir and since_restart, clear the window unit; keep the stats and the pre-gain; the next frame
 * carries DISCONT. (M-204) */
void mp3v2_reset(mp3v2_state_t *st);

/* Decode the ONE frame whose header is at in[0]. `avail` bytes are readable at `in`; only in[0 .. frame_bytes-1] are read (M-1002). `pcm` has room for
 * MP3V2_PCM_SAMPLES_MAX values and receives spf x ch values for status OK, WARMUP and CONCEALED, nothing otherwise. `fi` is always filled. (M-301..M-312) */
mp3v2_status_t mp3v2_decode_frame(mp3v2_state_t *st, const uint8_t *in, uint32_t avail, uint32_t in_flags, int16_t *pcm, mp3v2_frame_info_t *fi);

/* The pre-gain for the following frames, Q15, clamped to [0, 32768]; values above unity are not accepted (a boost stays in the gain stage). (M-501..M-507) */
void mp3v2_set_pregain(mp3v2_state_t *st, uint32_t q15);

/* Header helpers (pure; M-701..M-704). mp3v2_hdr_parse: OK, SYNC_BAD or UNSUPPORTED; reads p[0..3]. mp3v2_hdr_same_stream: 1 when two headers may belong to one stream
 * (same version, layer and sample rate; bitrate, padding, mode and CRC may differ: the driver's confirmation rule today). */
mp3v2_status_t mp3v2_hdr_parse(const uint8_t *p, mp3v2_hdr_t *h);
int mp3v2_hdr_same_stream(const uint8_t *a, const uint8_t *b);

/* Frames to decode and discard before the target frame after a seek so that the target frame decodes bit-exactly (M-601..M-604): ceil(R / payload) + 1, capped at
 * MP3V2_PREROLL_MAX_FRAMES, with R = 511 (MPEG-1) or 255 (LSF) and payload = the unpadded frame of h's bitrate minus header and side information, or of the version's
 * lowest bitrate when `vbr` is nonzero (the frames before the target can be any size). */
uint32_t mp3v2_preroll_frames(const mp3v2_hdr_t *h, int vbr);

/* RESERVED for the ring-direct sink (plan WP-23): not declared as a function in release 1. Shape: void sink(void *ctx, const int16_t *pcm, uint32_t pairs, uint32_t ch,
 * uint32_t src_pos, uint16_t flags). (M-905) */
typedef void (*mp3v2_sink_fn)(void *ctx, const int16_t *pcm, uint32_t pairs, uint32_t ch, uint32_t src_pos, uint16_t flags);

#endif /* FW2_DECODE_MP3V2_MP3V2_API_H */
