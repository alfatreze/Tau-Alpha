// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The PSRAM address aliases and the instruction-cache flush: the hardware facts the meter host needs, so ui code names a region instead of an address.
 * The CPU sees PSRAM at 0x24000000. The same bytes are reachable through the data alias (bit 31 set: 0xA4000000), which bypasses the instruction path; code is
 * written through the data alias and executed at the plain address, after icache_flush(). Everything here is a constant or an inline: no code, no data of its own. */
#ifndef P2_PSRAM_ALIAS_H
#define P2_PSRAM_ALIAS_H
#include <stdint.h>
#define PSRAM_DATA_ALIAS_BIT 0x80000000u
/* a PSRAM address seen through the data alias, as a word pointer or a byte pointer */
#define PSRAM_DATA_W(a) ((volatile uint32_t *)(uintptr_t)((uint32_t)(a) | PSRAM_DATA_ALIAS_BIT))
#define PSRAM_DATA_B(a) ((volatile uint8_t *)(uintptr_t)((uint32_t)(a) | PSRAM_DATA_ALIAS_BIT))
/* The meter host's regions (the rest of the PSRAM map is in the modules that own it). */
#define PSRAM_METR      0x24550000u     /* the METR section of tau-assets.bin, copied at boot; 64 KiB, the Layered Wave ring starts at 0x24560000 */
#define PSRAM_METR_SIZE 0x10000u
#define PSRAM_MTOC      0x24900000u     /* the meter bin's header and TOC (file offsets 0..pv_off) */
#define PSRAM_MPV       0x24910000u     /* the meter bin's previews (pv_off..packs_off): up to 16 KiB + 64 KiB before the pack window at 0x24970000 */
/* fence.i: VexRiscv decodes it as the instruction cache's flush. Emitted as a raw word because the toolchain is built for rv32im without Zifencei. */
static inline void icache_flush(void) { __asm__ volatile (".word 0x0000100f" ::: "memory"); }
#endif
