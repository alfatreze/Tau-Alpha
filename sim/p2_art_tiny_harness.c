// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Runs the real art_load of fw2/art/art.c (the test points its tag window at tagwin[]) on a TIM1 file and prints the 42 x 42 copy it leaves in the stash for the library. argv: FILE | swap (0/1) */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint8_t tagwin[4096];
#include "../fw2/art/art.c"
#include "../fw2/platform/platform.h"
caps_t caps; static uint32_t now_c; static uint8_t *file; static uint32_t len; static uint16_t mem[1024 * 512]; static int fail_at = -1;
uint32_t host_rd(uint32_t a) { if (a == 0x8000000Cu) return now_c += 100u; return 0; }
void host_wr(uint32_t a, uint32_t v) { (void)a; (void)v; }
uint32_t slot_opens, slot_open_fails, slot_open_ms_last, slot_open_ms_max; uint8_t slot_err, slot_errcode;
int slot_open_path(uint32_t s, const char *p) { return 1; }
int slot_read_blocking(uint32_t s, uint32_t o, uint32_t d, uint32_t l, uint32_t t) { if (!fail_at--) return 0; if (o + l > len || l > sizeof tagwin) return 0; memcpy(tagwin, file + o, l); return 1; }
int gfx_mb_write(uint32_t a, uint32_t d) { mem[a + !swap] = (uint16_t)(d >> 16); mem[a + swap] = (uint16_t)d; return 0; }
int gfx_mb_read(uint32_t a, uint32_t *o) { *o = 0; return 0; }
void gfx_fence(void) {} void gfx_clut_begin(uint32_t s) {} void gfx_clut_put(uint16_t v) {}
void gfx_rect(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t c) {}
void gfx_rect_stash(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t c) { for (uint32_t j = y; j < y + h; j++) for (uint32_t i = x; i < x + w; i++) mem[j * 512u + i] = c; }
void gfx_cblit(uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e, uint32_t f) {}
int gfx_blend_ready(void) { return 1; } void gfx_blend_on(uint32_t a) {} void gfx_blend_off(void) {}
void gfx_blend_blit(uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e, uint32_t f) {} void gfx_blit_stash(uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e, uint32_t f) {}
void gfx_blend_blit_stash(uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e, uint32_t f) {} void gfx_cblit_abs(uint32_t a, uint32_t b, uint32_t c, uint32_t d, uint32_t e, uint32_t f) {}
int main(int argc, char **argv)
{
    FILE *f = fopen(argv[1], "rb"); file = malloc(1 << 20); len = (uint32_t)fread(file, 1, 1 << 20, f); probed = 1; swap = (uint8_t)atoi(argv[2]);
    memset(mem, 0xA5, sizeof mem); art_key = 7;
    const int rc = art_load("x"); printf("%d %u\n", rc, art_key);
    uint32_t out = 0; for (uint32_t y = 800; y < 870u; y++) for (uint32_t x = 0; x < 512u; x++) if ((x >= ART_TINY || y < TINY_Y || y >= TINY_Y + ART_TINY) && mem[y * 512u + x] != 0xA5A5u) out++;
    printf("%u\n", out);
    for (uint32_t i = 0; i < ART_TINY * ART_TINY; i++) printf("%u ", mem[(TINY_Y + i / ART_TINY) * 512u + i % ART_TINY]);
    fail_at = 2; art_key = 7; { const int e = art_load("x"); printf("\n%d %u\n", e, art_key); }
    return 0;
}
