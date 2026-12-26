// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host face of fw2/cores/theme_gen_core.h: reads theme records (90 bytes each, as stored) on stdin, prints every derived colour of every mode and accent. Used by tools/theme_set.py. */
#include <stdio.h>
#include "theme_gen_core.h"
int main(void)
{
    tg_theme_t t; uint32_t k = 0;
    while (fread(&t, sizeof t, 1, stdin) == 1) {
        for (uint32_t m = 0; m < 2u; m++)
            for (uint32_t a = 0; a < t.n_acc && a < TG_ACC_MAX; a++) {
                tg_out_t o; tg_derive(&t, m, a, &o);
                const uint16_t *p = &o.bg;
                printf("%u %u %u", k, m, a);
                for (uint32_t i = 0; i < sizeof o / 2u; i++) printf(" %u", p[i]);
                printf("\n");
            }
        k++;
    }
    return 0;
}
