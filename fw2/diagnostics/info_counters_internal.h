// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The Info counters' private interface: the shadow values that counters_refresh.c writes (one writer) and the table of info_counters.c points at. */
#ifndef P2_INFO_COUNTERS_INTERNAL_H
#define P2_INFO_COUNTERS_INTERNAL_H
#include <stdint.h>
#ifndef P2_DIAG
#define P2_DIAG 1      /* (a host harness that does not say; fw2/build.sh always defines it) 1 = the Diagnostic Build (every counter, the Check, the raw Info page); 0 = the normal build (the support set only, the About page) */
#endif
/* Shadow values: written only by counters_refresh (one writer, P2), read through the table. */
typedef struct { uint32_t hw_under_ev, hw_under_tk, aout_init, tone_state, tone_rate, heard_seg, heard_pos_ms, heard_valid, put_seg, swaps, acct_err, acct_bad, tl_overflow, tl_empty, tl_flushes, ring_fill, ring_min, ring_max,
                under_ring, dry, put_stalls, put_max_cyc, put_pairs, put_blocks, gov_mode, gov_n1, gov_n2, gov_n3, tone_stalls; int32_t last_delta;
                uint32_t pack_run, pack_err, pack_file, pack_seen, pack_src, meter_cur, uptime_s, loops, loop_max_cyc, pcm_level, pcm_flags, ring_cnt, ring_ridx, ring_wptr,
                         ring_ctrl, ring_hold, ring_empty, gain_cur, cymo_st, keys, stack_peak, image_b, free_b,
                rtc_valid, rtc_epoch, rtc_date, rtc_time;   /* the host's wall clock (MMIO 0x1C4), read once when it has arrived */
                char rtc_text[20];                            /* the clock now: boot time + uptime (rtc_core.h), "-" until the host's time is known */
#if P2_DIAG
                uint32_t sda32[9]; uint16_t sda16[9];         /* per-port SDRAM statistics (MMIO 0x1D4/0x1D8): [port * 3 + k] of requests, words, busy; worst wait, urgent over the bound, bad requests */
#endif
              } counters_shadow_t;
extern counters_shadow_t counters_v;
#if P2_DIAG
extern uint32_t counters_soak_lvl;     /* the SDRAM soak's level (row SOAK LEVEL), refreshed with the table */
#endif
#endif
