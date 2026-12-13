/* SPDX-License-Identifier: Apache-2.0 */
/* Copyright 2026 alfatreze */
/* B-1213: cycle-counted kernels. Each k_* takes a0 = argument pointer (copied to a1), runs N operations between two rdcycle reads and returns the cycle delta in a0.
 * call3 (below) calls each three times back to back; the report uses the second call (the first warms the caches). */
	.text
	.macro BEGIN name, sz
	.balign 4096                      /* every kernel starts a 4 KB page: its I$ sets (0..95 at most; sz is the size in bytes) never include the dispatcher's sets 124..127 (.text.dispatch at 0x3EF80), so run() between calls cannot evict kernel lines */
	.globl \name
\name:
	mv a1, a0
	rdcycle t0
	.endm
	.macro END
	rdcycle t1
	sub a0, t1, t0
	ret
	.endm

	BEGIN k_empty, 64
	END
	BEGIN k_alu, 1088
	.rept 256
	addi t2,t2,1
	.endr
	END
	BEGIN k_alu2, 2112
	.rept 256
	addi t2,t2,1
	addi a1,a1,0
	.endr
	END
	BEGIN k_alu3, 3136
	.rept 256
	addi t2,t2,1
	addi a1,a1,0
	addi t3,t3,1
	.endr
	END
	BEGIN k_loop, 64
	li t3,256
