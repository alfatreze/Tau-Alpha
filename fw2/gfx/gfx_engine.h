// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The draw engine's bookkeeping outside the drawing API: the T0/T3 counters of the Talos plan and the recovery after a cut pack tick. Owned and written by fw2/gfx/gfx.c only; every
 * other module reads (the Info page and the Report, the per-meter cost profiler). Kept out of gfx.h on purpose: the meter sources, the WebAssembly twins and the SDK copy hash gfx.h,
 * and none of them may see or depend on these. The counters exist in the Diagnostic Build only (gfx.c `#if P2_DIAG`); the normal build does not define them, so only code that is
 * itself built with P2_DIAG may use them. */
#ifndef P2_GFX_ENGINE_H
#define P2_GFX_ENGINE_H
#include <stdint.h>
#define GFX_FENCE_REASONS 7u     /* gfx_fence_n/gfx_fence_c index: 0 other (public gfx_fence), 1 frame end, 2 palette load, 3 bases, 4 compose before, 5 compose after, 6 blend off */
extern uint32_t gfx_polls, gfx_stalls, gfx_stall_cyc, gfx_fences, gfx_fence_cyc, gfx_fence_tmo;   /* command-FIFO reads, waits and cycles; fences, cycles spent in them, time-outs */
extern uint32_t gfx_flip_n, gfx_flip_cyc, gfx_flip_max;                                          /* the wait for a flip to land at a vblank: count, cycles, the longest */
extern uint32_t gfx_fence_n[GFX_FENCE_REASONS], gfx_fence_c[GFX_FENCE_REASONS];                 /* fences and their cycles, by reason */
extern uint32_t gfx_hw_ovf, gfx_hw_uf, gfx_hw_fence_st;                                          /* Talos T3: queue pushes dropped, scan-out lines late, which fence is in use */
extern uint32_t gfx_blend_state, gfx_blend_tries;                                                /* the hardware blend probe: 0 not asked, 1 works, 2 no blend, 3 no answer; the tries */
/* After a pack tick was cut off by the watchdog (platform wd_run returned 1): wait for the engine to finish what it accepted and make every host-side shadow honest again. The caller
 * (the meter host, fw2/ui/meters_packs.c) then forces a full repaint. */
void gfx_recover(void);
#endif
