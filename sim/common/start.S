/* SPDX-License-Identifier: Apache-2.0 */
/* Copyright 2026 alfatreze */
/* Entry code for C programs linked with sim/common/link.ld and run on tools/rv32sim.py.
 * Contract: stack pointer = _stack_top, clear [__bss_start, _end), call main(0, 0), pass its result to exit()
 * (the weak default writes it to the simulator's exit register at 0xF0000004 and parks). */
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
    call    exit
3:  j       3b

    .weak   exit
exit:
    li      t0, 0xF0000004
    sw      a0, 0(t0)
4:  j       4b
    .option pop