1:	addi t3,t3,-1
	bnez t3,1b
	END

	/* data loads */
	BEGIN k_ld_hit, 2112
	.rept 256
	lw t2,0(a1)
	addi a1,a1,0
	.endr
	END
	BEGIN k_ld_miss, 2112
	.rept 256
	lw t2,0(a1)
	addi a1,a1,32
	.endr
	END
	BEGIN k_ld_use, 2112
	.rept 256
	lw t2,0(a1)
	add t3,t2,t2
	.endr
	END
	BEGIN k_ld_nouse, 2112
	.rept 256
	lw t2,0(a1)
	add t3,t4,t4
	.endr
	END
	BEGIN k_ldb_hit, 2112
	.rept 256
	lb t2,0(a1)
	addi a1,a1,1
	.endr
	END

	/* stores, cached region */
	BEGIN k_st_b2b, 1088
	.set o,0
	.rept 256
	sw t2,o(a1)
	.set o,o+4
	.endr
	END
	BEGIN k_st_same, 1088
	.rept 256
	sw t2,0(a1)
	.endr
	END
	BEGIN k_st_alu, 2112
	.set o,0
	.rept 256
	sw t2,o(a1)
	addi t3,t3,1
	.set o,o+4
	.endr
	END
	BEGIN k_st_alu2, 3136
	.set o,0
	.rept 256
	sw t2,o(a1)
	addi t3,t3,1
	addi t3,t3,1
	.set o,o+4
	.endr
	END
	BEGIN k_st_ld, 2112
	.set o,0
	.rept 256
	sw t2,o(a1)
	lw t3,o(a1)
	.set o,o+4
	.endr
	END
	BEGIN k_st_ld_diff, 2112
	.set o,0
	.rept 256
	sw t2,o(a1)
	lw t3,o+1024(a1)
	.set o,o+4
	.endr
	END
	BEGIN k_st_alu_ld, 3136
	.set o,0
	.rept 256
	sw t2,o(a1)
	addi t4,t4,1
	lw t3,o(a1)
	.set o,o+4
	.endr
	END
	BEGIN k_st_alu2_ld, 3136
	.set o,0
	.rept 192
	sw t2,o(a1)
	addi t4,t4,1
	addi t4,t4,1
	lw t3,o(a1)
	.set o,o+4
	.endr
	END
	BEGIN k_st_ld_line, 2112
	.set o,0
	.rept 256
	sw t2,o(a1)
	lw t3,o+4(a1)
	.set o,o+4
	.endr
	END
	BEGIN k_st_ucld, 2112
	lui t5,0xC0000
	add t5,t5,a1
	.set o,0
	.rept 256
	sw t2,o(a1)
	lw t3,o+1024(t5)
	.set o,o+4
	.endr
	END
	BEGIN k_ld_seq, 1088
	.set o,0
	.rept 256
	lw t3,o(a1)
	.set o,o+4
	.endr
	END
	BEGIN k_st_miss, 2112
	.rept 256
	sw t2,0(a1)
	addi a1,a1,32
	.endr
	END
	BEGIN k_stb_b2b, 1088
	.set o,0
	.rept 256
	sb t2,o(a1)
	.set o,o+1
	.endr
	END

	/* MMIO (a0 = 0x80000000) */
	BEGIN k_mmio_ld, 1088
	.rept 256
	lw t2,12(a1)
	.endr
	END
	BEGIN k_mmio_ld_use, 2112
	.rept 256
	lw t2,12(a1)
	add t3,t2,t2
	.endr
	END
	BEGIN k_mmio_st, 1088
	.rept 256
	sw t2,0xD0(a1)
	.endr
	END
	BEGIN k_mmio_st_alu, 2112
	.rept 256
	sw t2,0xD0(a1)
	addi t3,t3,1
	.endr
	END
	BEGIN k_mmio_st_alu2, 3136
	.rept 256
	sw t2,0xD0(a1)
	addi t3,t3,1
	addi t3,t3,1
	.endr
	END
	BEGIN k_mmio_stld, 2112
	.rept 256
	sw t2,0xD0(a1)
	lw t3,12(a1)
	.endr
	END

	/* uncached RAM alias (a0 = 0xC0000000 + address) */
	BEGIN k_uc_lb, 2112
	.rept 256
	lbu t2,0(a1)
	addi a1,a1,1
	.endr
	END
	BEGIN k_uc_lh, 2112
	.rept 256
	lhu t2,0(a1)
	addi a1,a1,2
	.endr
	END
	BEGIN k_uc_lw, 2112
	.rept 256
	lw t2,0(a1)
	addi a1,a1,4
	.endr
	END
	BEGIN k_uc_lw_use, 3136
	.rept 256
	lw t2,0(a1)
	add t3,t2,t2
	addi a1,a1,4
	.endr
	END
	BEGIN k_uc_lw_alu, 3136
	.rept 256
	lw t2,0(a1)
	addi a1,a1,4
	addi t3,t3,1
	.endr
	END
	BEGIN k_uc_sw, 2112
	.rept 256
	sw t2,0(a1)
	addi a1,a1,4
	.endr
	END
	BEGIN k_uc_sw_same, 1088
	.rept 256
	sw t2,0(a1)
	.endr
	END

	/* multiply */
	BEGIN k_mul_dep, 1088
	.rept 256
	mul t2,t2,t3
	.endr
	END
	BEGIN k_mul_indep, 1088
	.rept 256
	mul t2,t3,t4
	.endr
	END
	BEGIN k_mul_pair0, 2112
	.rept 256
	mul t2,t3,t4
	add t5,t6,t6
	.endr
	END
	BEGIN k_mul_pair1, 2112
	.rept 256
	mul t2,t3,t4
	add t5,t2,t2
	.endr
	END
	BEGIN k_mul_pair2, 3136
	.rept 256
	mul t2,t3,t4
	add t5,t6,t6
	add t5,t2,t2
	.endr
	END
	BEGIN k_mulh_pair1, 2112
	.rept 256
	mulh t2,t3,t4
	add t5,t2,t2
	.endr
	END

	/* instruction cache: 512 addi (2 KB, fits) and 2048 addi (8 KB, thrashes a 4 KB direct-mapped I$) */
	BEGIN k_i_hit, 2112
	.rept 512
	addi t2,t2,1
	.endr
	END
	BEGIN k_i_miss, 0
	.rept 2048
	addi t2,t2,1
	.endr
	END

	/* B-1219: the counter CSRs the Mera stage counters use (fw2/decode/mp3v2/mera_stages.h): the cost of one rdcycle / rdinstret, of one stage lap (rdcycle, then add the
	 * cycles since the previous mark to a cached word: the MERA_LAP macro as compiled), and a functional check that minstret counts retired instructions (k_instret_check
	 * returns an INSTRUCTION count, not cycles: rdinstret around 256 addi) */
	BEGIN k_rdcycle, 1088
	.rept 256
	rdcycle t3
	.endr
	END
	BEGIN k_rdinstret, 1088
	.rept 256
	rdinstret t3
	.endr
	END
	BEGIN k_stage_lap, 1600
	mv t2, t0
	.rept 64
	rdcycle t3
	lw t4,0(a1)
	sub t5,t3,t2
	add t4,t4,t5
	sw t4,0(a1)
	mv t2,t3
	.endr
	END
	.balign 4096
	.globl k_instret_check
k_instret_check:
	rdinstret t0
	.rept 256
	addi t2,t2,1
	.endr
	rdinstret t1
	sub a0, t1, t0
	ret

	/* call3(fn, arg, out): the dispatcher lives at 0x3EF80 (link.ld), I$ sets 124..127, where no kernel goes. Calls fn(arg) three times back to back: out[0] warm-up, out[1], out[2]. */
	.section .text.dispatch,"ax"
	.globl call3
call3:
	addi sp,sp,-16
	sw ra,12(sp)
	sw s0,8(sp)
	sw s1,4(sp)
	sw a2,0(sp)
	mv s0,a0
	mv s1,a1
	mv a0,s1
	jalr s0
	lw t6,0(sp)
	sw a0,0(t6)
	mv a0,s1
	jalr s0
	lw t6,0(sp)
	sw a0,4(t6)
	mv a0,s1
	jalr s0
	lw t6,0(sp)
	sw a0,8(t6)
	lw ra,12(sp)
	lw s0,8(sp)
	lw s1,4(sp)
	addi sp,sp,16
	ret
	.rept 24
	nop                                /* the CPU fetches a few words past the last ret before the jump resolves: they must be defined in the simulated RAM, not X */
	.endr
