// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 platform layer: capabilities (one typed struct, probed once), the boot interlock, the version stamp, the stack high-water mark. Spec principle P10. */
#ifndef P2_PLATFORM_H
#define P2_PLATFORM_H
#include <stdint.h>
#include "mmio.h"

typedef struct {
    uint8_t ring, gain, cymo, halcyon, poly, lpc, wave, stats, spec, dbuf, under, font;   /* 1 = the unit is built into this bitstream */
    uint32_t core_version;
} caps_t;

extern caps_t caps;

/* The CORE_VERSION this image accepts (192 KB + CLK66 + writable font memory bitstream, rev 27;
 * WIDE=1: the 1,024-word draw engine, rev 28). The same text is in the ROM as TAUFWPAIR (platform.c) for the
 * package checks. */
#ifndef P2_WIDE
#define P2_WIDE 0
#endif
#if P2_WIDE
#define P2_CORE_VERSION 0x4D50331Cu
#else
#define P2_CORE_VERSION 0x4D50331Bu
#endif

void platform_probe(void);                       /* fills caps */
int  platform_version_ok(void);
void platform_halt_pattern(void) __attribute__((noreturn));   /* the unmistakable interlock failure */
extern const char p2_ver_field[48];              /* "TAUVER:" + the stamped build version (the packagers patch it into the ROM); the version text starts at +7 */
uint32_t platform_stack_peak(void);              /* bytes of the stack ever used */
uint32_t platform_image_bytes(void);
/* Pack watchdog: runs fn(arg) with the hardware watchdog armed for `limit` clk cycles and the CPU's timer interrupt open only for that window. Returns 0 when fn returned, 1 when the
 * watchdog cut it off (the caller's registers and stack are back, the caller reconciles the engine with gfx_recover (fw2/gfx/gfx_engine.h) and strikes the pack). Without a watchdog in the bitstream it just calls fn. Host builds: a plain call
 * (-DWD_HOST_CUT makes the host stub report a cut without running fn while the harness's wd_host_cut is 1, for the strike-path test). */
#ifdef P2_HOST
#ifdef WD_HOST_CUT
extern uint32_t wd_host_cut;                                   /* the host test's switch (the harness owns it): 1 = every guarded call is cut without running fn, 0 = it runs */
static inline int wd_run(uint32_t limit, void (*fn)(const void *), const void *arg) { (void)limit; if (!wd_host_cut) { fn(arg); return 0; } return 1; }
#else
static inline int wd_run(uint32_t limit, void (*fn)(const void *), const void *arg) { (void)limit; fn(arg); return 0; }
#endif
#else
int wd_run(uint32_t limit, void (*fn)(const void *), const void *arg);
#endif
uint32_t platform_free_bytes(void);              /* between the image and the DMA buffers */
#endif
