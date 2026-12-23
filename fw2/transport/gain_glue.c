// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "mp3play_internal.h"
#include "../cores/xfeed_core.h"

/* The gain of each segment (volume x ReplayGain) is applied when the segment is HEARD; the table (mp3play_internal.h) is keyed by the segment's generation. */
static void gain_apply_heard(void) { mp.gain_tgt = gain_target(mp.volume, &heard_g); mp.rg_factor = heard_g.factor; mp.rg_cap = heard_g.cap; aout_gain_set(mp.gain_tgt); }
static void rg_for_track(uint32_t id)
{
    uint32_t fl = 0, tp = 0, ap = 0; int32_t tg = 0, ag = 0;
    if (!library_rg(id, &fl, &tg, &ag, &tp, &ap)) fl = 0;
    dec_g = gain_track(mp.rg_mode, fl, tg, ag, tp, ap, (REG_RD(R_GAIN_CTRL) >> 30) & 1u);
}

/* A gain dip around a change that would otherwise be heard as a step (a Halcyon recall): the stage ramps to zero in about 16 ms (a slower step), the caller changes, and the ramp back up follows at the same slow
 * step; the normal step is put back once the ramp up has finished (dip_poll, once per loop pass). */
#define GAIN_STEP_NORMAL 149u
#define GAIN_STEP_DIP 43u
#define DIP_MUTE_MS 17u          /* mp3play_dip_begin waits this long for the slow ramp to reach zero (about 16 ms) before the caller changes anything */
#define DIP_SLOW_MS 40u          /* the slow step stays this long after the dip ends (the ramp back up), then the normal step returns */
static uint8_t dip_slow; static uint32_t dip_t0;
SMALL void mp3play_dip_begin(void)
{
    REG_WR(R_GAIN_STEP, GAIN_STEP_DIP); dip_slow = 1; dip_t0 = cycles();
    aout_gain_set(0u);
    const uint32_t t = cycles(); while ((uint32_t)(cycles() - t) < CLK_HZ / 1000u * DIP_MUTE_MS) { }
}
SMALL void mp3play_dip_end(void) { aout_gain_set(mp.gain_tgt); dip_t0 = cycles(); }
static void dip_poll(void) { if (dip_slow && (uint32_t)(cycles() - dip_t0) > CLK_HZ / 1000u * DIP_SLOW_MS) { REG_WR(R_GAIN_STEP, GAIN_STEP_NORMAL); dip_slow = 0; } }

/* Diagnostics: the 16-bit I2S slot adds 6 dB in one sample, so the gain dips (muted, switched, faded back) around the change. */
SMALL void mp3play_a16_set(uint32_t on)
{
    if (!(REG_RD(R_AUDIO_CFG) & 2u)) return;                              /* a bitstream without the switch */
    aout_mute_wait(); REG_WR(R_AUDIO_CFG, on ? 1u : 0u); gain_apply_heard();
}
SMALL uint32_t mp3play_a16_get(void) { return REG_RD(R_AUDIO_CFG) & 1u; }

/* Headphone crossfeed: the choice is kept (and saved) on a bitstream without the stage; where it exists a change is made with the gain dipped, as the 16-bit switch is. */
static uint8_t xf_want;
SMALL uint32_t mp3play_xfeed_get(void) { return xf_want; }
P2_COLD_TEXT int mp3play_xfeed_present(void) { return xf_present(REG_RD(R_AUDIO_CFG)); }
P2_COLD_TEXT __attribute__((noinline)) void mp3play_xfeed_set(uint32_t mode)
{
    xf_want = (uint8_t)(mode < XF_MODES ? mode : 0u);
    const uint32_t cfg = REG_RD(R_AUDIO_CFG);
    if (!xf_present(cfg) || xf_mode(cfg) == xf_want) return;
    aout_mute_wait(); REG_WR(R_AUDIO_CFG, xf_word(xf_want, cfg)); gain_apply_heard();
}
