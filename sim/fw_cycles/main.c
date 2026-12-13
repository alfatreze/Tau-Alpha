// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* B-1213: runs the bench.S kernels on the real VexRiscv inside tau_soc (sim/tb_cycles_soc.v) and prints "CYC <name> <cycles> <ops>" for the second call of each (the first warms
 * the caches). The ops column is the kernel's operation count (256, or 512/2048 instructions for the I$ kernels); sim/run_soc_cycles.py derives the per-operation costs. */
#include <stdint.h>
#define REG(a) (*(volatile uint32_t *)(a))
static void putc_(char c) { REG(0x80000000u) = (uint32_t)(uint8_t)c; }
static void puts_(const char *s) { while (*s) putc_(*s++); }
static void num_(uint32_t v) { char t[12]; int n = 0; do { t[n++] = (char)('0' + v % 10u); v /= 10u; } while (v); while (n) putc_(t[--n]); }
typedef uint32_t (*kfn)(uint32_t);
extern void call3(kfn f, uint32_t arg, uint32_t *out);
#define K(n) extern uint32_t n(uint32_t);
K(k_empty) K(k_alu) K(k_alu2) K(k_alu3) K(k_loop) K(k_ld_hit) K(k_ld_miss) K(k_ld_use) K(k_ld_nouse) K(k_ldb_hit) K(k_st_b2b) K(k_st_same) K(k_st_alu) K(k_st_alu2) K(k_st_ld) K(k_st_ld_line) K(k_st_ucld) K(k_st_ld_diff) K(k_st_alu_ld) K(k_st_alu2_ld) K(k_ld_seq)
K(k_st_miss) K(k_stb_b2b) K(k_mmio_ld) K(k_mmio_ld_use) K(k_mmio_st) K(k_mmio_st_alu) K(k_mmio_st_alu2) K(k_mmio_stld) K(k_uc_lb) K(k_uc_lh) K(k_uc_lw) K(k_uc_lw_use) K(k_uc_lw_alu)
K(k_uc_sw) K(k_uc_sw_same) K(k_mul_dep) K(k_mul_indep) K(k_mul_pair0) K(k_mul_pair1) K(k_mul_pair2) K(k_mulh_pair1) K(k_i_hit) K(k_i_miss) K(k_rdcycle) K(k_rdinstret) K(k_stage_lap) K(k_instret_check)
static uint8_t arrA[8192] __attribute__((aligned(4096)));      /* D$ miss / uncached-alias source */
static uint8_t arrB[8192] __attribute__((aligned(4096)));      /* store targets */
static void run(const char *name, kfn f, uint32_t arg, uint32_t ops)
{
    uint32_t o[3]; call3(f, arg, o);                         /* o[0] warms the caches; o[1], o[2] are measured */
    uint32_t c0 = o[0], c = o[1], c2 = o[2];
    puts_("CYC "); puts_(name); putc_(' '); num_(c); putc_(' '); num_(ops); putc_(' '); num_(c0); putc_(' '); num_(c2); putc_('\n');
}
#define R(n, arg, ops) run(#n, n, (uint32_t)(arg), ops)
int main(void)
{
    const uint32_t A = (uint32_t)(uintptr_t)arrA, B = (uint32_t)(uintptr_t)arrB, UA = 0xC0000000u + A, UB = 0xC0000000u + B, MM = 0x80000000u;
    for (uint32_t i = 0; i < sizeof arrA; i++) arrA[i] = (uint8_t)i;
    R(k_empty, 0, 0); R(k_alu, 0, 256); R(k_alu2, 0, 256); R(k_alu3, 0, 256); R(k_loop, 0, 256);
    R(k_ld_hit, A, 256); R(k_ld_miss, A, 256); R(k_ld_use, A, 256); R(k_ld_nouse, A, 256); R(k_ldb_hit, A, 256); R(k_ld_seq, A, 256);
    R(k_st_b2b, B, 256); R(k_st_same, B, 256); R(k_st_alu, B, 256); R(k_st_alu2, B, 256); R(k_st_ld, B, 256); R(k_st_ld_line, B, 256); R(k_st_ucld, B, 256); R(k_st_ld_diff, B, 256); R(k_st_alu_ld, B, 256); R(k_st_alu2_ld, B, 192); R(k_st_miss, B + 4096, 256); R(k_stb_b2b, B, 256);
    R(k_mmio_ld, MM, 256); R(k_mmio_ld_use, MM, 256); R(k_mmio_st, MM, 256); R(k_mmio_st_alu, MM, 256); R(k_mmio_st_alu2, MM, 256); R(k_mmio_stld, MM, 256);
    R(k_uc_lb, UA, 256); R(k_uc_lh, UA, 256); R(k_uc_lw, UA, 256); R(k_uc_lw_use, UA, 256); R(k_uc_lw_alu, UA, 256); R(k_uc_sw, UB, 256); R(k_uc_sw_same, UB, 256);
    R(k_mul_dep, 0, 256); R(k_mul_indep, 0, 256); R(k_mul_pair0, 0, 256); R(k_mul_pair1, 0, 256); R(k_mul_pair2, 0, 256); R(k_mulh_pair1, 0, 256);
    R(k_i_hit, 0, 512); R(k_i_miss, 0, 2048);
    R(k_rdcycle, 0, 256); R(k_rdinstret, 0, 256); R(k_stage_lap, B, 64); R(k_instret_check, 0, 256);      /* B-1219 */
    puts_("CYC DONE\n");
    for (;;) { }
}
