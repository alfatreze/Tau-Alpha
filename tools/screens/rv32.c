// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "rv32.h"
#include "host_pre.h"
uint8_t rv_ram[RV_RAM_SIZE] __attribute__((aligned(16))), rv_ps[RV_PS_SIZE] __attribute__((aligned(16)));
uint32_t rv_fault, rv_fault_pc;
uint8_t *rv_ptr(uint32_t a, uint32_t n)
{
    uint32_t o = (a & 0x7FFFFFFFu) - RV_PS_BASE;                       /* the data alias is the same memory with bit 31 set */
    if (o < RV_PS_SIZE && n <= RV_PS_SIZE - o) return rv_ps + o;
    o = a >= 0xC0000000u ? a - 0xC0000000u : a;                        /* on-chip RAM and its uncached alias */
    if (o < RV_RAM_SIZE && n <= RV_RAM_SIZE - o) return rv_ram + o;
    return 0;
}
typedef uint32_t __attribute__((aligned(1), may_alias)) u32a;
typedef uint16_t __attribute__((aligned(1), may_alias)) u16a;
#define IS_REG(a) (((a) & 0xFFFFF000u) == 0x80000000u)
uint32_t rv_call(uint32_t entry, uint32_t a0, uint32_t a1, uint32_t sp, uint32_t limit)
{
    uint32_t x[32] = { 0 }, pc = entry, page = 0xFFFFFFFFu; const uint8_t *code = 0;
    x[1] = RV_RETURN; x[2] = sp; x[10] = a0; x[11] = a1; rv_fault = RV_OK;
#define FAIL(e) do { rv_fault = (e); rv_fault_pc = pc; return 0; } while (0)
    for (;;) {
        if (pc >= RV_TRAP && pc <= RV_RETURN) {
            if (pc == RV_RETURN) return x[10];
            x[10] = rv_trap((pc - RV_TRAP) >> 2, x + 10);
            if (rv_fault) FAIL(rv_fault);
            pc = x[1]; continue;
        }
        if (!limit--) FAIL(RV_E_LIMIT);
        if (pc & 3u) FAIL(RV_E_ADDR);
        if ((pc & ~0xFFFu) != page) { page = pc & ~0xFFFu; code = rv_ptr(page, 4096u); if (!code) FAIL(RV_E_ADDR); }
        const uint32_t i = *(const uint32_t *)(const void *)(code + (pc & 0xFFFu)), rd = i >> 7 & 31u, f3 = i >> 12 & 7u, a = x[i >> 15 & 31u], b = x[i >> 20 & 31u];
        const int32_t imm = (int32_t)i >> 20;
        uint32_t r = 0, next = pc + 4u; int wb = 1;
        switch (i & 127u) {
        case 0x37: r = i & 0xFFFFF000u; break;
        case 0x17: r = pc + (i & 0xFFFFF000u); break;
        case 0x6F: r = next; next = pc + (uint32_t)(((int32_t)(i & 0x80000000u) >> 11) | (int32_t)(i & 0xFF000u) | (int32_t)(i >> 9 & 0x800u) | (int32_t)(i >> 20 & 0x7FEu)); break;
        case 0x67: r = next; next = (a + (uint32_t)imm) & ~1u; break;
        case 0x63: {
            int t; wb = 0;
            switch (f3) { case 0: t = a == b; break; case 1: t = a != b; break; case 4: t = (int32_t)a < (int32_t)b; break; case 5: t = (int32_t)a >= (int32_t)b; break; case 6: t = a < b; break; case 7: t = a >= b; break; default: FAIL(RV_E_OP); }
            if (t) next = pc + (uint32_t)(((int32_t)(i & 0x80000000u) >> 19) | (int32_t)((i & 0x80u) << 4) | (int32_t)(i >> 20 & 0x7E0u) | (int32_t)(i >> 7 & 0x1Eu));
            break; }
        case 0x03: {
            const uint32_t at = a + (uint32_t)imm;
            if (IS_REG(at)) { if (f3 != 2u) FAIL(RV_E_ADDR); r = host_rd(at); break; }
            const uint8_t *p = rv_ptr(at, f3 == 2u ? 4u : (f3 & 3u) == 1u ? 2u : 1u); if (!p) FAIL(RV_E_ADDR);
            switch (f3) { case 0: r = (uint32_t)(int32_t)(int8_t)*p; break; case 1: r = (uint32_t)(int32_t)(int16_t)*(const u16a *)p; break; case 2: r = *(const u32a *)p; break; case 4: r = *p; break; case 5: r = *(const u16a *)p; break; default: FAIL(RV_E_OP); }
            break; }
        case 0x23: {
            const uint32_t at = a + (uint32_t)(((int32_t)i >> 25 << 5) | (int32_t)rd); wb = 0;
            if (IS_REG(at)) { if (f3 != 2u) FAIL(RV_E_ADDR); host_wr(at, b); break; }
            uint8_t *p = rv_ptr(at, f3 == 2u ? 4u : f3 == 1u ? 2u : 1u); if (!p) FAIL(RV_E_ADDR);
            if (f3 == 0u) *p = (uint8_t)b; else if (f3 == 1u) *(u16a *)p = (uint16_t)b; else if (f3 == 2u) *(u32a *)p = b; else FAIL(RV_E_OP);
            break; }
        case 0x13:
            switch (f3) {
            case 0: r = a + (uint32_t)imm; break; case 1: r = a << (imm & 31); break; case 2: r = (int32_t)a < imm; break; case 3: r = a < (uint32_t)imm; break;
            case 4: r = a ^ (uint32_t)imm; break; case 5: r = i >> 30 & 1u ? (uint32_t)((int32_t)a >> (imm & 31)) : a >> (imm & 31); break; case 6: r = a | (uint32_t)imm; break; default: r = a & (uint32_t)imm; break; }
            break;
        case 0x33:
            if (i >> 25 == 1u) switch (f3) {
                case 0: r = a * b; break;
                case 1: r = (uint32_t)((int64_t)(int32_t)a * (int32_t)b >> 32); break;
                case 2: r = (uint32_t)((int64_t)(int32_t)a * (int64_t)(uint64_t)b >> 32); break;
                case 3: r = (uint32_t)((uint64_t)a * b >> 32); break;
                case 4: r = !b ? 0xFFFFFFFFu : a == 0x80000000u && b == 0xFFFFFFFFu ? a : (uint32_t)((int32_t)a / (int32_t)b); break;
                case 5: r = !b ? 0xFFFFFFFFu : a / b; break;
                case 6: r = !b ? a : a == 0x80000000u && b == 0xFFFFFFFFu ? 0u : (uint32_t)((int32_t)a % (int32_t)b); break;
                default: r = !b ? a : a % b; break; }
            else switch (f3) {
                case 0: r = i >> 30 & 1u ? a - b : a + b; break; case 1: r = a << (b & 31u); break; case 2: r = (int32_t)a < (int32_t)b; break; case 3: r = a < b; break;
                case 4: r = a ^ b; break; case 5: r = i >> 30 & 1u ? (uint32_t)((int32_t)a >> (b & 31u)) : a >> (b & 31u); break; case 6: r = a | b; break; default: r = a & b; break; }
            break;
        case 0x0F: wb = 0; break;                                      /* fence: one thread, one memory */
        case 0x73:                                                     /* the cycle and instruction counters; any other system instruction is a fault */
            if (f3 == 2u && !(i >> 15 & 31u) && ((i >> 20 & 0xF7Fu) == 0xC00u || (i >> 20 & 0xF7Fu) == 0xC02u || (i >> 20 & 0xF7Fu) == 0xB00u || (i >> 20 & 0xF7Fu) == 0xB02u)) { r = (i >> 27 & 1u) ? 0u : host_rd(0x8000000Cu); break; }
            FAIL(RV_E_OP);
        default: FAIL(RV_E_OP);
        }
        if (wb && rd) x[rd] = r;
        pc = next;
    }
}
