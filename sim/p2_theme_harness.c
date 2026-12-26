// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include <stdio.h>
#include "theme_core.h"
#include "theme_gen_core.h"
int main(void)
{
    char c; unsigned a, b, d; int dir;
    while (scanf(" %c", &c) == 1) {
        if (c == 'F' && scanf("%u %u %u", &a, &b, &d) == 3) printf("%u %u\n", tg_fit((uint16_t)a, (uint16_t)b, d), tg_contrast10(tg_fit((uint16_t)a, (uint16_t)b, d), (uint16_t)b));
        else if (c == 'C' && scanf("%u %u", &a, &b) == 2) printf("%u\n", tg_contrast10((uint16_t)a, (uint16_t)b));
        else if (c == 'P' && scanf("%u %u %d", &a, &b, &dir) == 3) printf("%u\n", tc_pick_step(a, b, dir));
        else if (c == 'V' && scanf("%u %u %u", &a, &b, &d) == 3) printf("%u\n", tc_valid(a, b, d));
    }
    return 0;
}
