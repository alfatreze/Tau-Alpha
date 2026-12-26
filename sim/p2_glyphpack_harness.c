// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include "glyphpack_core.h"
/* argv[1]: a pack file. Commands on stdin: O open, F cp (the 256 indices or "-"), U hex (code points of a string), C cp (cache), P fg bg (ramp), X byte xor (damage, then open). */
int main(int argc, char **argv)
{
    static uint8_t raw[1 << 20]; uint32_t len = 0;
    if (argc > 1) { FILE *f = fopen(argv[1], "rb"); if (!f) return 2; len = (uint32_t)fread(raw, 1, sizeof raw, f); fclose(f); }
    gp_t g = { 0 }; static gc_t c; gc_clear(&c);
    char op; unsigned a, b;
    while (scanf(" %c", &op) == 1) {
        if (op == 'O') printf("%d %u %u\n", gp_open(&g, raw, len), g.count, g.count ? g.bpp : 0u);
        else if (op == 'F' && scanf("%u", &a) == 1) {
            const uint8_t *cell = g.count ? gp_find(&g, a) : 0;
            if (!cell) { puts("-"); continue; }
            uint8_t idx[256]; gp_expand(&g, cell, idx);
            for (unsigned i = 0; i < 256; i++) printf("%u ", idx[i]);
            puts("");
        } else if (op == 'U') {
            static char hex[4096], s[2048]; if (scanf("%4095s", hex) != 1) return 1;
            uint32_t n = 0; for (; hex[2 * n] && hex[2 * n] != '-'; n++) { unsigned v; sscanf(hex + 2 * n, "%2x", &v); s[n] = (char)v; }
            s[n] = 0;
            char *exact = malloc(n + 1); memcpy(exact, s, n + 1);          /* the sanitiser sees any read past the end */
            const char *p = exact; uint32_t cp; while ((cp = gp_utf8(&p)) != 0) printf("%u ", cp);
            puts(""); free(exact);
        } else if (op == 'C' && scanf("%u", &a) == 1) { int fill, ev; const uint32_t s = gc_get(&c, a, &fill, &ev); uint32_t x, y; gc_slot_xy(s, &x, &y); printf("%u %d %d %u %u\n", s, fill, ev, x, y); }
        else if (op == 'P' && scanf("%u %u", &a, &b) == 2) { uint16_t pal[16]; gp_ramp((uint16_t)a, (uint16_t)b, pal); for (unsigned i = 0; i < 16; i++) printf("%u ", pal[i]); puts(""); }
        else if (op == 'X' && scanf("%u %u", &a, &b) == 2) {
            static uint8_t bad[1 << 20]; memcpy(bad, raw, len); if (a < len) bad[a] ^= (uint8_t)b;
            uint8_t *exact = malloc(len ? len : 1); memcpy(exact, bad, len);
            gp_t h = { 0 }; printf("%d\n", gp_open(&h, exact, len)); free(exact);
        } else if (op == 'T' && scanf("%u", &a) == 1) { uint8_t *exact = malloc(a ? a : 1); memcpy(exact, raw, a < len ? a : len); gp_t h = { 0 }; printf("%d\n", gp_open(&h, exact, a < len ? a : len)); free(exact); }
    }
    return 0;
}
