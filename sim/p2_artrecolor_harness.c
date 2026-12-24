// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* For each built-in theme and mode: "name mode on flat n" then the recoloured greys 0..31 (5-bit steps) with their brightness. */
#include <stdio.h>
#include "../fw2/cores/theme_seeds.h"
#include "../fw2/cores/artrecolor_core.h"

int main(void)
{
    for (uint32_t i = 0; i < TH_BUILTIN_N; i++)
        for (uint32_t mode = 0; mode < 2u; mode++) {
            ar_t a = { { 0 }, 0, 0, 0, 0 };
            tg_theme_t t = th_builtin[i];
            const int on = ar_ramp(&a, &t, mode, t.m[mode].acc[0]);
            if (!on) { t.flags |= TG_ART; (void)ar_ramp(&a, &t, mode, t.m[mode].acc[0]); }      /* the switch a user theme has */
            ar_begin(&a);
            for (uint32_t g = 0; g < 32u; g++) ar_see(&a, (uint16_t)(g << 11 | (g << 1 | g >> 4) << 5 | g));
            printf("%s|%u %d %u %u\n", t.name, mode, on, a.flat, a.n);
            for (uint32_t g = 0; g < 32u; g++) printf("%04X ", ar_map(&a, (uint16_t)(g << 11 | (g << 1 | g >> 4) << 5 | g)));
            printf("\n");
        }
    ar_t a = { { 0x0000, 0xFFFF }, 2, 0, 0, 0 };          /* a cover of one colour must not divide by zero */
    ar_begin(&a); ar_see(&a, 0x7BEF); printf("%04X\n", ar_map(&a, 0x7BEF));
    ar_begin(&a); ar_see(&a, 0x0000); printf("%04X\n", ar_map(&a, 0x0000));
    return 0;
}
