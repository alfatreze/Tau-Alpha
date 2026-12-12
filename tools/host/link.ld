/* Link script for the host RISC-V test programs run by tools/rv32sim.py.
 * Contract: one RWX image from 0x1000 up to 0x300000 (code, rodata, data, bss in that order; entry _start in start.S),
 * which leaves 0x300000.. free for the tests' own regions (pack scratch at 0x300000, pack slots from 0x400000).
 * The stack is a separate 1 MiB block ending at 0x00F00000 (_stack_top), inside the simulator's 16 MiB RAM.
 * Symbols start.S relies on: _stack_top, __bss_start, _end. */
OUTPUT_ARCH(riscv)
ENTRY(_start)

MEMORY
{
    IMAGE (rwx) : ORIGIN = 0x00001000, LENGTH = 0x002FF000
    STACK (rw)  : ORIGIN = 0x00E00000, LENGTH = 0x00100000
}

SECTIONS
{
    .text : {
        *(.text.start)
        *(.text .text.*)
    } > IMAGE

    .rodata : ALIGN(4) {
        *(.rodata .rodata.* .srodata .srodata.*)
    } > IMAGE

    .data : ALIGN(4) {
        *(.data .data.* .sdata .sdata.*)
    } > IMAGE

    .bss (NOLOAD) : ALIGN(4) {
        __bss_start = .;
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(4);
        _end = .;
    } > IMAGE

    .stack (NOLOAD) : {
        . += LENGTH(STACK);
        _stack_top = .;
    } > STACK

    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.eh_frame) }
}
