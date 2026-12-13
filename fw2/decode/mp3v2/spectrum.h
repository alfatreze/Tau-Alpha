// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* MP3 decoder v2: the spectrum interface between the front end (WP-13..WP-15: side info, scale factors, Huffman, requantisation, stereo, reorder) and the back
 * end (WP-16..WP-18: alias reduction, IMDCT, overlap, frequency inversion, DCT32, window-unit push). Fixed by WP-12; the formats and the evidence are in
 * docs/specs/features/mera/MP3_V2_FIXED_POINT_FORMATS.md and the executable model is tools/mp3v2/fixed_model.c (it includes this header). Own code (Tau Alpha).
 * Header only: nothing in the firmware build includes it yet (P4 links it). A change to anything here is an interface change: both packages and the model move. */
#ifndef FW2_DECODE_MP3V2_SPECTRUM_H
#define FW2_DECODE_MP3V2_SPECTRUM_H
#include <stdint.h>

/* ---- number formats (all int32, two's complement, the STANDARD's scale: 1.0 = 16-bit full scale; minimp3's float spectrum is HALF of this) */
#define MP3V2_SPEC_FRAC        28          /* xr[]: Q4.28, range +-8 full scale */
#define MP3V2_SUB_FRAC         27          /* subband samples (back end: IMDCT/overlap output, DCT32 input): Q5.27, range +-16 */
#define MP3V2_WORD_SHIFT       23          /* window-unit words: round(2^23 X[m]), pushed in the unit's P order (docs/specs/features/mera/MP3_WINDOW_UNIT_ABI_2026-11-25.md) */
#define MP3V2_QMAX             0x7FFFFFFF  /* every int32 stage saturates SYMMETRICALLY at +-MP3V2_QMAX (never -2^31) and counts the event */

/* ---- block types (side info) */
enum { MP3V2_BT_NORMAL = 0, MP3V2_BT_START = 1, MP3V2_BT_SHORT = 2, MP3V2_BT_STOP = 3 };

/* ---- per granule and channel flags */
#define MP3V2_GRF_MIXED   0x01u  /* block_type 2 with mixed_block_flag: subbands below n_long_sb are long subbands with the normal window */
#define MP3V2_GRF_RESET   0x02u  /* the back end zeroes this channel's overlap state BEFORE this granule (stream start, seek, discontinuity, concealment start) */
#define MP3V2_GRF_ZERO    0x04u  /* the spectrum is all zero (concealment or digital silence): the back end must not read xr[]; nz_lines is 0 */

/* ---- metadata of one granule and channel (8 bytes) */
typedef struct {
    uint8_t  block_type;   /* MP3V2_BT_*; MP3V2_BT_NORMAL when window_switching_flag is 0 */
    uint8_t  flags;        /* MP3V2_GRF_* */
    uint8_t  n_long_sb;    /* subbands 0..n_long_sb-1 are long: 32 when block_type != 2; 0 for pure short blocks; mixed: 2, or 4 at MPEG-2.5 8 kHz */
    uint8_t  reserved;     /* 0 */
    uint16_t nz_lines;     /* upper bound, in INTERFACE order: xr[i] == 0 for every i >= nz_lines (0..576); after stereo processing, per channel */
    uint16_t sat;          /* front-end saturation events in this granule-channel (requantisation, stereo); summed into the decoder's debug counter */
} mp3v2_gr_meta_t;

/* ---- one granule, both channels (the 4,608-byte spectrum region of the arena, plan 2.3, plus 20 bytes)
 * xr[ch][i], INTERFACE ORDER:
 *   long subband sb (sb < n_long_sb):   xr[18 sb + k],     k = 0..17, the coded order (the standard's frequency order)
 *   short subband sb (sb >= n_long_sb): xr[18 sb + 3 k + w] = line k (0..5) of window w (0..2), i.e. index 3 f + w with the short line f = 6 sb + k
 *                                       (the front end reorders from the coded band/window order; the back end never sees scale-factor bands)
 * Content: requantised (pre-gain folded in), stereo processed (MS: L = M + S, R = M - S with 1/sqrt 2 folded into the requantiser exponent; intensity done),
 * reordered; NOT alias-reduced (alias reduction is the back end's first stage). Lifetime: the front end fills one granule; the back end consumes it IN PLACE
 * (it may overwrite xr[]); the front end writes the next granule only after the back end returned. Mono: nch = 1, only xr[0] / meta[0] are valid. */
typedef struct {
    int32_t         xr[2][576];
    mp3v2_gr_meta_t meta[2];
    uint8_t         nch;       /* 1 or 2 */
    uint8_t         pad[3];
} mp3v2_granule_t;

_Static_assert(sizeof(mp3v2_gr_meta_t) == 8, "mp3v2_gr_meta_t is 8 bytes");
_Static_assert(sizeof(mp3v2_granule_t) == 2 * 576 * 4 + 2 * 8 + 4, "mp3v2_granule_t layout");

/* Index of short line k of window w in subband sb (interface order) */
#define MP3V2_SHORT_INDEX(sb, k, w)  (18 * (sb) + 3 * (k) + (w))

/* Size-optimised code (WP-20 step 2, docs/specs/features/mera/MP3_V2_WP20_NOTES.md): functions marked MP3V2_SMALL are compiled -Os in every rv32 build (the firmware's and the
 * counting harnesses', so the instruction counts are the shipped code's), -O2 elsewhere. Chosen by measurement: rare paths and per-granule bookkeeping where -Os costs
 * (almost) no instructions per frame. Integer code only, so the results are bit-identical (the golden hashes do not move). no-tree-loop-distribute-patterns keeps -Os
 * from turning a clearing loop into a memset call (the decoder calls no libc, M-101). Not a placement: the code stays in hot RAM. */
#if defined(__riscv)
#define MP3V2_SMALL __attribute__((optimize("Os", "no-tree-loop-distribute-patterns")))
#else
#define MP3V2_SMALL
#endif

/* I$ layout of the hot loops (WP-20 step 3; plan 3.3 rules 1 and 4): the functions called from one hot loop get a section .text.mp3v2_hot.<key>; the links
 * (fw2/platform/link.ld, tools/mp3v2/model_link.ld) place those sections first, sorted by key, so each loop's code is ONE contiguous run under 4 KiB and no two of
 * its functions share an I$ index (sim/test_p2_mp3v2_build.py checks it on the firmware ELF). Keys: d* the DCT32/unit slot loop (unit_glue.c, dct32.c, poly_hw.c),
 * i* the IMDCT subband loop (imdct.c). rv32 builds only (a host object format may not take the name). */
#if defined(__riscv)
#define MP3V2_HOT(key) __attribute__((section(".text.mp3v2_hot." key)))
#else
#define MP3V2_HOT(key)
#endif

#endif /* FW2_DECODE_MP3V2_SPECTRUM_H */
