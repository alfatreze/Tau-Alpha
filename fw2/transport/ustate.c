// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "ustate.h"
#include "mp3play.h"
#include "../stream/library.h"
#include "../platform/mmio.h"
#include "../platform/platform.h"
#define US_FN P2_COLD_TEXT static __attribute__((unused))    /* the statistics readers have no caller yet */
#include "../cores/ustate_file_core.h"
#define UL_FN P2_COLD_TEXT static __attribute__((unused))
#include "../cores/uplist_core.h"
#ifndef UL_BUF
#define UL_BUF ((uint8_t *)(uintptr_t)0xA4571000u)          /* the playlists being edited: UL_CAP bytes of free PSRAM */
#endif
static ul_t us_ul;
#include "../cores/stats_core.h"

/* The slot's 128 KiB live at byte 0xA00000 of the PSRAM (tau_user_slot.sv BASE_WORD), seen here through the uncached data alias. R_PS_CFG bit 31: the bitstream has the slot and the whole file
 * was loaded. */
#ifndef US_PSRAM                                            /* the host test (sim/p2_stats_harness.c) points these at its own memory */
#define US_PSRAM ((volatile uint32_t *)(uintptr_t)0xA4A00000u)
#endif
static us_scan_t us_s;
static uint32_t us_at;
static uint8_t us_on;
#ifndef ST_IDS
#define ST_IDS   ((volatile uint16_t *)(uintptr_t)0xA4570000u)     /* the MOST PLAYED / RECENT list and its sort keys: free PSRAM above the meter state (below it is the METR region) */
#define ST_KEYS  ((volatile uint32_t *)(uintptr_t)0xA4570100u)
#define ST_RUN_AT 0xA4570200u
#endif
/* The listening state sits in PSRAM too: it is touched four times a second, and on-chip RAM is what the heap is made of. */
typedef struct { st_t st; uint32_t last, up_ms; } st_run_t;          /* up_ms: time since start, counted here */
#define ST_RUN   ((st_run_t *)(uintptr_t)ST_RUN_AT)
#define US_SLOT_ID 12u                                                 /* data slot 12 (tools/tau_data_slots.py SLOT128_ID) */

P2_COLD_TEXT static void io_seek(uint32_t w) { us_at = w; }
P2_COLD_TEXT static uint32_t io_rd(void) { return US_PSRAM[us_at++ & (2u * US_BANK_WORDS - 1u)]; }
P2_COLD_TEXT static void io_wr(uint32_t v) { US_PSRAM[us_at++ & (2u * US_BANK_WORDS - 1u)] = v; }
static const us_io_t us_io = { io_seek, io_rd, io_wr };

