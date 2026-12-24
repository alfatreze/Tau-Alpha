// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* argv: language file, then English strings. Prints "1" or "0" for the open, then one translation per string. */
#include <stdio.h>
#include <stdlib.h>
#include "../fw2/cores/lang_core.h"

int main(int argc, char **argv)
{
    FILE *f = fopen(argv[1], "rb"); if (!f) return 2;
    static uint8_t tmp[1u << 20]; const size_t n = fread(tmp, 1, sizeof tmp, f); fclose(f);
    uint8_t *d = malloc(n ? n : 1); for (size_t i = 0; i < n; i++) d[i] = tmp[i];            /* exact size, so the sanitizer sees an overrun */
    lg_t g; const uint32_t ok = lg_open(&g, d, (uint32_t)n); printf("%u\n", ok);
    if (ok) { const uint32_t at = lg_pack_at(d); if (lg_length(at, d + at) != n) printf("WRONG LENGTH\n"); }        /* what the player reads from the card */
    for (int i = 2; i < argc; i++) puts(lg_tr(&g, argv[i]));
    free(d); return 0;
}
