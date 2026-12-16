// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "mp3play_internal.h"

/* Speed (varispeed) and time stretch (tempo, spec 8.3). */
static void tempo_flush(void)
{
    if (!tempo_n) return;
    uint32_t acc = aout_put(tempo_buf, tempo_n, 1); tl_put(&mp_tl, acc); mp.seg_put += acc; tempo_acc += acc;
    if (acc < tempo_n) { mp.stalls++; tempo_over += tempo_n - acc; }
    tempo_n = 0;
}
static const uint16_t tempo_q8[8] = { 192u, 218u, 256u, 282u, 320u, 384u, 448u, 512u };      /* 0.75 0.85 1.00 1.10 1.25 1.50 1.75 2.00 (the menu offers index 2 = OFF and 3..7) */
/* Speed (varispeed, the pitch follows): the output tick times num/den. The menu list is 0.85 0.95 1.00 1.10 1.20 1.30 1.50 1.75 2.00 (index 2 = normal). MP3 only: a FLAC track always plays at 1.00x. */
static const uint8_t speed_num[9] = { 17u, 19u, 1u, 11u, 6u, 13u, 3u, 7u, 2u }, speed_den[9] = { 20u, 20u, 1u, 10u, 5u, 10u, 2u, 4u, 1u };

SMALL static void speed_apply(void)
{
    uint32_t i = mp.speed_idx > 8u ? 2u : mp.speed_idx;
#if P2_FLAC
    if (is_flac) i = 2u;
#endif
    aout_set_speed(speed_num[i], speed_den[i], cymo_present_);
}
SMALL static void tempo_set(uint32_t i)
{
    if (i > 7u || i == mp.tempo_idx) return;
    mp.tempo_idx = i;
#if P2_FLAC
    if (is_flac) return;                                                  /* no tempo for FLAC: a restart would only cost a gap */
#endif
    tempo_pend = 1u; tempo_tries = 0u;                                    /* the stretcher restarts from where it is heard: a seek to the same pair, retried by the pump until the seek is accepted */
}
/* Time Stretch: 0 Normal (1.00x), 1 Pitch (varispeed: speed table index through pitch_map), 2 Stretch (pitch-preserving: tempo table index 3 + sel). The two modes exclude each other by construction. */
static const uint8_t pitch_map[8] = { 0u, 1u, 3u, 4u, 5u, 6u, 7u, 8u };      /* 0.85 0.95 1.10 1.20 1.30 1.50 1.75 2.00 */
SMALL static void rate_apply_mode(void)
{
    uint32_t sp = 2u, tp = 2u;
    if (mp.rate_mode == 1u) sp = pitch_map[mp.sel_pitch > 7u ? 0u : mp.sel_pitch];
    else if (mp.rate_mode == 2u) tp = 3u + (mp.sel_stretch > 4u ? 0u : mp.sel_stretch);
    if (sp != mp.speed_idx) { mp.speed_idx = sp; speed_apply(); }
    tempo_set(tp);
}
/* A new speed: restart from where it is heard (a seek to the same pair rebuilds the stretcher; later tracks start at the new speed). */
SMALL static void tempo_step(int dir)
{
    int i = (int)mp.tempo_idx + dir; if (i < 0 || i > 7) return;
    tempo_set((uint32_t)i);
}
