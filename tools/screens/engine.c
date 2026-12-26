// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* tools/screens/engine.c -- a software model of the registers the player's screen code draws through (src/fpga/core/tau_talos.sv): the RECT, CHAR, BLIT, BAR, SBLIT and CBLIT commands, the palette,
 * the glyph memory with its dark and light text weights, the blend, the SDRAM mailbox and the two display buffers, plus the read side of the audio meters (spectrum, wave, statistics).
 * Commands run at once, so the queue is never full, a fence has always landed and a flip is immediate. Time is the variable host_now (66.667 MHz cycles), moved by the page. */
#include "engine.h"
#include "../../fw2/platform/mmio.h"
#include "../../fw2/cores/spectrum_core.h"

#define STRIDE 512u
#define BUF1   1048576u
#define WORDS  (BUF1 + STRIDE * 1024u)
uint32_t host_now;
static uint16_t mem[WORDS], clut[256];
static uint32_t glyph[192u * 32u] = {
    [191u * 32u] =
#include "star.inc"                        /* the favorites star, from src/fpga/core/font_ram.v (build.py) */
};
static uint32_t fb_addr, fb_size, fb_color, blt_idx, src_base, dst_base, blend, cpu_buf, disp_buf, fences, clut_idx, font_idx, font_loads, font_n, sdr_addr, sdr_data, sdr_rd, text_light;
host_audio_t host_audio;
static uint32_t spec_idx, wave_idx, stats_idx, win_ctr, pk_clear;
static uint32_t mean_of[16];

static const uint8_t wt_dark[16]  = { 0, 4, 6, 7, 8, 9, 10, 11, 12, 13, 13, 14, 15, 15, 16, 16 };
static const uint8_t wt_light[16] = { 0, 0, 1, 2, 2, 3, 4, 4, 5, 6, 7, 8, 9, 11, 13, 16 };

