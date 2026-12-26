/* Player 2 link map (192 KB RAM link only: Player 2 requires the 192 KB bitstream, spec section 13).
 * ROM and RAM are the same on-chip memory at 0x0. MMIO is at 0x8000_0000 and is reached through volatile pointers (platform/mmio.h).
 * Layout, low to high:  .text .rodata .data .bss | free | tag landing zone | compressed-data ring (APF DMA target) | stack
 * The ring and the tag zone are carved out explicitly (they are DMA targets: an overlap would corrupt audio, not fail cleanly). */
MEMORY {
	ram   : ORIGIN = 0x00000000, LENGTH = 0x00030000
	/* Cold image (spec P5): read-only data in the PSRAM window at 8 MiB (loaded at boot from tau-cold.bin, data slot 6), code executed from the same PSRAM through the instruction alias
	 * (PSRAM byte offset = address - 0x2400_0000). One 1 MiB region carries both, data first, at the addresses of the bitstream's instruction fetch. */
	pcold : ORIGIN = 0xA4800000, LENGTH = 0x00100000
	pcode : ORIGIN = 0x24800000, LENGTH = 0x00100000
	/* Mutable meter state that does not fit on-chip (Layered Wave's history ring), in free PSRAM between the PRST copy (0xA4540000) and the tempo staging (0xA4600000); never initialised by the image, proven at first use (meter_layered_wave.c). */
	psram_state : ORIGIN = 0xA4560000, LENGTH = 0x00002000
}
ENTRY(_start)
_stack_size = 0x1400;      /* 5 KB (was 6; the measured peaks are 0.9 to 1.1 KB and platform_stack_peak() keeps checking, so this still leaves 4x); the shipped measurement of the worst peak is 1,672 B (B-230) and platform_stack_peak() keeps checking */
_ring_size  = 0x6000;      /* 24 KB compressed-data ring (spec section 12.1: protected) */
_tag_size   = 0x1000;      /* 4 KB ID3 / tag landing zone */
_min_free   = 1024;
SECTIONS {
	/* Cold objects are chosen here by file name (build.sh compiles every source to its own .o). These statements come FIRST so the generic .text/.rodata rules below do not take them. */
	.cold_data : {
		_cold_start = .;
		*/nowplaying.o(.rodata .rodata.* .srodata .srodata.*)
		*/browser_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/meters.o(.rodata .rodata.* .srodata .srodata.*)
		*/meters_settings.o(.rodata .rodata.* .srodata .srodata.*)
		*/meter_waterfall_grid.o(.rodata .rodata.* .srodata .srodata.*)
		*/meterlist_thumb.o(.rodata .rodata.* .srodata .srodata.*)
		*/meterlist_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/grid_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/meter_winamp_bars.o(.rodata .rodata.* .srodata .srodata.*)
		*/meter_winamp_scope.o(.rodata .rodata.* .srodata .srodata.*)
		*/meter_vu_master.o(.rodata .rodata.* .srodata .srodata.*)
		*/meter_chladni.o(.rodata .rodata.* .srodata .srodata.*)
		*/meter_layered_wave.o(.rodata .rodata.* .srodata .srodata.*)
		*/fullscreen_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/configure_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/xfade.o(.rodata .rodata.* .srodata .srodata.*)
		*/settings_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/info_counters.o(.rodata .rodata.* .srodata .srodata.*)
		*/counters_refresh.o(.rodata .rodata.* .srodata .srodata.*)
		*/meters_cost.o(.rodata .rodata.* .srodata .srodata.*)
		*/info_page.o(.rodata .rodata.* .srodata .srodata.*)
		*/report_page.o(.rodata .rodata.* .srodata .srodata.*)
		*/check_page.o(.rodata .rodata.* .srodata .srodata.*)
		*/blit_check.o(.rodata .rodata.* .srodata .srodata.*)
		*/font.o(.rodata .rodata.* .srodata .srodata.*)
		*/cjk.o(.rodata .rodata.* .srodata .srodata.*)
		*/lang.o(.rodata .rodata.* .srodata .srodata.*)
		*/font_data.o(.rodata .rodata.* .srodata .srodata.*)
		*/icon.o(.rodata .rodata.* .srodata .srodata.*)
		*/icon_data.o(.rodata .rodata.* .srodata .srodata.*)
		*/report_record.o(.rodata .rodata.* .srodata .srodata.*)
		*/art.o(.rodata .rodata.* .srodata .srodata.*)
		*/browser.o(.rodata .rodata.* .srodata .srodata.*)
		*/settings.o(.rodata .rodata.* .srodata .srodata.*)
		*/library.o(.rodata .rodata.* .srodata .srodata.*)
		*/halcyon.o(.rodata .rodata.* .srodata .srodata.*)
		*/halcyon_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/controls_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/chapters_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/themeedit_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/help_view.o(.rodata .rodata.* .srodata .srodata.*)
		*/about_page.o(.rodata .rodata.* .srodata .srodata.*)
		*/assets.o(.rodata .rodata.* .srodata .srodata.*)
		*/theme_file.o(.rodata .rodata.* .srodata .srodata.*)
		*/theme.o(.rodata .rodata.* .srodata .srodata.*)
		*(.cold_data .cold_data.*)
		. = ALIGN(4);
		_cold_end = .;
	} > pcold
	.cold_text ORIGIN(pcode) + ALIGN(SIZEOF(.cold_data), 32) : AT(ORIGIN(pcode) + ALIGN(SIZEOF(.cold_data), 32)) {
		_cold_text_start = .;
		*/nowplaying.o(.text .text.*)
		*/browser_view.o(.text .text.*)
		*/meters.o(.text .text.*)
		*/meters_settings.o(.text .text.*)
		*/meter_waterfall_grid.o(.text .text.*)
		*/meterlist_thumb.o(.text .text.*)
		*/meterlist_view.o(.text .text.*)
		*/grid_view.o(.text .text.*)
		*/meter_winamp_bars.o(.text .text.*)
		*/meter_winamp_scope.o(.text .text.*)
		*/meter_vu_master.o(.text .text.*)
		*/meter_chladni.o(.text .text.*)
		*/meter_layered_wave.o(.text .text.*)
		*/fullscreen_view.o(.text .text.*)
		*/configure_view.o(.text .text.*)
		*/xfade.o(.text .text.*)
		*/settings_view.o(.text .text.*)
		*/info_counters.o(.text .text.*)
		*/counters_refresh.o(.text .text.*)
		*/meters_cost.o(.text .text.*)
		*/info_page.o(.text .text.*)
		*/report_page.o(.text .text.*)
		*/check_page.o(.text .text.*)
		*/sdram_soak.o(.text .text.*)
		*/blit_check.o(.text .text.*)
		*/font.o(.text .text.*)
		*/cjk.o(.text .text.*)
		*/lang.o(.text .text.*)
		*/icon.o(.text .text.*)
		*/report_record.o(.text .text.*)
		*/art.o(.text .text.*)
		*/browser.o(.text .text.*)
		*/settings.o(.text .text.*)
		*/library.o(.text .text.*)
		*/halcyon.o(.text .text.*)
		*/halcyon_view.o(.text .text.*)
		*/controls_view.o(.text .text.*)
		*/chapters_view.o(.text .text.*)
		*/themeedit_view.o(.text .text.*)
		*/help_view.o(.text .text.*)
		*/about_page.o(.text .text.*)
		*/assets.o(.text .text.*)
		*/theme_file.o(.text .text.*)
		*(.cold_text .cold_text.*)
		. = ALIGN(4);
		_cold_text_end = .;
	} > pcode
	_cold_img_size = ALIGN(SIZEOF(.cold_data), 32) + SIZEOF(.cold_text);
	ASSERT(_cold_img_size <= 0x100000, "the cold image does not fit its 1 MiB region")
	.psram_state (NOLOAD) : { __psram_state_start = .; *(.psram_state .psram_state.*) . = ALIGN(4); __psram_state_end = .; } > psram_state
	/* .text.mp3v2_hot.*: the MP3 decoder's hot loops (fw2/decode/mp3v2/spectrum.h MP3V2_HOT), sorted by key so each loop is one contiguous run in the I$ */
	.text   : { KEEP(*(.text._start)) *(SORT_BY_NAME(.text.mp3v2_hot.*)) *(.text .text.*) } > ram
	.rodata : { _rodata_start = .; *(.rodata .rodata.*) *(.srodata .srodata.*) _rodata_end = .; } > ram
	.data   : { *(.data .data.*) *(.sdata .sdata.*) } > ram
	.bss    : { __bss_start = .; *(.bss .bss.*) *(.sbss .sbss.*) *(COMMON) __bss_end = .; } > ram
	. = ALIGN(16);
	_image_end  = .;
	_stack_top  = ORIGIN(ram) + LENGTH(ram);
	_ring_start = _stack_top - _stack_size - _ring_size;
	_tag_start  = _ring_start - _tag_size;
	/* PACKS build (--defsym=_packs=1): the 4 KB scratch of the loadable meters sits just under the tag zone at a fixed address (the pack ABI, fw2/cores/meter_pack_core.h MTR_PACK_SCRATCH_ORG); the heap gap shrinks by it. */
	_pack_scratch = _tag_start - 0x1000;
	_heap_limit = DEFINED(_packs) ? _pack_scratch : _tag_start;
	ASSERT(!DEFINED(_packs) || _pack_scratch == 0x26C00, "the pack scratch address moved: MTR_PACK_SCRATCH_ORG in fw2/cores/meter_pack_core.h must follow")
	ASSERT(_image_end + _min_free <= _heap_limit, "Player 2 image collides with the reserved DMA buffers (or leaves less than _min_free)")
}
