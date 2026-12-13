// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera (MP3 decoder v2), WP-17: the 32-point DCT-II (matrixing) of one time slot, from subband samples to the hardware window unit's words. Own code (Tau Alpha,
 * Apache-2.0), derived from the transform's definition and the unit ABI (docs/specs/features/mera/MP3_WINDOW_UNIT_ABI_2026-11-25.md); derivation, formats, no-wrap proof and
 * measurements in docs/specs/features/mera/MP3_V2_DCT32_DERIVATION.md. Linked by fw2/build.sh (WP-19). */
#ifndef FW2_DECODE_MP3V2_DCT32_H
#define FW2_DECODE_MP3V2_DCT32_H
#include <stdint.h>

/* s: the 32 subband samples of one slot, Q5.27 (spectrum.h MP3V2_SUB_FRAC), subband order (one row of the IMDCT's [slot][subband] output).
 * w: the 32 words in the unit's push order P (P0 = X[0], P1..16 = X[16..31], P17..31 = X[15..1]), w = round(2^23 X), X[m] = sum_k s_k cos(m (2k+1) pi / 64).
 * Words beyond +-(2^31 - 1) (|X| >= 256 full scale, only for subband samples of 8 full scale and more) are saturated symmetrically, never wrapped.
 * Returns the number of saturated words (the caller adds it to stats.sat_word). */
uint32_t mp3v2_dct32(const int32_t s[32], int32_t w[32]);

#endif /* FW2_DECODE_MP3V2_DCT32_H */
