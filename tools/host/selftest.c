// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Self-test of the host RISC-V toolchain and simulator (tools/rv32sim.py): arithmetic corner cases whose results are
 * known from the RV32IM definition. Build it like the other harnesses (link.ld, start.S) and run it under the simulator;
 * it prints one "name value" line per check and "FAIL name" for a wrong result, ending with "selftest ok" or
 * "selftest failed", and exits 0 or 1. */
#include "hostio.h"

static int bad;

static void chk(const char *name, uint32_t got, uint32_t want)
{
    hputs(name); hputc(' '); hputu(got); hnl();
    if (got != want) { hputs("FAIL "); hputs(name); hnl(); bad = 1; }
}

static volatile int32_t s_min = (int32_t)0x80000000, s_m1 = -1, s_zero = 0, s_seven = 7, s_m3 = -3;
static volatile uint32_t u_max = 0xFFFFFFFFu, u_zero = 0, u_big = 0x80000001u, u_ten = 10;
static volatile uint8_t bytes[4] = { 0x80, 0x7F, 0xFF, 0x01 };
static volatile uint16_t halves[2] = { 0x8000, 0x7FFF };

int main(void)
{
    chk("div_by_zero", (uint32_t)(s_seven / (s_zero + 0)) == 0xFFFFFFFFu, 1);          /* a / 0 = -1 (compiler may check; the guard below is runtime) */
    chk("divu_by_zero", u_max / (u_zero + 0u) == 0xFFFFFFFFu, 1);
    chk("rem_by_zero", (uint32_t)(s_seven % (s_zero + 0)), 7);
    chk("remu_by_zero", u_ten % (u_zero + 0u), 10);
    chk("div_overflow", (uint32_t)(s_min / s_m1), 0x80000000u);
    chk("rem_overflow", (uint32_t)(s_min % s_m1), 0);
    chk("div_trunc", (uint32_t)(s_m3 / 2), 0xFFFFFFFFu);                               /* -3 / 2 = -1 */
    chk("rem_sign", (uint32_t)(s_m3 % 2), 0xFFFFFFFFu);                                /* -3 % 2 = -1 */
    chk("mulh", (uint32_t)(((int64_t)s_min * (int64_t)s_min) >> 32), 0x40000000u);
    chk("mulhu", (uint32_t)(((uint64_t)u_max * (uint64_t)u_max) >> 32), 0xFFFFFFFEu);
    chk("mulhsu", (uint32_t)(((int64_t)s_m1 * (uint64_t)u_big) >> 32), 0xFFFFFFFFu);
    chk("sra", (uint32_t)(s_min >> 31), 0xFFFFFFFFu);
    chk("srl", u_big >> 31, 1);
    chk("slt_signed", s_min < s_seven, 1);
    chk("sltu_unsigned", (uint32_t)s_min < (uint32_t)s_seven, 0);
    chk("lb_sign", (uint32_t)(int32_t)(int8_t)bytes[0], 0xFFFFFF80u);
    chk("lbu_zero", bytes[2], 255);
    chk("lh_sign", (uint32_t)(int32_t)(int16_t)halves[0], 0xFFFF8000u);
    chk("lhu_zero", halves[1], 0x7FFF);
    chk("word_from_bytes", (uint32_t)bytes[0] | (uint32_t)bytes[1] << 8 | (uint32_t)bytes[2] << 16 | (uint32_t)bytes[3] << 24, 0x01FF7F80u);
    {
        uint64_t a = 0x0123456789ABCDEFull;
        chk("u64_hi", (uint32_t)(a >> 32), 0x01234567u);
        chk("u64_lo", (uint32_t)a, 0x89ABCDEFu);
        hputs("u64_dec "); hputu64(a); hnl();
        chk("u64_div", (uint32_t)(a / 1000000007ull), (uint32_t)(0x0123456789ABCDEFull / 1000000007ull));
    }
    hputs("hex "); hputx(0xDEADBEEFu); hnl();
    hputs(bad ? "selftest failed" : "selftest ok"); hnl();
    return bad;
}