static inline uint32_t vis(uint32_t a) { return cpu_buf && a < STRIDE * 360u ? a + BUF1 : a; }      /* the drawing buffer: the visible rows are doubled, the stash rows are shared */
static inline uint16_t rd16(uint32_t a) { return a < WORDS ? mem[a] : 0u; }
static inline void wr16(uint32_t a, uint16_t v) { if (a < WORDS) mem[a] = v; }
static uint16_t mix16(uint16_t f, uint16_t b, uint32_t w)
{
    const uint32_t r = (((f >> 11) & 31u) * w + ((b >> 11) & 31u) * (16u - w)) >> 4, g = (((f >> 5) & 63u) * w + ((b >> 5) & 63u) * (16u - w)) >> 4, l = ((f & 31u) * w + (b & 31u) * (16u - w)) >> 4;
    return (uint16_t)(r << 11 | g << 5 | l);
}
static uint16_t blend16(uint16_t f, uint16_t b, uint32_t a)
{
    const uint32_t n = 256u - a;
    const uint32_t r = (((f >> 11) & 31u) * a + ((b >> 11) & 31u) * n) >> 8, g = (((f >> 5) & 63u) * a + ((b >> 5) & 63u) * n) >> 8, l = ((f & 31u) * a + (b & 31u) * n) >> 8;
    return (uint16_t)(r << 11 | g << 5 | l);
}
static void op_char(uint32_t code)
{
    const uint32_t g = code < 0x80u ? code - 0x20u : code == 0x80u ? 191u : code - 0xA0u + 95u;
    const uint16_t fg = (uint16_t)fb_color, bg = (uint16_t)(fb_color >> 16);
    const uint8_t *wt = text_light ? wt_light : wt_dark;
    if (g >= 192u) return;
    for (uint32_t y = 0; y < 16u; y++)
        for (uint32_t x = 0; x < 16u; x++) {
            const uint32_t cov = (glyph[g * 32u + y * 2u + (x >> 3)] >> (4u * (x & 7u))) & 15u;
            wr16(vis(fb_addr + y * STRIDE + x), mix16(fg, bg, wt[cov]));
        }
}
static uint32_t ext(uint32_t n, uint32_t sel) { const uint32_t s = sel == 0u ? n : sel == 1u ? (n * 3u) >> 1 : sel == 2u ? n << 1 : n * 3u; return s > 127u ? 127u : s; }
static void go(uint32_t v)
{
    const uint32_t op = (v & 7u) | ((v >> 14 & 1u) << 3), w = fb_size & 511u, h = fb_size >> 9 & 511u;
    const uint32_t src = ((fb_color & 7u) << 16) | (fb_color >> 16);
    if (op == 9u) { fences++; return; }
    if (op == 1u) { for (uint32_t y = 0; y < h; y++) for (uint32_t x = 0; x < w; x++) wr16(vis(fb_addr + y * STRIDE + x), (uint16_t)fb_color); return; }
    if (op == 2u) { op_char((v >> 3 & 0x7Fu) | (v >> 15 & 1u) << 7); return; }
    if (op == 5u) {
        const uint32_t lit = (v >> 3 & 0x7Fu) | (v >> 15 & 3u) << 7, un = lit >= h ? 0u : h - lit;
        for (uint32_t y = 0; y < h; y++) { const uint16_t c = (uint16_t)(y >= un ? fb_color : fb_color >> 16); for (uint32_t x = 0; x < w; x++) wr16(vis(fb_addr + y * STRIDE + x), c); }
        return;
    }
    if (op == 4u || op == 7u) {                                        /* a row is read whole into the row buffer, then written; rows run top to bottom */
        const uint32_t s0 = src_base + src, d0 = dst_base + fb_addr, cw = w & 127u; uint16_t row[128];
        for (uint32_t y = 0; y < h; y++) {
            for (uint32_t x = 0; x < cw; x++) { const uint16_t p = rd16(s0 + y * STRIDE + x); row[x] = op == 7u ? clut[p & 255u] : p; }
            for (uint32_t x = 0; x < cw; x++) { const uint32_t d = d0 + y * STRIDE + x; wr16(d, op == 4u && (blend & 1u) ? blend16(row[x], rd16(d), blend >> 8 & 255u) : row[x]); }
        }
        return;
    }
    if (op == 6u) {                                                    /* nearest, one Bresenham step a pixel */
        static const uint8_t num[4] = { 1, 2, 1, 1 }, den[4] = { 1, 3, 2, 3 };
        const uint32_t sx = v >> 10 & 3u, sy = v >> 12 & 3u, ow = ext(w, sx), oh = ext(h, sy); uint32_t ey = 0, ay = 0; uint16_t row[128];
        for (uint32_t y = 0; y < oh; y++) {
            uint32_t ex = 0, ax = 0;
            for (uint32_t x = 0; x < ow; x++) { row[x] = rd16(src_base + src + ey * STRIDE + ex); ax += num[sx]; if (ax >= den[sx]) { ax -= den[sx]; ex++; } }
            for (uint32_t x = 0; x < ow; x++) wr16(dst_base + fb_addr + y * STRIDE + x, row[x]);
            ay += num[sy]; if (ay >= den[sy]) { ay -= den[sy]; ey++; }
        }
    }
}

