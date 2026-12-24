// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host check of fw2/ui/meterlist_thumb.c: the stash plane the module builds from each meter's run-length stream, and the palette and blit it issues. Prints, per meter, the plane rows as one hex string, then the palette and the blit. */
#include <stdio.h>
#include <stdint.h>
#include <stdlib.h>
#include "../fw2/cores/meter_desc_core.h"
#include "../fw2/ui/meterlist_thumb.c"
uint16_t th_role[TR_COUNT];
/* the pack-only rows: their previews come from the descriptors in argv[1..] (each in the slot its header names), read through the same core the firmware uses */
static uint8_t desc[METER_SLOTS][4096]; static uint32_t dlen[METER_SLOTS];
static int drd(void *ctx, uint32_t off, uint8_t *dst, uint32_t n) { const uint32_t r = (uint32_t)(uintptr_t)ctx; if (off > dlen[r] || n > dlen[r] - off) return 0; for (uint32_t i = 0; i < n; i++) dst[i] = desc[r][off + i]; return 1; }
static int hdr(uint32_t m, md_hdr_t *h) { return m >= METER_N && m < METER_SLOTS && dlen[m] && md_header(drd, (void *)(uintptr_t)m, dlen[m], h); }
int meters_is_builtin(uint32_t m) { return m < METER_N; }
int meters_present(uint32_t m) { return m < METER_N || (m < METER_SLOTS && dlen[m]); }
uint32_t meters_thumb_len(uint32_t m) { md_hdr_t h; return hdr(m, &h) ? h.rle_len : 0u; }
int meters_thumb_rle(uint32_t m, uint32_t i, uint8_t *v) { md_hdr_t h; return hdr(m, &h) && md_rle_byte(drd, (void *)(uintptr_t)m, &h, i, v); }
int meters_thumb_col(uint32_t m, uint32_t c, uint16_t *fixed, uint8_t *a, uint8_t *b, uint8_t *t, uint8_t *n) { md_hdr_t h; md_col_t e; if (!hdr(m, &h) || !md_col(drd, (void *)(uintptr_t)m, &h, c, &e)) return 0; *fixed = e.fixed; *a = e.a; *b = e.b; *t = e.t; *n = e.n; return 1; }
static uint8_t plane[64][56 * 7]; static uint32_t cnt, pal[8], npal; static int bad;
void gfx_rect_stash(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t c) { if (h != 1 || y < THUMB_PLANE_Y || y >= THUMB_PLANE_Y + 64u || x + w > 56u * 7u) { bad = 1; return; } for (uint32_t i = 0; i < w; i++) plane[y - THUMB_PLANE_Y][x + i] = (uint8_t)c; }
void gfx_clut_begin(uint32_t s) { if (s != 0) bad = 1; npal = 0; }
void gfx_clut_put(uint16_t c) { pal[npal++ & 7u] = c; }
static uint32_t bsx, bsy, bdx, bdy, bw, bh;
void gfx_cblit(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h) { bsx = sx; bsy = sy; bdx = dx; bdy = dy; bw = w; bh = h; cnt++; }
static uint32_t big[12];
void gfx_cblit_abs(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h) { big[0] = sx; big[1] = sy; big[2] = dx; big[3] = dy; big[4] = w; big[5] = h; }
void gfx_sblit(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h, uint32_t k) { big[6] = sx; big[7] = sy; big[8] = dx; big[9] = dy; big[10] = w * k; big[11] = h * k; }
int main(int argc, char **argv)
{
    for (int a = 1; a < argc; a++) { static uint8_t tmp[4096]; FILE *f = fopen(argv[a], "rb"); const uint32_t n = f ? (uint32_t)fread(tmp, 1, sizeof tmp, f) : 0u; if (f) fclose(f); if (n < 40u) continue; const uint32_t slot = (uint32_t)tmp[34] | ((uint32_t)tmp[35] << 8); if (slot < METER_SLOTS) { for (uint32_t i = 0; i < n; i++) desc[slot][i] = tmp[i]; dlen[slot] = n; } }
    for (uint32_t i = 0; i < TR_COUNT; i++) th_role[i] = (uint16_t)((i * 0x0841u + 0x1234u) & 0xFFFFu);          /* distinct, known role colours (the test computes the expected palette from them) */
    for (uint32_t m = 0; m < METER_SLOTS; m++) {
        if (!meters_present(m)) continue;
        meter_thumb_draw(m, 20u + m, 50u + m); meter_thumb_draw(m, 20u + m, 50u + m);       /* twice: the plane is built once */
        printf("m%u ", m);
        for (uint32_t y = 0; y < 32u; y++) for (uint32_t x = 0; x < 56u; x++) printf("%u", plane[y + m / 7u % 2u * 32u][(m % 7u) * 56u + x]);
        printf(" pal"); for (uint32_t c = 0; c < 8u; c++) printf(" %u", pal[c]);
        printf(" blit %u %u %u %u %u %u\n", bsx, bsy, bdx, bdy, bw, bh);
        meter_thumb_draw_big(m, 9, 11);
        printf("B%u", m); for (uint32_t i = 0; i < 12u; i++) printf(" %u", big[i]); printf("\n");
    }
    printf("calls %u bad %d\n", cnt, bad);
    return 0;
}
