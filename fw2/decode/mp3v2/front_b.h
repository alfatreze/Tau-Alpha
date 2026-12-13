// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/decode/mp3v2/front_b.h -- MP3 decoder v2 ("Mera"), front end B (work package WP-14): Huffman decoding of one granule-channel FUSED with the requantisation to the
 * spectrum format (int32 Q4.28 in the standard's scale, docs/specs/features/mera/MP3_V2_FIXED_POINT_FORMATS.md section 3.2). Integer C for rv32im: no float, no libm, no division, 32x32->64
 * products (mul + mulhu), every stream load is a single byte. Not included by any firmware build yet.
 *
 * Provenance: the Huffman walk (first-level lookup with a pointer second level, count1 quadruples, linbits escapes, regions, rzero) follows the structure of lieff/minimp3's
 * L3_huffman (CC0 1.0, third_party/minimp3/); the requantiser is our own (WP-12's method, tools/mp3v2/fixed_model.c). The adapted functions and what changed are listed in
 * docs/specs/features/mera/MP3_V2_FRONT_B_NOTES.md (for the WP-24 provenance close-out). Helix (RPSL) and GPL code were not read.
 *
 * ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
 * WHAT mp3v2_fb_decode DOES (one granule-channel, called after front end A's mp3v2_fa_plan_granule / _read_scalefactors / _bands):
 *   1. per band entry i of `bands`:  E4 = e4[i] - 2 * ms;  (e, m) = the band scale from E4 and the pre-gain (one multiply per band, none per value; unity takes a multiply-free path
 *      that is bit-identical, tested exhaustively);
 *   2. decodes lines [0, big_end) in pairs with table_select[0..2] for [0, region1), [region1, region2), [region2, big_end), then count1 quadruples (table A/B) from big_end,
 *      stopping when the bits of the granule-channel (end_bit) or line 576 are reached, and zero-fills the rest;
 *   3. every nonzero line is requantised on the spot: xr = sign * |q|^(4/3) * 2^(E4/4) * pregain in Q4.28 (|q| <= 128 from the 129-entry Q22 table of WP-09; larger |q| by cubic
 *      interpolation on the same table; exhaustive error 2^-22.39 of full scale), saturated symmetrically at +-MP3V2_QMAX and counted (never wrapped).
 *
 * THE HANDOFF TO WP-15 (stereo, reorder). xr[] comes back in CODED ORDER (the order of the Huffman data), NOT reordered and NOT stereo-processed:
 *   long block          xr[i], i = 0..575: the standard's frequency order (== interface order);
 *   short block         band b, then window 0's width[3b] lines, window 1's, window 2's (coded order, see front_a.h); WP-15 reorders to the interface order
 *                       index 18 sb + 3 k + w = 3 f + w (f = the short line number of window w);
 *   mixed block         the first n_long band entries' lines are long (coded == interface), then short bands 3.. as above (f counts from the absolute short line, f >= 12).
 *   mid/side            when `ms` was nonzero the factor 1/sqrt 2 of the butterfly is already folded into every line of THIS channel (E4 - 2); WP-15 only computes L = M + S,
 *                       R = M - S (saturating, counted) on the two channels' lines. No multiply there. The fold is for the whole channel: in an MS + intensity frame the left
 *                       channel's intensity bands carry it too (formats doc 3.4: WP-15 multiplies the pan factors by sqrt 2 there). The right channel's lines above the intensity
 *                       bound are zero.
 *   pre-gain            already applied (D-C04) on both channels; intensity bands inherit it from the left channel (do not apply it again).
 *   result->nz_coded    exact: 1 + the coded index of the last nonzero line (0 = all zero);
 *   result->nz_lines    an upper bound in INTERFACE order (xr_interface[i] == 0 for i >= nz_lines), what spectrum.h's meta wants; equals nz_coded for long blocks and for the long
 *                       part of a mixed block; for short blocks 3 * (end of the last band that holds a nonzero line); 576 for a mixed block at 8 kHz with a nonzero line beyond the
 *                       first 48 (the mixed row of that rate is the one irregular row, front_a notes finding 5).
 *   result->sat         saturation events (summed by the caller into mp3v2_gr_meta_t.sat); a granule-channel with an all-zero result (nz_coded == 0) may be flagged
 *                       MP3V2_GRF_ZERO by the caller.
 * ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
 * BIT-BUDGET RULES (contract M-306, M-312): the decoder never interprets a bit at or past p->end_bit.
 *   - a big-values pair (code, linbits, signs) that would end past end_bit, or huff_bit > end_bit already: result flag MP3V2_FB_F_OVERRUN, return CONCEAL_HUFFMAN, xr[] all zero;
 *   - a count1 quadruple (code and sign bits) that would end past end_bit is dropped and decoding stops (minimp3's rule, which the oracle and the corpus follow): flag
 *     MP3V2_FB_F_COUNT1_TRUNC, NOT a concealment (the stream is merely padded or the encoder's last quadruple was cut); the lines from there on are zero;
 *   - bits left between the last decoded symbol and end_bit when decoding stopped because line 576 (or the end of the band table) was reached: flag MP3V2_FB_F_LEFTOVER
 *     (legal padding; informational) and result->bits_left;
 *   - every loop is bounded by 576 lines; table selectors 0..31 are all legal (0, 4 and 14 decode to zeros without reading a bit). The codebooks are complete (Kraft sum 1), so
 *     "code not in the table" cannot occur; the bytes past ceil(end_bit / 8) are never read (they behave as zeros).
 * ------------------------------------------------------------------------------------------------------------------------------------------------------------------- */
#ifndef FW2_DECODE_MP3V2_FRONT_B_H
#define FW2_DECODE_MP3V2_FRONT_B_H
#include "front_a.h"
#include "spectrum.h"

#define MP3V2_FB_F_OVERRUN       0x01u  /* a big-values pair ran past end_bit (or the scale factors already did): CONCEAL_HUFFMAN, xr all zero */
#define MP3V2_FB_F_COUNT1_TRUNC  0x02u  /* the last count1 quadruple straddled end_bit and was dropped (informational) */
#define MP3V2_FB_F_LEFTOVER      0x04u  /* bits remain before end_bit after the last symbol (padding; informational) */
#define MP3V2_FB_F_BANDS_END     0x08u  /* the band table ended before the lines did (the 8 kHz mixed row only); the remaining lines are zero */
#define MP3V2_FB_F_SATURATED     0x10u  /* sat > 0 */

typedef struct {
    uint16_t nz_coded;    /* 1 + coded index of the last nonzero line (0..576) */
    uint16_t nz_lines;    /* upper bound in interface order (see above) */
    uint16_t sat;         /* saturation events of this granule-channel */
    uint16_t flags;       /* MP3V2_FB_F_* */
    uint16_t lines_dec;   /* lines that were decoded from the stream (big_end, or the end of the count1 area), the rest is rzero */
    uint16_t bits_left;   /* end_bit - the final bit position (0 on OVERRUN) */
    uint32_t end_pos;     /* the final bit position (main_data bit offset) */
    int8_t   nz_ent[3];   /* pure short blocks (nz_ent_ok): per window w, the highest band entry (3 b + w) holding a nonzero q, -1 when none (WP-18 follow-up of the WP-15 notes,
                             finding 1: exact intensity bounds per window, from the decoded integers instead of the Q4.28 lines) */
    uint8_t  nz_ent_ok;   /* 1: nz_ent is set (a pure short block decoded by mp3v2_fb_decode); 0: not computed (other block types, hand-built results): front C scans */
} mp3v2_fb_result_t;

/* Band scale: value = |q|^(4/3) * m * 2^(e - 30) in units of the standard's scale (formats doc 3.2): m in [2^30, 2^31]. */
typedef struct { uint32_t m; int32_t e; } mp3v2_fb_bsc_t;

/* General form: the exponent E4 (quarter steps) and the pre-gain g15 (the contract's pregain_q15, 1..32768 = unity; 0 is read as 1, above 32768 as 32768: boosts are not applied
 * here, D-C04). */
void mp3v2_fb_band_scale(int32_t e4, uint32_t g15, mp3v2_fb_bsc_t *s);
/* The unity-gain form (no multiply): equals mp3v2_fb_band_scale(e4, 32768, s) bit for bit (exhaustive test). */
void mp3v2_fb_band_scale_unity(int32_t e4, mp3v2_fb_bsc_t *s);
/* One value: magnitude |x| in Q4.28 of |q| (0..8206) under scale s, saturated at MP3V2_QMAX; *sat is incremented on saturation. (Exposed for the exhaustive test; the decoder
 * inlines the same arithmetic.) */
uint32_t mp3v2_fb_requant(uint32_t q, const mp3v2_fb_bsc_t *s, uint32_t *sat);

/* Decode and requantise one granule-channel.
 *   main_data, main_bytes  the frame's main data (reservoir + payload, as assembled by front end A); only bytes below min(main_bytes, ceil(end_bit / 8)) are read, byte-wise
 *   p                      the geometry (mp3v2_fa_plan_granule + mp3v2_fa_read_scalefactors: huff_bit must be set)
 *   b                      the band layout and exponents (mp3v2_fa_bands) of this granule-channel
 *   ms                     nonzero: mid/side frame, fold the 1/sqrt 2 (E4 - 2) into every band of this channel
 *   pregain_q15            D-C04 pre-gain, 32768 = unity
 *   xr                     576 int32 out, coded order, always fully written
 *   r                      the result (never NULL)
 * Returns MP3V2_CONCEAL_NONE or MP3V2_CONCEAL_HUFFMAN (OVERRUN). */
mp3v2_conceal_t mp3v2_fb_decode(const uint8_t *main_data, uint32_t main_bytes, const mp3v2_fa_gr_t *p, const mp3v2_fa_bands_t *b, uint32_t ms, uint32_t pregain_q15,
                                int32_t *xr, mp3v2_fb_result_t *r);

#ifdef MP3V2_FB_TRACE
/* host tests only: the decoded integers q (signed, coded order, 576 entries) of the last mp3v2_fb_decode call */
extern int16_t mp3v2_fb_trace_q[576];
#endif

#endif /* FW2_DECODE_MP3V2_FRONT_B_H */
