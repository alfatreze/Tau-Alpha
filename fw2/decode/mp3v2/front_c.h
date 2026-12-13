// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/decode/mp3v2/front_c.h -- MP3 decoder v2 ("Mera"), front end C (work package WP-15): stereo processing (mid/side, intensity, MPEG-1 and LSF), the short-block reorder into
 * the interface order, and the metadata of the spectrum interface (spectrum.h). Integer C for rv32im: no float, no libm, no division, 32x32->64 products as mul + mulh only (no libgcc
 * call). Not included by any firmware build yet.
 *
 * Provenance: the stereo rules (the intensity bound per band and per window, the position of the last band, the sqrt 2 of an MS + intensity frame, the LSF position tables) and the
 * reorder follow the structure of lieff/minimp3's L3_midside_stereo, L3_stereo_top_band, L3_stereo_process, L3_intensity_stereo and L3_reorder (CC0 1.0, third_party/minimp3/); the
 * arithmetic (saturating butterfly, Q30 pan factors, one rounding) is WP-12's (tools/mp3v2/fixed_model.c). The adapted functions and what changed are listed in
 * docs/specs/features/mera/MP3_V2_FRONT_C_NOTES.md (for the WP-24 provenance close-out). Helix (RPSL) and GPL code were not read.
 *
 * ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
 * THE CALL (what the granule loop, WP-18, does per granule):
 *   for each channel c:  mp3v2_fa_plan_granule, mp3v2_fa_read_scalefactors, mp3v2_fa_bands, then
 *                        mp3v2_fb_decode(main, bytes, &gp[c], &bd[c], MP3V2_FA_MS(h), pregain, g->xr[c], &fr[c])     -- front end B writes straight into the granule's xr[c], coded order
 *   then once:           mp3v2_fc_finish(g, &in, scratch)
 * and g->xr[][] / g->meta[] / g->nch are in the spectrum.h interface, ready for the back end (alias reduction first). A concealed granule does not go through front end B: the loop
 * calls mp3v2_fc_mark_zero (xr[] is then not read by the back end). The loop ORs MP3V2_GRF_RESET into meta[c].flags itself (stream start, seek, discontinuity, concealment start):
 * front end C never sets it.
 *
 * WHAT mp3v2_fc_finish DOES, in place on g->xr (coded order in, interface order out):
 *   1. mid/side (frame flag MP3V2_FA_MS, two channels): L = M + S, R = M - S on the coded lines below max(nz_coded[0], nz_coded[1]), SATURATING at +-MP3V2_QMAX (never wraps, a result of
 *      -2^31 is clamped to -QMAX too), every clamp counted in the channel's `sat`. There is no multiply: front end B has folded 1/sqrt 2 into the requantiser exponent of both channels.
 *   2. intensity stereo (frame flag MP3V2_FA_IS, two channels; compile-time MP3V2_INTENSITY, else MP3V2_CONCEAL_TOOL_OFF and nothing is touched): the intensity bound is the band that holds
 *      the last nonzero line of the right channel (per window for pure short blocks; one bound for long and mixed blocks), every band above it with a legal position (MPEG-1 0..6,
 *      LSF 0..63, 255 = illegal) is  L = xl x kl, R = xl x kr  (Q30 factors, 64-bit product, ONE rounding, symmetric saturation counted), the bands at or below the bound (and the
 *      bands above it with an illegal position) get the MS butterfly when the frame is also MS (the left channel's intensity bands carry the fold, so the factors include sqrt 2: sqrt 2 is
 *      folded into the pan table, no extra multiply). The last band (22nd long band, 13th short band of a window) has no scale factor: it takes the position of the band
 *      below it, or the default (3 for MPEG-1, 0 for LSF) when that band carries right-channel data. The pre-gain is NOT applied again (the right channel derives from the left
 *      channel's already scaled lines). The band layout used is the LEFT channel's (as minimp3 does, one `sfbtab` for both).
 *   3. reorder of each short channel (block_type 2, pure or mixed) from the coded band/window order to the interface order xr[18 sb + 3 k + w] (index 3 f + w, f the short line), in place, band
 *      by band through `scratch` (MP3V2_FC_SCRATCH_WORDS words: the widest short band is 66 lines x 3 windows); only the bands up to the last nonzero line are moved (the rest is zero).
 *      Long channels and the long part of a mixed block are already in interface order.
 *   4. metadata per channel: block_type, flags MIXED / ZERO, n_long_sb (32 long, 0 pure short, 2 mixed, 4 mixed at 8 kHz), nz_lines (an upper bound in INTERFACE order, 0..576; ZERO is
 *      set exactly when it is 0), sat = the saturations of front end B plus those of this stage.
 *   Mono (one channel) and dual/plain stereo frames: no stereo processing, steps 3 and 4 only.
 *
 * KNOWN LIMITS (docs/specs/features/mera/MP3_V2_FRONT_C_NOTES.md): (a) RESOLVED in WP-18: the per-window intensity bound of a pure short block comes from front end B's exact nz_ent[] (the
 * decoded integers) whenever front end B computed it (nz_ent_ok) and both channels share the band layout; otherwise (hand-built results, different block types) the right channel's
 * Q4.28 lines are scanned as before (a line that is nonzero in the stream but rounds to 0 does not count); the bound of long and mixed blocks uses front end B's exact nz_coded. (b) MPEG-2.5 8 kHz mixed blocks: the band row of WP-09 does not
 * match n_long_sb 4 (front A notes, finding 5); the reorder starts at line 72 like minimp3's, stops at the first band that would not fit below line 576 (the rest stays as coded) and
 * reports nz_lines 576 there; nothing in the corpus has such a block. (c) channels with different block types in an intensity frame use the left channel's band layout for both.
 * ------------------------------------------------------------------------------------------------------------------------------------------------------------------- */
