// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "ustate.h"
#include "../stream/library.h"
#include "../platform/mmio.h"
#include "../platform/platform.h"
#define US_FN P2_COLD_TEXT static __attribute__((unused))    /* the statistics readers have no caller yet */
#include "../cores/ustate_file_core.h"

/* The slot's 128 KiB live at byte 0xA00000 of the PSRAM (tau_user_slot.sv BASE_WORD), seen here through the uncached data alias. R_PS_CFG bit 31: the bitstream has the slot and the whole file
 * was loaded. */
#define US_PSRAM ((volatile uint32_t *)(uintptr_t)0xA4A00000u)
static us_scan_t us_s;
static uint32_t us_at;
static uint8_t us_on;
P2_COLD_TEXT static void io_seek(uint32_t w) { us_at = w; }
P2_COLD_TEXT static uint32_t io_rd(void) { return US_PSRAM[us_at++ & (2u * US_BANK_WORDS - 1u)]; }
P2_COLD_TEXT static void io_wr(uint32_t v) { US_PSRAM[us_at++ & (2u * US_BANK_WORDS - 1u)] = v; }
static const us_io_t us_io = { io_seek, io_rd, io_wr };

P2_COLD_TEXT void ustate_boot(void)
{
    us_on = (uint8_t)(REG_RD(R_PS_CFG) >> 31);
    if (us_on) us_scan(&us_io, &us_s);
}
/* track ids mean something only for the library build the tables were written for */
P2_COLD_TEXT static int usable(void) { const uint32_t b = library_build_id(); return us_on && !us_s.locked && b && !us_stale(&us_s, b); }
P2_COLD_TEXT int ustate_fav(uint32_t track) { return usable() && us_fav_get(&us_io, &us_s, track); }
P2_COLD_TEXT int ustate_fav_toggle(uint32_t track)
{
    if (!usable() || track >= US_TRACKS) return -1;
    us_edit_t e; e.kind = US_E_FAV; e.flag = (uint8_t)!us_fav_get(&us_io, &us_s, track); e.day = 0; e.a = track; e.b = 0;
    return us_commit(&us_io, &us_s, library_build_id(), &e, 1u, 0, 0) == 0 ? e.flag : -1;
}
P2_COLD_TEXT int ustate_present(void) { return us_on; }
P2_COLD_TEXT uint32_t ustate_fav_word(uint32_t w)
{
    uint32_t at, len;
    if (!usable() || w >= US_FAVS_LEN / 4u || !us_find(&us_io, &us_s, US_FAVS, &at, &len)) return 0;
    return us_word(&us_io, at + 4u * w);
}