/* A release ships no seed file (parameters 0x22): the Pocket fills the memory with 0xFF, and writes the file back only when the slot's size-table entry is set (as for the meter settings, D-M27). */
#ifndef P2_HOST
P2_COLD_TEXT static void size_entry(void)
{
    for (uint32_t i = 0; i < 32u; i++) {
        REG_WR(R_DT_ADDR, 2u * i); (void)REG_RD(R_STAT0);
        if (REG_RD(R_DT_DATA) != US_SLOT_ID) continue;
        REG_WR(R_DT_ADDR, 2u * i + 1u); (void)REG_RD(R_STAT0);
        if (!REG_RD(R_DT_DATA)) { REG_WR(R_DT_ADDR, 2u * i + 1u); REG_WR(R_DT_DATA, 2u * US_BANK_BYTES); }
        return;
    }
}
#endif
P2_COLD_TEXT void ustate_boot(void)
{
    us_on = (uint8_t)(REG_RD(R_PS_CFG) >> 31);
    if (!us_on) return;
#ifndef P2_HOST
    size_entry();
#endif
    us_scan(&us_io, &us_s);
    us_ul.p = UL_BUF; us_ul.len = 0;
    { uint32_t at = 0, len = 0;
      if (us_find(&us_io, &us_s, US_PLST, &at, &len) && len <= UL_CAP) { for (uint32_t i = 0; i < len; i++) UL_BUF[i] = (uint8_t)us_get8(&us_io, at + i); us_ul.len = len; } }
    if (!ul_valid(&us_ul)) ul_clear(&us_ul);                                    /* none yet (the file keeps what it has until the first edit) */
    { uint32_t *p = (uint32_t *)ST_RUN; for (uint32_t i = 0; i < sizeof(st_run_t) / 4u; i++) p[i] = 0; ST_RUN->last = cycles(); }
}
/* track ids mean something only for the library build the tables were written for */
P2_COLD_TEXT static int usable(void) { const uint32_t b = library_build_id(); return us_on && !us_s.locked && b && !us_stale(&us_s, b); }
/* another build of the library (the index was rebuilt without Omega): the tables stay as they are and new favorites and plays go to overflow records by track key */
P2_COLD_TEXT int ustate_stale(void) { const uint32_t b = library_build_id(); return us_on && !us_s.locked && b && us_stale(&us_s, b); }
P2_COLD_TEXT static int sovf_write(uint32_t track, uint32_t flag, uint32_t plays, uint32_t day)
{
    const uint64_t key = library_track_key(track);
    if (!key) return -1;
    us_edit_t e; e.kind = US_E_SOVF; e.flag = (uint8_t)flag; e.day = (uint16_t)day; e.a = (uint32_t)key; e.b = plays | (uint32_t)(key >> 32) << 16;
    return us_commit(&us_io, &us_s, library_build_id(), &e, 1u, 0, 0);
}
P2_COLD_TEXT int ustate_fav(uint32_t track)
{
    if (ustate_stale()) return (us_sovf_flags(&us_io, &us_s, library_track_key(track)) & US_SOVF_FAV) != 0;
    return usable() && us_fav_get(&us_io, &us_s, track);
}
P2_COLD_TEXT int ustate_fav_toggle(uint32_t track)
{
    if (track >= US_TRACKS) return -1;
    if (ustate_stale()) { const int on = !ustate_fav(track); return sovf_write(track, on ? US_SOVF_FAV : US_SOVF_UNFAV, 0, 0) == 0 ? on : -1; }
    if (!usable()) return -1;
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

/* ---- user playlists: kept by track key, so they do not depend on the library build ---- */
P2_COLD_TEXT ul_t *ustate_lists(void) { return us_on && !us_s.locked ? &us_ul : 0; }
P2_COLD_TEXT int ustate_lists_save(void) { return us_on && !us_s.locked && us_commit(&us_io, &us_s, library_build_id(), 0, 0, us_ul.p, us_ul.len) == 0; }

/* ---- user themes: one section, read and written whole ---- */
P2_COLD_TEXT uint32_t ustate_themes_load(uint8_t *dst, uint32_t cap)
{
    uint32_t at = 0, len = 0;
    if (!us_on || !us_find(&us_io, &us_s, US_UTHM, &at, &len)) return 0;
    if (len > cap) len = cap;
    for (uint32_t i = 0; i < len; i++) dst[i] = (uint8_t)us_get8(&us_io, at + i);
    return len;
}
P2_COLD_TEXT int ustate_themes_save(const uint8_t *src, uint32_t len) { return us_on && !us_s.locked && us_commit_blob(&us_io, &us_s, library_build_id(), 0, 0, US_UTHM, src, len) == 0; }

/* ---- play statistics ---- */
P2_COLD_TEXT static uint32_t today(void)          /* days since 1970 by the Pocket's clock as sent at boot plus the running time; 0 = no clock */
{
    return (REG_RD(R_RTC_ST) & 1u) ? (REG_RD(R_RTC_EPOCH) + ST_RUN->up_ms / 1000u) / 86400u : 0u;
}
P2_COLD_TEXT static void st_write(int played, uint32_t track)
{
    us_edit_t e[2]; uint32_t n = 0; const uint32_t secs = ST_RUN->st.acc_ms / 1000u;
    if (played && ustate_stale()) (void)sovf_write(track, 0, 1u, today());
    else if (played) { e[n].kind = US_E_PLAY; e[n].flag = 0; e[n].day = (uint16_t)today(); e[n].a = track; e[n].b = 0; n++; }
    if (secs) { e[n].kind = US_E_LISTEN; e[n].flag = 0; e[n].day = 0; e[n].a = secs; e[n].b = 0; n++; ST_RUN->st.acc_ms -= secs * 1000u; }
    if (n) (void)us_commit(&us_io, &us_s, library_build_id(), e, n, 0, 0);
}
P2_COLD_TEXT void ustate_tick(void)
{
    if (!us_on) return;
    st_run_t *const r = ST_RUN;
    const uint32_t now = cycles(), dt = (now - r->last) / (CLK_HZ / 1000u);
    if (dt < 250u) return;
    r->last = now; r->up_ms += dt;
    const np_info_t *np = mp3play_np();
    if ((!usable() && !ustate_stale()) || !np->valid || np->id >= US_TRACKS) return;
    const int playing = np->playing && !np->held && !np->scrub;
    if (st_step(&r->st, np->id, np->pos, np->rate, playing, dt, library_secs(np->id))) st_write(1, np->id);
    else if (np->held && r->st.acc_ms >= 10000u) st_write(0, 0);                        /* paused: nothing to disturb, keep the listened time */
}
P2_COLD_TEXT uint32_t ustate_top(int recent, uint32_t n_tracks, const volatile uint16_t **ids)
{
    uint32_t at, len, n = 0; *ids = ST_IDS;
    if (!usable() || !us_find(&us_io, &us_s, US_STAT, &at, &len)) return 0;
    for (uint32_t t = 0; t < n_tracks && t < US_TRACKS; t++) {
        const uint32_t c = us_get8(&us_io, at + 4u + 3u * t);
        if (c) n = st_top(ST_IDS, ST_KEYS, n, ST_TOP, t, recent ? us_get16(&us_io, at + 5u + 3u * t) << 8 | c : c);
    }
    return n;
}
P2_COLD_TEXT int ustate_totals(uint32_t n_tracks, uint32_t *listened_s, uint32_t *played)
{
    uint32_t at, len, n = 0;
    if (!usable()) return 0;
    if (!us_find(&us_io, &us_s, US_STAT, &at, &len)) { *listened_s = 0; *played = 0; return 1; }
    for (uint32_t t = 0; t < n_tracks && t < US_TRACKS; t++) n += us_get8(&us_io, at + 4u + 3u * t) != 0u;
    *listened_s = us_word(&us_io, at); *played = n;
    return 1;
}