#ifndef FW2_DECODE_MP3V2_FRONT_C_H
#define FW2_DECODE_MP3V2_FRONT_C_H
#include "front_b.h"

/* Placement of the rare path (intensity stereo): the firmware build defines MP3V2_COLD_SECTION to put it in the cold (PSRAM) image next to the other P2_COLD_TEXT code
 * (fw2/platform/mmio.h: section ".cold_text", noinline). Host and default builds: no attribute. */
#ifdef MP3V2_COLD_SECTION
#define MP3V2_FC_COLD __attribute__((section(".cold_text"), noinline))
#else
#define MP3V2_FC_COLD
#endif

#define MP3V2_FC_SCRATCH_WORDS 198u   /* 3 windows x the widest short band (66 lines, MPEG-1 48 kHz; 56 at 44.1 kHz) */

typedef struct {
    const mp3v2_hdr_t          *hdr;       /* the frame header: ch, mode, mode_ext (MS / intensity flags), version (LSF: != MP3V2_VER_MPEG1) */
    const mp3v2_fa_gr_t        *gp[2];     /* geometry of each channel (block_type, mixed, n_long, n_short, rate_idx) */
    const mp3v2_fa_bands_t     *bd[2];     /* band layout of each channel (only .n and .width[] are read) */
    const mp3v2_fb_result_t    *fr[2];     /* front end B's result of each channel (nz_coded, sat) */
    const uint8_t              *ist;       /* intensity positions of the RIGHT channel (the `ist` output of mp3v2_fa_read_scalefactors for channel 1, 40 bytes); may be NULL in a frame without intensity */
    uint32_t                    is_scale;  /* LSF intensity_scale: side.gr[0][1].scalefac_compress & 1 (unused for MPEG-1) */
} mp3v2_fc_in_t;

/* Stereo processing, reorder and metadata of one granule (see above). g->xr[c] holds front end B's coded-order spectrum on entry and the interface-order spectrum on return;
 * g->meta[] and g->nch are written (meta[1] is cleared for mono). scratch: MP3V2_FC_SCRATCH_WORDS words, only used when a channel is a short block.
 * Returns MP3V2_CONCEAL_NONE, or MP3V2_CONCEAL_TOOL_OFF (intensity frame in a build with MP3V2_INTENSITY 0: g is not modified). */
mp3v2_conceal_t mp3v2_fc_finish(mp3v2_granule_t *g, const mp3v2_fc_in_t *in, int32_t *scratch);

/* A concealed granule (or digital silence decided by the caller): meta of `nch` channels = {BT_NORMAL, flags ZERO | extra_flags, n_long_sb 32, nz_lines 0, sat 0}, nch set; xr[] is NOT written
 * (the back end must not read it when ZERO is set). */
void mp3v2_fc_mark_zero(mp3v2_granule_t *g, uint32_t nch, uint32_t extra_flags);

/* Exposed for the host test (exhaustive / differential): the saturating butterfly of n lines, and one Q30 product with ONE rounding: round(x q / 2^sh), sh = 30..46, saturated at +-QMAX
 * (`*sat` incremented). */
void     mp3v2_fc_butterfly(int32_t *l, int32_t *r, uint32_t n, uint32_t *sat_l, uint32_t *sat_r);
int32_t  mp3v2_fc_mulq(int32_t x, uint32_t q, uint32_t sh, uint32_t *sat);

#endif /* FW2_DECODE_MP3V2_FRONT_C_H */
