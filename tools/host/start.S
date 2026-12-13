/* SPDX-License-Identifier: Apache-2.0 */
/* Copyright 2026 alfatreze */
/* Entry code for the host RISC-V test programs run by tools/rv32sim.py.
 * Contract: set the stack pointer to _stack_top, clear [__bss_start, _end), call main(0, 0), then write main's return
 * value to the simulator's exit register (0xF0000004) and park. */
    .section .text.start, "ax"
    .globl _start
    .option push
    .option norelax
_start:
    la      sp, _stack_top
    la      t0, __bss_start
    la      t1, _end
1:  bgeu    t0, t1, 2f
    sw      zero, 0(t0)
    addi    t0, t0, 4
    j       1b
2:  li      a0, 0
    li      a1, 0
    call    main
    li      t0, 0xF0000004
    sw      a0, 0(t0)
3:  j       3b
    .option pop
