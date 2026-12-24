// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* -include'd before every firmware source of the screens module: register accesses go to the software model in engine.c (the same seam the host tests use, sim/p2_host_regs.h). */
#ifndef SCREENS_HOST_PRE_H
#define SCREENS_HOST_PRE_H
#include <stdint.h>
uint32_t host_rd(uint32_t a);
void host_wr(uint32_t a, uint32_t v);
#define REG_RD(a) host_rd((uint32_t)(a))
#define REG_WR(a, v) host_wr((uint32_t)(a), (v))
/* halcyon_hw.h reads one register through REG() and lets the includer choose the write */
#define REG(a) host_rd((uint32_t)(a))
#define HAL_WR(a, v) host_wr((uint32_t)(a), (v))
/* the preset reader's PSRAM cache is a plain array here */
extern volatile uint32_t host_mph_cache[1024];
#define MPH_PSRAM host_mph_cache
#endif