uint32_t host_rd(uint32_t a)
{
    switch (a) {
    case R_CYCLES: host_now += 16u; return host_now;                   /* every look at the clock takes a little time, so the firmware's own short waits end */
    case R_FB_GO: return 2u;
    case R_GFX_STATUS: return 0x80010100u;
    case R_GFX_FENCE: return fences;
    case R_DBUF_DISP: return 0x80000000u | disp_buf;
    case R_DBUF_CPU: return 0x80000000u | cpu_buf;
    case 0x80000080u: return sdr_rd;                                   /* the mailbox's read word */
    case 0x80000114u: return 0x80000000u | text_light;
    case R_FONT_CTRL: return 0x90000000u | (font_loads & 0xFFFu) << 16 | 191u * 32u;
    case R_PS_ID: return 0x50535231u;
    case R_PS_CFG: return 0x10000u;
    case R_HAL_CTRL: return 0x80000000u;
    case 0x800000E8u: return 0u;                                       /* no beam: nothing has to wait for it */
    case R_SPEC_ST: return win_ctr << 16;
    case 0x800000E0u: return mean_of[spec_idx & 15u];
    case R_WAVE_DATA: return host_audio.wave[wave_idx & 255u];
    case R_WAVE_PK: return pk_clear ? 0u : host_audio.peaks;
    case R_WAVE_ST: return 0u;
    case R_STATS_DATA: return stats_idx < 8u ? host_audio.stats[stats_idx] : 0u;
    default: return 0u;
    }
}
void host_wr(uint32_t a, uint32_t v)
{
    switch (a) {
    case R_FB_ADDR: fb_addr = v & 0x7FFFFu; break;
    case R_FB_SIZE: fb_size = v; break;
    case R_FB_COLOR: fb_color = v; break;
    case R_FB_GO: go(v); break;
    case R_BLT_IDX: blt_idx = v; break;
    case R_BLT_DATA: if (blt_idx == 0u) src_base = v; else if (blt_idx == 2u) dst_base = v; else if (blt_idx == 5u) blend = v; break;
    case 0x800000C8u: clut_idx = v; break;
    case 0x800000CCu: clut[clut_idx++ & 255u] = (uint16_t)v; break;
    case R_SDR_ADDR: sdr_addr = v; break;
    case R_SDR_DATA: sdr_data = v; break;
    case R_SDR_CTRL:
        if (v == 0x3Fu) { wr16(sdr_addr, (uint16_t)sdr_data); wr16(sdr_addr + 1u, (uint16_t)(sdr_data >> 16)); }
        else sdr_rd = rd16(sdr_addr) | (uint32_t)rd16(sdr_addr + 1u) << 16;
        break;
    case R_DBUF_CPU: cpu_buf = v & 1u; break;
    case R_DBUF_DISP: if (v & 1u) disp_buf ^= 1u; break;
    case 0x80000114u: text_light = v & 1u; break;
    case R_FONT_CTRL: if (v & 1u) { font_idx = 0; font_n = 0; } break;
    case R_FONT_DATA: if (font_idx < 191u * 32u) glyph[font_idx++] = v; if (++font_n == 191u * 32u) font_loads++; break;
    case 0x800000DCu: spec_idx = v; break;
    case R_WAVE_IDX: wave_idx = v; break;
    case R_WAVE_CTL: if (v & 1u) pk_clear = 1u; break;
    case R_STATS_IDX: stats_idx = v; break;
    default: break;
    }
}
/* One finished spectrum window: the page gives the 0..255 level each band should reach; the hardware's mean is the smallest one the firmware's own scale turns into that level. */
void host_window(void)
{
    for (uint32_t b = 0; b < 16u; b++) {
        uint32_t lo = 0, hi = 0xFFFFFu; const uint32_t want = host_audio.level[b];
        while (lo < hi) { const uint32_t m = (lo + hi) >> 1; if (spec_level(m, b) >= want) hi = m; else lo = m + 1u; }
        mean_of[b] = want ? lo : 0u;
    }
    pk_clear = 0u; win_ctr = (win_ctr + 1u) & 0xFFFFu;
}
void host_screen(uint8_t *rgba)
{
    const uint16_t *p = mem + (disp_buf ? BUF1 : 0u);
    for (uint32_t y = 0; y < 360u; y++)
        for (uint32_t x = 0; x < 400u; x++, rgba += 4) {
            const uint32_t c = p[y * STRIDE + x], r = c >> 11, g = c >> 5 & 63u, b = c & 31u;
            rgba[0] = (uint8_t)(r << 3 | r >> 2); rgba[1] = (uint8_t)(g << 2 | g >> 4); rgba[2] = (uint8_t)(b << 3 | b >> 2); rgba[3] = 255u;
        }
}
const uint16_t *host_shown(void) { return mem + (disp_buf ? BUF1 : 0u); }
