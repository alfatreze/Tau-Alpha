// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera (MP3 decoder v2), WP-16: the back end's first stage: alias reduction, IMDCT (long 36-point, short 3 x 12-point, mixed), windowing, overlap-add and
 * frequency inversion, in fixed point for rv32im. Own code (Tau Alpha), derived from the formulas of ISO/IEC 11172-3 and the float64 model
 * tools/mp3v2/ref_backend.py; the derivation, the number format of every intermediate and the error bound are in docs/specs/features/mera/MP3_V2_IMDCT_DERIVATION.md.
 * Linked by fw2/build.sh (WP-19). */
#ifndef FW2_DECODE_MP3V2_IMDCT_H
#define FW2_DECODE_MP3V2_IMDCT_H
#include <stdint.h>
#include "spectrum.h"

/* Overlap state of one channel (2,312 bytes). prev[sb][i] is the second half of the last granule's windowed IMDCT output, Q5.27. */
typedef struct {
    int32_t  prev[32][18];
    uint32_t wide;     /* bit sb set: prev[sb] was written by the scaled path (s > 0) and may exceed 2^30 in magnitude (derivation 5.3) */
    uint32_t sat;      /* saturation events (alias output, IMDCT output, overlap-add); summed into the decoder's debug counter */
} mp3v2_imdct_state_t;

/* Zero the overlap state (stream start, seek, track change; also done by MP3V2_GRF_RESET). */
void mp3v2_imdct_reset(mp3v2_imdct_state_t *st);

/* One granule of one channel. xr: 576 values, Q4.28, interface order (spectrum.h), NOT alias-reduced; consumed in place (overwritten) and not read at all
 * when meta->flags has MP3V2_GRF_ZERO. sub: the 18 x 32 subband samples, Q5.27, in [slot][subband] layout (32 contiguous words per time slot, the
 * order the DCT32 reads; plan 3.2). Lines at or above meta->nz_lines must be zero (the interface's promise); the subbands above them are skipped and
 * only emit their overlap tails, bit-identically to the full computation (tested). */
void mp3v2_imdct_channel(mp3v2_imdct_state_t *st, int32_t xr[576], const mp3v2_gr_meta_t *meta, int32_t sub[18][32]);

#endif /* FW2_DECODE_MP3V2_IMDCT_H */
