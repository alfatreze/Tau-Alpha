// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* tools/screens/rv32.h -- a small RV32IM interpreter, so the preview runs a meter pack's own machine code (the bytes that go on the card) and not a rewrite of it. The guest sees the
 * Pocket's addresses: on-chip RAM, the PSRAM window (plain and data alias) and the registers; everything else is a fault. A call to a host-table entry leaves through a trap address.
 * Untrusted code: it reaches nothing but these arrays, and an instruction limit ends an endless loop. */
#ifndef SCREENS_RV32_H
#define SCREENS_RV32_H
#include <stdint.h>
#define RV_RAM_SIZE 0x30000u
#define RV_PS_BASE  0x24500000u
#define RV_PS_SIZE  0x00480000u            /* 0x24500000..0x2497FFFF: the meters' PSRAM regions and the pack window */
#define RV_TRAP     0x70000000u            /* host table entry i is the address RV_TRAP + 4 * i */
#define RV_RETURN   0x7FFFFFF0u
extern uint8_t rv_ram[RV_RAM_SIZE], rv_ps[RV_PS_SIZE];
enum { RV_OK = 0, RV_E_ADDR = 1, RV_E_OP = 2, RV_E_LIMIT = 3 };
extern uint32_t rv_fault, rv_fault_pc;
uint8_t *rv_ptr(uint32_t a, uint32_t n);   /* the host address of n guest bytes, 0 when they are not memory */
uint32_t rv_call(uint32_t entry, uint32_t a0, uint32_t a1, uint32_t sp, uint32_t limit);
uint32_t rv_trap(uint32_t index, const uint32_t *a);          /* supplied by the pack host (packs.c) */
#endif
