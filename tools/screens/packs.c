// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* tools/screens/packs.c -- the player's own meter host (fw2/ui/meters.c, unchanged) with the places that touch the Pocket's address space pointed at the interpreter: the pack window and the scratch
 * are guest memory, and a call into a pack runs its RV32 code (rv32.c). A pack that faults or never ends is cut exactly where the hardware watchdog would cut it, and the host strikes it out. */
#include "host_pre.h"
#include "rv32.h"
#include "../../fw2/platform/platform.h"
#define P2_PACKS 1
#define MTR_STATE
static uint32_t toc_mem[(40u + 256u * 64u) / 4u + 4u], pv_mem[0x10000u / 4u + 4u], metr_mem[0x10000u / 4u];
#define MTR_TOC_BASE ((volatile uint32_t *)toc_mem)
#define MTR_PV_BASE ((volatile uint32_t *)pv_mem)
#define METR_PSRAM metr_mem
#define PACK_WINDOW_DATA (rv_ps + (MB_WINDOW - RV_PS_BASE))
#define PACK_SCRATCH (rv_ram + MTR_PACK_SCRATCH_ORG)
#define PACK_CALL(e, in, api) pack_call((e), (in))
#define MTR_FLUSH() ((void)0)
static uint32_t pack_call(uint32_t e, const void *in);
static int host_wd_run(uint32_t limit, void (*fn)(const void *), const void *arg) { (void)limit; rv_fault = 0; fn(arg); return rv_fault != 0; }
#define wd_run host_wd_run
#include "../../fw2/ui/meters.c"

#define G_IN     0x2A000u
#define G_API    0x2A100u
#define G_ROLE   0x2A200u
#define G_PARAM  0x2A300u
#define G_STATS  0x2A400u
#define G_SPEC   0x2A500u
#define G_STACK  0x2FFF0u                  /* 23 KB of stack below the top of on-chip RAM; the player gives a pack about 4 */
#define G_LIMIT  60000000u                 /* instructions in one picture: about a second of the Pocket's processor */
uint32_t packs_last_fault, packs_last_pc;
_Static_assert(sizeof(void *) == 4u && sizeof(mtr_host_api_t) == 23u * 4u, "the pack ABI is ILP32 on both sides");
static void put(uint32_t at, const void *s, uint32_t n) { const uint8_t *p = s; for (uint32_t i = 0; i < n; i++) rv_ram[at + i] = p[i]; }
static uint32_t pack_call(uint32_t e, const void *vin)
{
    mtr_in_t in = *(const mtr_in_t *)vin; uint32_t t[23];
    put(G_SPEC, in.spec, MTR_BANDS); in.spec = (const uint8_t *)(uintptr_t)G_SPEC; in.wave = 0;
    put(G_IN, &in, sizeof in); put(G_ROLE, th_role, sizeof th_role); put(G_PARAM, act_mv, sizeof act_mv); put(G_STATS, pack_stats, sizeof pack_stats);
    for (uint32_t i = 0; i < 23u; i++) t[i] = RV_TRAP + 4u * i;
    t[0] = MTR_PACK_ABI; t[2] = G_ROLE; t[3] = G_PARAM; t[4] = G_STATS;
    put(G_API, t, sizeof t);
    const uint32_t r = rv_call(e, G_IN, G_API, G_STACK, G_LIMIT);
    for (uint32_t i = 0; i < sizeof pack_stats; i++) ((uint8_t *)pack_stats)[i] = rv_ram[G_STATS + i];
    if (rv_fault) { packs_last_fault = rv_fault; packs_last_pc = rv_fault_pc; }
    return r;
}
uint32_t rv_trap(uint32_t k, const uint32_t *a)                    /* host table entry k (fw2/ui/meter_pack.h), arguments a0.. */
{
    uint8_t *p;
    switch (k) {
    case 1: gfx_rect(a[0], a[1], a[2], a[3], (uint16_t)a[4]); return 0;
    case 5: {
        char s[128]; uint32_t n = 0;
        for (; n + 1u < sizeof s; n++) { p = rv_ptr(a[2] + n, 1u); if (!p) { rv_fault = RV_E_ADDR; return 0; } if (!*p) break; s[n] = (char)*p; }
        s[n] = 0; return gfx_text(a[0], a[1], s, (uint16_t)a[3], (uint16_t)a[4]); }
    case 6: gfx_rect_stash(a[0], a[1], a[2] & 511u, a[3] & 511u, (uint16_t)a[4]); return 0;
    case 7: return (uint32_t)gfx_blend_ready();
    case 8: gfx_blend_on(a[0]); return 0;
    case 9: gfx_blend_blit(a[0], a[1], a[2], a[3], a[4] & 511u, a[5] & 511u); return 0;
    case 10: gfx_blend_off(); return 0;
    case 11: return (uint32_t)gfx_mb_write(a[0], a[1]);
    case 12: { uint32_t v = 0; const int e = gfx_mb_read(a[0], &v); p = rv_ptr(a[1], 4u); if (!p) { rv_fault = RV_E_ADDR; return 0; } for (uint32_t i = 0; i < 4u; i++) p[i] = (uint8_t)(v >> (8u * i)); return (uint32_t)e; }
    case 13: gfx_fence(); return 0;
    case 14: gfx_blit(a[0], a[1], a[2], a[3], a[4] & 511u, a[5] & 511u); return 0;
    case 15: gfx_blit_abs(a[0], a[1], a[2], a[3], a[4] & 511u, a[5] & 511u); return 0;
    case 16: gfx_sblit(a[0], a[1], a[2], a[3], a[4] & 511u, a[5] & 511u, a[6]); return 0;
    case 17: gfx_bar(a[0], a[1], a[2], a[3], a[4], (uint16_t)a[5], (uint16_t)a[6]); return 0;
    case 18: gfx_scroll_down(a[0], a[1], a[2] & 511u, a[3] & 511u, a[4]); return 0;
    case 19: {
        gfx_clut_begin(a[0]);
        for (uint32_t i = 0; i < a[2] && i < 256u; i++) { p = rv_ptr(a[1] + 2u * i, 2u); if (!p) { rv_fault = RV_E_ADDR; return 0; } gfx_clut_put((uint16_t)(p[0] | p[1] << 8)); }
        return 0; }
    case 20: gfx_cblit(a[0], a[1], a[2], a[3], a[4] & 511u, a[5] & 511u); return 0;
    case 21: gfx_scroll_left(a[0], a[1], a[2] & 511u, a[3] & 511u, a[4]); return 0;
    case 22: {                                                      /* lyrics_row(row, width, out, cap) */
        char s[256]; const uint32_t cap = a[3] < sizeof s ? a[3] : sizeof s; if (!cap) return 0;
        const uint32_t r = lyrics_row((int32_t)a[0], a[1], s, cap);
        for (uint32_t i = 0; i < cap; i++) { p = rv_ptr(a[2] + i, 1u); if (!p) { rv_fault = RV_E_ADDR; return 0; } *p = (uint8_t)s[i]; if (!s[i]) break; }
        return r; }
    default: rv_fault = RV_E_ADDR; return 0;
    }
}
