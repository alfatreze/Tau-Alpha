// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/gfx/cjk.c over a simulated screen and off-screen stash. argv[1]: a pack; argv[2]: the output picture (raw RGB565, 512 x 1024 words); argv[3]: 1 = the mailbox halves are swapped.
 * stdin: lines "x y fg bg utf8-in-hex". Prints the returned x, the width, and how many glyphs were uploaded so far. */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define P2_COLD_TEXT
#define P2_MMIO_H
static uint32_t cache_mem[512];
#define CJK_CACHE_AT ((uintptr_t)cache_mem)
static uint16_t fb[1024 * 512], clut[16];
static int swapped, uploads, queued_reads[1024 * 512], unfenced_overwrite;
#include "cjk.h"
#include "gfx.h"
int gfx_mb_write(uint32_t a, uint32_t d)
{
    if (queued_reads[a]) unfenced_overwrite++;
    fb[a + (swapped ? 1u : 0u)] = (uint16_t)d; fb[a + (swapped ? 0u : 1u)] = (uint16_t)(d >> 16); uploads++; return 0;
}
int gfx_mb_read(uint32_t a, uint32_t *d) { *d = (uint32_t)fb[a + (swapped ? 1u : 0u)] | (uint32_t)fb[a + (swapped ? 0u : 1u)] << 16; return 0; }
void gfx_fence(void) { memset(queued_reads, 0, sizeof queued_reads); }
void gfx_blit_abs(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h) { for (uint32_t r = 0; r < h; r++) for (uint32_t c = 0; c < w; c++) fb[(dy + r) * 512 + dx + c] = fb[(sy + r) * 512 + sx + c]; }
void gfx_clut_load(uint32_t start, const uint16_t *c, uint32_t n) { gfx_fence(); for (uint32_t i = 0; i < n; i++) clut[start + i] = c[i]; }
void gfx_cblit_stash(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h)
{
    for (uint32_t r = 0; r < h; r++) for (uint32_t c = 0; c < w; c++) { const uint32_t a = (sy + r) * 512 + sx + c; queued_reads[a] = 1; fb[(dy + r) * 512 + dx + c] = clut[fb[a] & 15u]; }
}
uint32_t gfx_text_width(const char *s) { return 8u * (uint32_t)strlen(s); }
uint32_t gfx_text(uint32_t x, uint32_t y, const char *s, uint16_t fg, uint16_t bg)          /* the built-in font: a solid 8 x 16 block in the text colour */
{
    (void)bg; for (; *s && x + 16u <= 400u; s++, x += 8u) for (uint32_t r = 0; r < 16; r++) for (uint32_t c = 0; c < 8; c++) fb[(y + r) * 512 + x + c] = fg;
    return x;
}
#include "cjk.c"
int main(int argc, char **argv)
{
    static uint8_t raw[1 << 20]; uint32_t len = 0;
    if (argc < 4) return 2;
    FILE *f = fopen(argv[1], "rb"); if (f) { len = (uint32_t)fread(raw, 1, sizeof raw, f); fclose(f); }
    swapped = atoi(argv[3]);
    printf("%d\n", cjk_open(raw, len));
    unsigned x, y, fg, bg; static char hex[8192], s[4096];
    while (scanf("%u %u %u %u %8191s", &x, &y, &fg, &bg, hex) == 5) {
        uint32_t n = 0; for (; hex[2 * n] && hex[2 * n] != '-'; n++) { unsigned v; sscanf(hex + 2 * n, "%2x", &v); s[n] = (char)v; }
        s[n] = 0;
        const uint32_t end = cjk_text(x, y, s, (uint16_t)fg, (uint16_t)bg);
        printf("%u %u %d %d\n", end, cjk_width(s), uploads / 128, unfenced_overwrite);
    }
    f = fopen(argv[2], "wb"); fwrite(fb, 2, sizeof fb / 2, f); fclose(f);
    return 0;
}
