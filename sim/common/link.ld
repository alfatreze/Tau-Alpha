/* Link script for C programs that need a small libc-style runtime (sim/common/sysio.c) on the RV32IM host simulator
 * tools/rv32sim.py. Contract: image from 0x1000 (text, rodata, data, bss), a heap that grows up from _end and
 * a 1 MiB stack that ends at 0x00F00000; the heap may not pass _heap_limit. Symbols used by start.S and sysio.c:
 * _stack_top, __bss_start, _end, _heap_limit. */
OUTPUT_ARCH(riscv)
ENTRY(_start)

MEMORY
{
    RAM (rwx) : ORIGIN = 0x00001000, LENGTH = 0x00DFF000
    STK (rw)  : ORIGIN = 0x00E00000, LENGTH = 0x00100000
}

SECTIONS
{
    .text : {
        *(.text.start)
        *(.text .text.*)
    } > RAM

    .rodata : ALIGN(4) { *(.rodata .rodata.* .srodata .srodata.*) } > RAM
    .data   : ALIGN(4) { *(.data .data.* .sdata .sdata.*) } > RAM

    .bss (NOLOAD) : ALIGN(4) {
        __bss_start = .;
        *(.sbss .sbss.* .bss .bss.* COMMON)
        . = ALIGN(16);
        _end = .;
    } > RAM

    _heap_limit = ORIGIN(RAM) + LENGTH(RAM);

    .stack (NOLOAD) : {
        . += LENGTH(STK);
        _stack_top = .;
    } > STK

    /DISCARD/ : { *(.comment) *(.riscv.attributes) *(.eh_frame) }
}
