// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
/* The Info counters' shadow values (info_counters_internal.h): derived from cycles, status words and the player's state a few times a second. */
#include "info_counters.h"
#include "info_counters_internal.h"
#include "../platform/platform.h"
#include "../aout/aout.h"
#include "../ui/meter.h"
#include "../cores/rtc_core.h"
#include "../transport/mp3play.h"
#if P2_DIAG
#include "save_probe.h"
#include "sdram_soak.h"
#endif

counters_shadow_t counters_v;
#if P2_DIAG
uint32_t counters_soak_lvl;
#endif
uint32_t counters_loops, counters_loop_max_cyc, counters_keys, counters_aout_init;            /* the loop's own measurements (app writes, this file publishes) */
mc_t counters_up_clk;                    /* monotone seconds from the 32-bit cycle counter (it wraps every 64.4 s); the main loop advances it every pass */
uint32_t counters_uptime_s;

void counters_init(void)
{
    mc_update(&counters_up_clk, cycles(), CLK_HZ);
#if P2_DIAG
    save_probe_run();      /* S1 spike of the meter save file (docs/specs/features/meters/METER_SAVE_FILE_SPEC.md): once per boot, here because this file is cold code (the self-test adds nothing to the hot image); does nothing without TAU_SAVE */
#endif
}

#if P2_DIAG
/* The statistics window (MMIO 0x1D4/0x1D8): select, wait for the snapshot (a few clk_sys cycles), read. A bitstream without it leaves the rows at 0. */
static uint32_t sda_snap(uint32_t sel)
{
    uint32_t t;
    for (t = 0; t < 1000u && (REG(R_SDA_SEL) & 0x100u); t++) { }
    REG(R_SDA_SEL) = sel;
    for (t = 0; t < 1000u && (REG(R_SDA_SEL) & 0x100u); t++) { }
    return REG(R_SDA_VAL);
}
static void sda_refresh(void)
{
    if (!(REG(R_SDA_SEL) >> 31)) return;
    for (uint32_t p = 0; p < 3u; p++) {
        for (uint32_t k = 0; k < 3u; k++) { counters_v.sda32[p * 3u + k] = sda_snap(p << 3 | k); counters_v.sda16[p * 3u + k] = (uint16_t)sda_snap(p << 3 | (k + 3u)); }
    }
}
#endif

void counters_refresh(void)
{
#if P2_DIAG
    counters_soak_lvl = soak_level();
#endif
    {   /* the audio side: one writer here, read through the table */
        extern uint32_t counters_aout_init;
        aout_snap_t s = aout_snap(); const aout_stats_t *a = &aout_stats;
        counters_v.aout_init = counters_aout_init;
        counters_v.tone_state = !mp.playing ? 0u : mp.held ? 2u : 1u; counters_v.tone_rate = mp.rate;
        counters_v.heard_seg = mp.cur_valid ? mp.cur_gen : 0u; counters_v.heard_valid = mp.cur_valid;
        counters_v.heard_pos_ms = mp.cur_valid && mp.rate ? (uint32_t)(((uint64_t)mp.cur_pos * 1000u) / mp.rate) : 0u;
        counters_v.put_seg = mp.gen; counters_v.swaps = mp_tl.swaps; counters_v.acct_err = mp_tl.acct_err; counters_v.acct_bad = mp.acct_bad; counters_v.last_delta = mp_tl.last_delta;
        counters_v.tl_overflow = mp_tl.overflow; counters_v.tl_empty = mp_tl.empty; counters_v.tl_flushes = mp_tl.flushes;
        counters_v.ring_fill = aout_fill(&s); counters_v.ring_min = a->ring_min == 0xFFFFFFFFu ? 0u : a->ring_min; counters_v.ring_max = a->ring_max;
        counters_v.under_ring = a->under_ring; counters_v.dry = a->dry; counters_v.put_stalls = a->put_stalls; counters_v.put_max_cyc = a->put_max_cyc; counters_v.put_pairs = a->put_pairs; counters_v.put_blocks = a->put_blocks;
        counters_v.gov_mode = mp.gov_mode; counters_v.gov_n1 = mp_gov.entered[1]; counters_v.gov_n2 = mp_gov.entered[2]; counters_v.gov_n3 = mp_gov.entered[3]; counters_v.tone_stalls = mp.stalls;
    }
    counters_v.uptime_s = mc_update(&counters_up_clk, cycles(), CLK_HZ);   /* also advanced by the main loop, so a page opened after a long time still reads right */
    if (!counters_v.rtc_valid && (REG(R_RTC_ST) & 1u)) { counters_v.rtc_epoch = REG(R_RTC_EPOCH); counters_v.rtc_date = REG(R_RTC_DATE); counters_v.rtc_time = REG(R_RTC_TIME); counters_v.rtc_valid = 1; }   /* the words never change once valid */
    rtc_clock_text(counters_v.rtc_valid, counters_v.rtc_date, counters_v.rtc_time, counters_v.uptime_s, counters_v.rtc_text);
#if P2_DIAG
    sda_refresh();
#endif
    counters_v.loops = counters_loops; counters_v.loop_max_cyc = counters_loop_max_cyc; counters_v.keys = counters_keys;
    uint32_t st = REG(R_PCM_ST);
    counters_v.pcm_level = PCM_LEVEL(st); counters_v.pcm_flags = (st >> 16) & 7u;
    counters_v.ring_cnt = REG(R_RING_CNT); counters_v.ring_ridx = REG(R_RING_RIDX); counters_v.ring_wptr = REG(R_RING_WPTR); counters_v.ring_ctrl = REG(R_RING_CTRL); counters_v.ring_hold = (counters_v.ring_ctrl >> 3) & 1u; counters_v.ring_empty = (counters_v.ring_ctrl >> 1) & 1u;
    { uint32_t u = REG(R_UNDER); counters_v.hw_under_ev = (u >> 16) & 0x7FFFu; counters_v.hw_under_tk = u & 0xFFFFu; }
    counters_v.gain_cur = REG(R_GAIN_CUR); counters_v.cymo_st = REG(R_CYMO_STATUS);
    counters_v.meter_cur = meters_cur();
#ifdef P2_PACKS
    meters_pack_info(&counters_v.pack_run, &counters_v.pack_err, &counters_v.pack_file, &counters_v.pack_seen); counters_v.pack_src = meters_pack_source();
#endif
    counters_v.stack_peak = platform_stack_peak(); counters_v.image_b = platform_image_bytes(); counters_v.free_b = platform_free_bytes();
}
