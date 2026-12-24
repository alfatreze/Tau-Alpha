// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Every symbol of the firmware's link script (fw2/platform/link.ld) that C code uses, declared once. Only the ADDRESS of each is meaningful (`(uint32_t)(uintptr_t)&_tag_start`);
 * never read or write the object itself. A meter built as a pack links against its own script (the pack ABI, fw2/cores/meter_pack_core.h) and declares its symbols itself. */
#ifndef P2_LINKER_SYMS_H
#define P2_LINKER_SYMS_H
#include <stdint.h>
extern char _image_end;                         /* end of the hot image in on-chip RAM: the heap starts here */
extern char _stack_top, _stack_size;            /* top of on-chip RAM and the stack's size (the address IS the size) */
extern char _ring_start;                        /* the audio ring's buffer (on-chip, below the stack) */
extern char _tag_start;                         /* the 4 KB tag zone (below the ring): the target of every card read into on-chip RAM */
extern char _cold_start, _cold_end;             /* the cold image's load range (PSRAM, fw2/stream/cold.c) */
extern char _rodata_start, _rodata_end;         /* the constants in BRAM; with the cold range, where built-in strings live (ui/lang.c) */
extern char _cold_img_size;                     /* the cold image's size in bytes (the address IS the size) */
extern uint32_t __psram_state_start[], __psram_state_end[];   /* the PSRAM state section (MTR_STATE, never initialised by the image) */
#endif
