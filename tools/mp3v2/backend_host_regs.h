// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-17 host build of fw2/decode/poly_hw.c (own code, Tau Alpha): with P2_HOST, fw2/platform/mmio.h leaves REG_RD/REG_WR to the test, and this header
 * (passed with -include) routes them to the register-level model of the window unit in tools/mp3v2/backend_unit_harness.c. */
#ifndef MERA_BACKEND_HOST_REGS_H
#define MERA_BACKEND_HOST_REGS_H
#include <stdint.h>
uint32_t mera_reg_rd(uint32_t a);
void mera_reg_wr(uint32_t a, uint32_t v);
#define REG_RD(a) mera_reg_rd(a)
#define REG_WR(a, v) mera_reg_wr((a), (v))
#endif
