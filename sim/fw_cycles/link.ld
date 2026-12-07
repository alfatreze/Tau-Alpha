/* B-1213 cycle benchmark: everything in the 256 KB BRAM (the simulated tau_soc RAM); .text first so the I$ test code sits in BRAM like Mera's hot text. The dispatcher (.text.dispatch)
 * sits at I$ set offset 0xF80 (sets 124..127), where no kernel goes (bench.S BEGIN), so the code between kernel calls never evicts a kernel line. */
MEMORY { ram : ORIGIN = 0x00000000, LENGTH = 0x00040000 }
ENTRY(_start)
SECTIONS {
	.text : { KEEP(*(.text._start)) *(.text .text.[!d]*) } > ram
	.rodata : { *(.rodata .rodata.*) *(.srodata .srodata.*) } > ram
	.data : { *(.data .data.*) *(.sdata .sdata.*) } > ram
	.bss : { . = ALIGN(4096); __bss_start = .; *(.bss .bss.*) *(.sbss .sbss.*) *(COMMON) . = ALIGN(32); __bss_end = .; } > ram
	.dispatch 0x3EF80 : { *(.text.dispatch) } > ram
	_stack_top = ORIGIN(ram) + LENGTH(ram);
}
