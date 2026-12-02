/* Mera WP-20 cycle-model link (tools/mp3v2/cycle_model.py): tools/mp3_v2_measure/link.ld plus the cold image. .cold_text stands for Player 2's code in PSRAM (fetched
 * through the I$, line fill about 253 cycles) and .cold_data for the uncached PSRAM data window; rvprof is told both ranges (--cold-text, --cold-data). The cold text
 * keeps the firmware's alignment rule (32 B). */
ENTRY(_start)
SECTIONS {
	. = 0;
	.text : { *(.text._start) *(SORT_BY_NAME(.text.mp3v2_hot.*)) *(.text .text.*) }
	.rodata : { *(.rodata .rodata.* .srodata .srodata.*) }
	.data : { *(.data .data.* .sdata .sdata.*) }
	__bss_start = .;
	.bss : { *(.bss .bss.* .sbss .sbss.* COMMON) }
	. = ALIGN(16);
	__bss_end = .;
	. = 0x00800000;
	.cold_text : { _cold_text_lo = .; *(.cold_text .cold_text.*) . = ALIGN(32); _cold_text_hi = .; }
	. = 0x00900000;
	.cold_data : { _cold_data_lo = .; *(.cold_data .cold_data.*) . = ALIGN(4); _cold_data_hi = .; }
	. = 0x00D00000;
	_stack_top = .;
}
