// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-17 rv32 count build of fw2/decode/poly_hw.c (own code, Tau Alpha): the plan's instruction gate counts with the unit STUBBED (plan section 1): the
 * window-unit registers become a small RAM array (one sw / lw each, as the real MMIO accesses), the status register reads 0 (never busy, so no poll spins) and
 * the PCM read back is whatever the array holds. Passed with -include, together with P2_HOST, by tools/mp3v2/backend_check.py. With MERA_RV32_CHECKSUM
 * (a separate build, never the counting one) every PUSH write also updates a checksum that must equal the host harness's push_checksum (M-1001). */
#ifndef MERA_BACKEND_RV32_REGS_H
#define MERA_BACKEND_RV32_REGS_H
#ifndef __ASSEMBLER__                 /* -include reaches crt0.S too */
#include <stdint.h>
static volatile uint32_t mera_rv32_regs[8];
#define REG_RD(a) (mera_rv32_regs[((uint32_t)(a) >> 2) & 7u])
#ifdef MERA_RV32_CHECKSUM
extern uint32_t mera_rv32_pushsum;
#define REG_WR(a, v) ((a) == 0x80000104u ? (void)(mera_rv32_pushsum = mera_rv32_pushsum * 31u + (uint32_t)(v)) : (void)0, \
                      (void)(mera_rv32_regs[((uint32_t)(a) >> 2) & 7u] = (v)))
#else
#define REG_WR(a, v) (mera_rv32_regs[((uint32_t)(a) >> 2) & 7u] = (v))
#endif
#endif
#endif
