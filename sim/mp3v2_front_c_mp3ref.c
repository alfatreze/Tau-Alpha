// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Differential reference for front end C (WP-15): runs the PRISTINE lieff/minimp3 stereo and reorder functions (third_party/minimp3/minimp3.h, CC0 1.0, unchanged, called through
 * the include) on the same hand-built granule records as `mp3v2_front_c_harness gr` (record layout: see that file and the test), with the spectrum held in float. The test feeds
 * integers below 2^22 so every float is exact and the float products are within a rounding of the fixed-point ones.
 *   mp3ref <in.bin> <out.bin>     out record: [0] 0 [1..] unused, [16 ..] float spectrum [2][576] as float bits (after stereo and, unless stereo_only, after reorder)
 * Own code (Tau Alpha, MIT); minimp3 is the oracle's code under test conditions only, never part of the decoder. */
#define MINIMP3_IMPLEMENTATION
#define MINIMP3_NO_SIMD
#define MINIMP3_ONLY_MP3
#include "minimp3.h"
#include <stdio.h>
#include <stdlib.h>
#include <string.h>

#define GIN_WORDS 1296
#define GOUT_WORDS (16 + 1152)

int main(int argc, char **argv)
{
    FILE *f, *out; long sz; uint8_t *raw; size_t nrec, r;
    if (argc < 3) return 2;
    f = fopen(argv[1], "rb"); out = fopen(argv[2], "wb");
    if (!f || !out) return 2;
    fseek(f, 0, SEEK_END); sz = ftell(f); fseek(f, 0, SEEK_SET);
    raw = malloc((size_t)sz + 1);
    if (fread(raw, 1, (size_t)sz, f) != (size_t)sz) return 2;
    fclose(f);
    nrec = (size_t)sz / (4 * GIN_WORDS);
    for (r = 0; r < nrec; r++) {
        int32_t in32[GIN_WORDS], o[GOUT_WORDS]; static float grbuf[2 * 576 + 256], scratch[2048]; uint8_t hdr[4], ist[2][39 + 1], sfb[2][41]; L3_gr_info_t gi[2]; uint32_t c, k;
        int ver, mode, ext, nch, ri, stereo_only, ch;
        memcpy(in32, raw + 4 * GIN_WORDS * r, 4 * GIN_WORDS);
        ver = in32[0]; mode = in32[1]; ext = in32[2]; nch = in32[3]; ri = in32[5]; stereo_only = in32[6];
        memset(grbuf, 0, sizeof grbuf); memset(scratch, 0, sizeof scratch); memset(ist, 0, sizeof ist); memset(sfb, 0, sizeof sfb); memset(gi, 0, sizeof gi);
        /* header bytes as minimp3 reads them: [1] bit 3 = MPEG-1, bit 4 = not MPEG-2.5; [2] bits 3:2 = rate index within the version; [3] mode (7:6) and extension (5:4) */
        hdr[0] = 0xFF; hdr[1] = (uint8_t)(ver == 0 ? 0x18 : (ver == 1 ? 0x10 : 0x00)); hdr[2] = (uint8_t)((ri % 3) << 2); hdr[3] = (uint8_t)((mode << 6) | (mode == 1 ? ext << 4 : 0));
        for (c = 0; c < 2; c++) {
            const int32_t *w = in32 + 8 + 48 * c;
            gi[c].n_long_sfb = (uint8_t)w[2]; gi[c].n_short_sfb = (uint8_t)w[3];
            for (k = 0; k < (uint32_t)w[4]; k++) sfb[c][k] = (uint8_t)w[8 + k];
            gi[c].sfbtab = sfb[c];
            gi[c].mixed_block_flag = (uint8_t)w[1];
            gi[c].block_type = (uint8_t)w[0];
            if (c == 1) gi[c].scalefac_compress = (uint16_t)in32[4];
            for (k = 0; k < 576; k++) grbuf[576 * c + k] = (float)in32[104 + 576 * c + k];
        }
        for (k = 0; k < 39; k++) ist[1][k] = (uint8_t)in32[1256 + k];
        if (nch == 2 && HDR_TEST_I_STEREO(hdr)) L3_intensity_stereo(grbuf, ist[1], gi, hdr);
        else if (nch == 2 && HDR_IS_MS_STEREO(hdr)) L3_midside_stereo(grbuf, 576);
        if (!stereo_only) for (ch = 0; ch < nch; ch++) {
            int n_long_bands = (gi[ch].mixed_block_flag ? 2 : 0) << (int)(HDR_GET_MY_SAMPLE_RATE(hdr) == 2);
            if (gi[ch].n_short_sfb && gi[ch].block_type == 2) L3_reorder(grbuf + 576 * ch + n_long_bands * 18, scratch, gi[ch].sfbtab + gi[ch].n_long_sfb);
        }
        memset(o, 0, sizeof o);
        for (k = 0; k < 1152; k++) memcpy(&o[16 + k], &grbuf[k], 4);
        fwrite(o, 4, GOUT_WORDS, out);
    }
    fclose(out);
    return 0;
}
