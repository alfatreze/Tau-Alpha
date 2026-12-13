// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Vector generator for the hardware MP3 window unit's RTL testbench (B-292; Helix-free since B-1265).
 *
 * The model (sim/mp3_poly_model_core.h) is the algorithm the RTL implements, written the way the RTL sequences it: a per-channel ring of 16 slots x 32 words (the words
 * of the DCT32's final stage, in push order), the ROM tap map (age, P) and the 264 window coefficients, the same 64-bit multiply-accumulate, the same rounding
 * constant, arithmetic shift and clip. Its correctness against the MPEG-1 synthesis is proven end to end by the Mera tests (sim/test_mp3v2_backend_unit.py and
 * sim/test_mp3v2_decode.py: Mera's back end through this model against the CC0 minimp3 float oracle). This program only turns it into stimulus: per slot 64 input
 * words (L then R, push order) and 32 expected words (L | R << 16), replayed by sim/tb_tau_mp3_poly.v, which proves the RTL equals the model.
 * Usage: model <vectors.txt>   (compiled with -DTABLES_H="tables.h" from tools/gen_mp3_poly_rom.py --h). Prints the slot and clip counts. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include TABLES_H

#include "mp3_poly_model_core.h"

static uint32_t rng = 99u;
static uint32_t rnd32(void) { rng = rng * 1664525u + 1013904223u; return rng >> 8; }

int main(int argc, char **argv)
{
    if (argc < 2) return 2;
    FILE *vf = fopen(argv[1], "w");
    if (!vf) return 2;
    int slots = 0, clipped = 0;
    /* amplitude classes: {amplitude of a word, mode, slots}: quiet, normal, loud, full scale, impulse, silence, alternating extremes (the DCT32 words reach about 2^25) */
    static const struct { int amp, mode; int n; } cls[] = {
        { 1 << 10, 0, 20 }, { 1 << 18, 0, 30 }, { 1 << 22, 0, 30 }, { 1 << 25, 0, 30 }, { 1 << 25, 1, 20 }, { 0, 2, 20 }, { 1 << 25, 3, 20 } };
    for (unsigned c = 0; c < sizeof cls / sizeof cls[0]; c++)
        for (int n = 0; n < cls[c].n; n++) {
            int words[2][32];
            for (int ch = 0; ch < 2; ch++) {
                for (int i = 0; i < 32; i++) {
                    int v = 0;
                    if (cls[c].mode == 0) v = (int)(rnd32() % (2u * cls[c].amp)) - cls[c].amp;
                    else if (cls[c].mode == 1) v = (i == (n % 32)) ? cls[c].amp - 1 : 0;                 /* a moving impulse */
                    else if (cls[c].mode == 3) v = ((i + n) & 1) ? cls[c].amp - 1 : -cls[c].amp;        /* alternating extremes */
                    words[ch][i] = v;
                }
                push(ch, words[ch]);
            }
            short mine[2][32];
            for (int ch = 0; ch < 2; ch++) window(ch, mine[ch]);
            for (int k = 0; k < 32; k++) for (int ch = 0; ch < 2; ch++)
                if (mine[ch][k] == 32767 || mine[ch][k] == -32768) clipped++;
            for (int ch = 0; ch < 2; ch++) for (int k = 0; k < 32; k++) fprintf(vf, "%08x\n", (unsigned)words[ch][k]);
            for (int k = 0; k < 32; k++) fprintf(vf, "%08x\n", ((unsigned)(unsigned short)mine[0][k]) | ((unsigned)(unsigned short)mine[1][k] << 16));
            slots++;
        }
    fclose(vf);
    printf("slots %d, samples clipped %d\n", slots, clipped);
    return 0;
}
