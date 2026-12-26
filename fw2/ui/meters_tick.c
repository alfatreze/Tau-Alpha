// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "meters_internal.h"

/* The box, the inputs of a picture (spectrum, peaks, statistics), the tick and its draw budget. */
#define R_SCAN      0x800000E8u            /* beam position: bit 9 = present, bits 8:0 = the video line counter (helios.c) */
#define R_SPEC_IDX  0x800000DCu
#define R_SPEC_DATA 0x800000E0u
_Static_assert(MTR_BANDS == SPEC_BANDS, "the meter inputs carry one value per hardware band");
static uint32_t win_seen = 0xFFFFFFFFu, frame, last_t;
static uint16_t bx, by, bw, bh;                                        /* the box on screen (16-bit: hot RAM is at its floor) */
static uint8_t lvl[MTR_BANDS];
static as_onset_t onset_st;
/* The hardware statistics block: latch the window since the last picture (it starts a new one), read the sums, reduce them (audio_stats_core.h). Scaled like the peaks (3/4 of headroom). */
static int stats_take(uint16_t *rl, uint16_t *rr, int16_t *corr)
{
    REG_WR(R_STATS_CTL, 1u);
    uint32_t w[8];
    for (uint32_t i = 0; i < 8u; i++) { REG_WR(R_STATS_IDX, i); w[i] = REG_RD(R_STATS_DATA); }
    const uint32_t n = w[1];
    meter_stats.stats_win++; meter_stats.stats_n = n;
    if (w[0] & 2u) { meter_stats.stats_ovf++; return 0; }                      /* the window outgrew the sums (the meters were not drawn for a while: a menu, a pause of the UI): its numbers are wrong, so this picture has none */
    const uint64_t ll = ((uint64_t)(w[3] & 0xFFFFu) << 32) | w[2], rr2 = ((uint64_t)(w[5] & 0xFFFFu) << 32) | w[4];
    const int64_t lr = (int64_t)((uint64_t)(uint32_t)((int32_t)(w[7] << 16) >> 16) << 32 | w[6]);                  /* 48 bits, sign-extended */
    *rl = (uint16_t)((as_rms(ll, n) * 3u) / 4u); *rr = (uint16_t)((as_rms(rr2, n) * 3u) / 4u);
    *corr = (int16_t)as_corr_q8(ll, rr2, lr);
    if (n) { meter_stats.stats_rms = (uint16_t)(((uint32_t)*rl + *rr) / 2u); meter_stats.stats_corr = *corr; }
    return n != 0u;
}
void meters_enter(uint32_t x, uint32_t y, uint32_t w, uint32_t h)
{
    bx = x; by = y; bw = w; bh = h; frame = 0; force_next = 1;
    win_seen = caps.spec ? (REG_RD(R_SPEC_ST) >> 16) & 0xFFFFu : 0xFFFFFFFFu;      /* the window in progress is skipped: its mean mixes in what played before the meter was shown */
    for (uint32_t b = 0; b < MTR_BANDS; b++) lvl[b] = 0;
    gfx_rect(x, y, w, h, th_role[TR_BG_BOTTOM]);
    last_t = cycles();
}
static int fetch(uint32_t *m)                        /* a new window, read coherently (the counter must not move while the 16 means are read) */
{
    uint32_t w0 = (REG_RD(R_SPEC_ST) >> 16) & 0xFFFFu;
    if (w0 == win_seen) return 0;
    for (uint32_t b = 0; b < MTR_BANDS; b++) { REG_WR(R_SPEC_IDX, b); m[b] = REG_RD(R_SPEC_DATA) & 0xFFFFFu; }
    if (((REG_RD(R_SPEC_ST) >> 16) & 0xFFFFu) != w0) return 0;
    win_seen = w0;
    return 1;
}

#define TICK_DT_MAX_MS 200u          /* a meter's dt_ms (ms since its previous tick) is capped here: after a pause or a page away the animation resumes, it does not jump */
meter_stats_t meter_stats;
/* The per-meter cost measurement (Talos 2 T4 gate, cores/meter_cost_core.h) is fw2/ui/meters_cost.c, a separate object of the Diagnostic Build, so this module's ceilings
 * (tools/player2/meter_budget.py) do not carry it; meter_cost_mark/meter_cost_note are empty inline functions when P2_DIAG is 0 (fw2/ui/meters_cost.h). */
/* cmp: the compose code of the registry (tools/player2/gen_meters_p2.py cmp_code). A gate is bit 15, the gating parameter in bits 14..10 and a mask of the values that enable it in bits 9..6. */
static int cmp_gate(const uint16_t *mv, uint32_t c) { if (!(c & 0x8000u)) return 1; const uint32_t v = mv[(c >> 10) & 31u]; return v < 4u && ((c >> (6u + v)) & 1u); }
static int composed(const meter_def_t *d) { const uint32_t c = d->cmp & 0xFFFFu; return c == 1u || (c > 1u && cmp_gate(d->mv, c)); }
static uint32_t shed_win = 0xFFFFFFFFu, degrade_win;                  /* the last window counted as shed */
uint32_t meters_self_degrade(uint32_t m) { return m == cur ? act.budget.level : 0u; }
void meters_tick(int allowed)
{
    if (!caps.spec || !bw) return;
    if (!allowed) {                                                                   /* the window stays pending (drawn when the UI is allowed again); it is counted once */
        const uint32_t w0 = (REG_RD(R_SPEC_ST) >> 16) & 0xFFFFu;
        if (w0 != win_seen && w0 != shed_win) { meter_stats.shed++; shed_win = w0; }
        return;
    }
    uint32_t m[MTR_BANDS];
    if (!fetch(m)) return;
    for (uint32_t b = 0; b < MTR_BANDS; b++) lvl[b] = (uint8_t)spec_ballistics(lvl[b], spec_level(m[b], b));
    /* Standard degrade (spec 9.2, the user's rule: the meters always give way to the audio): at level 1 and 2 only every 2nd / 4th window is drawn (the ballistics above still run every window, the wave peaks keep
     * accumulating, the elapsed time adds up), whatever the meter; a forced repaint is never skipped. At level 3 the governor has already turned the meters off (meters_tick(0)). */
    const uint32_t dg = mb_effective(mp3play_degrade_now(), act.budget.level);      /* the governor's level or the meter's own (it drew more commands than its ceiling), whichever is worse */
    if (dg && dg < 3u && !force_next) { degrade_win++; if (degrade_win & ((1u << dg) - 1u)) { meter_stats.degraded++; return; } }
    const uint32_t t = cycles(), dt = (t - last_t) / (CLK_HZ / 1000u); last_t = t;
    uint32_t pl = 0, pr = 0;
    if (caps.wave) { const uint32_t pk = REG_RD(R_WAVE_PK); pl = ((pk & 0xFFFFu) * 3u) / 4u; pr = ((pk >> 16) * 3u) / 4u; REG_WR(R_WAVE_CTL, 1u); }      /* peaks since the last tick, then cleared */
#if P2_WIDE
    const uint32_t mw = !act.wide && bw > MTR_BOX_MAX ? MTR_BOX_MAX : bw, mx = bx + (bw - mw) / 2u;
    /* a pack: centred in the box the page gave. Here, not in meters_enter: a pack may become the meter after the page was entered (boot) */
    if (force_next && mw < bw) {                        /* what a wider meter left beside it */
        gfx_rect(bx, by, mx - bx, bh, th_role[TR_BG_BOTTOM]);
        gfx_rect(mx + mw, by, bx + bw - mx - mw, bh, th_role[TR_BG_BOTTOM]);
    }
#else
    const uint32_t mw = bw, mx = bx;
#endif
    mtr_in_t in = { lvl, frame++, (uint16_t)(dt > TICK_DT_MAX_MS ? TICK_DT_MAX_MS : dt), (uint16_t)mx, (uint16_t)by, (uint16_t)mw, (uint16_t)bh, th_role[TR_BG_BOTTOM], (uint8_t)force_next, (uint8_t)mp3play_paused_now(), pl, pr, (uint8_t)dg };
    /* ABI 1.1 statistics. Nothing is accumulated while paused (the block is still drained so a resume starts a fresh window). */
    if (caps.stats && stats_take(&in.rms_l, &in.rms_r, &in.corr)) in.stats_ok = 1u; else in.rms_l = in.rms_r = 0u, in.corr = 0;
    if (in.paused) { in.rms_l = in.rms_r = 0u; in.corr = 0; }
    in.centroid = in.paused ? 0u : (uint8_t)as_centroid(lvl);
    as_onset_step(&onset_st, in.paused ? (const uint8_t[MTR_BANDS]){0} : lvl, (uint32_t)(t / (CLK_HZ / 1000u)));
    in.flux = onset_st.flux; in.onset = onset_st.onset;
    { const uint32_t pk = pl > pr ? pl : pr, rm = in.rms_l > in.rms_r ? in.rms_l : in.rms_r; in.crest = (uint8_t)(in.stats_ok ? as_crest_q4(pk, rm) : 0u); }
    force_next = 0;
    const int comp = composed(mdef(cur)) && gfx_compose_begin(bx, by, bw, bh);
    const uint32_t cmd0 = gfx_cmds, scan0 = REG_RD(R_SCAN);
    meter_cost_mark();
    gfx_touch_reset();
    if (!meters_pack_run(&in))
    mdef(cur)->tick(&in);
    /* Beam exposure: a meter that draws straight onto the shown buffer (not composed, not inside a view's idle-buffer frame) is seen mid-picture when the beam was inside the rows
     * it wrote (helios_core.h, the rule every region uses). Only counted: whether to hold such ticks back is the owner's call once the Pocket shows how often it happens. */
    const uint32_t rows = gfx_touch_rows();
    meter_stats.rows = rows;
    if (rows) {
        if (!comp && !in.force && gfx_cur_buf() == gfx_front_buf()) { meter_stats.direct++; if (!hl_rows_safe((int)((scan0 >> 9) & 1u), scan0 & 0x1FFu, rows >> 16, rows & 0xFFFFu)) meter_stats.exposed++; }
    }
    meter_stats.cmds_last = gfx_cmds - cmd0;                                           /* every engine command the tick issued, built-in or pack */
    if (!in.force) { mb_judge(&act.budget, meter_stats.cmds_last, cmd_limit_of(cur)); meter_stats.over += (uint32_t)mb_over(meter_stats.cmds_last, cmd_limit_of(cur)); }      /* a forced repaint is the costliest picture by design: not judged */
    if (meter_stats.cmds_last > meter_stats.cmds_max) meter_stats.cmds_max = meter_stats.cmds_last;
    meter_stats.compose_cyc = 0;
    if (!in.force) meter_cost_note(act.slot, meter_stats.cmds_last);                       /* before the compose copy: the tick's own cost */
    if (comp) {                                                    /* only the rows it wrote: the rest is what is shown already */
        const uint32_t c0 = cycles(), y0 = (rows >> 16) > by ? rows >> 16 : by, y1 = (rows & 0xFFFFu) < by + bh ? rows & 0xFFFFu : by + bh;
        gfx_compose_present(bx, y0, bw, y1 > y0 ? y1 - y0 : 0u);
        meter_stats.compose_cyc = cycles() - c0;
    }
    const uint32_t spent = cycles() - t;
    meter_stats.ticks++; meter_stats.last_cyc = spent;
    const uint32_t sr = act.slot < 8u ? act.slot : 7u;            /* the statistics row of a shipped meter (slot 0..7); any other meter shares the last */
    if (spent > meter_stats.max_cyc[sr]) meter_stats.max_cyc[sr] = spent;
    /* a drawn tick that ends MTR_COMMIT_SECS after the selection, with nothing cut in between: the meter is clean, the saved selection follows it */
    if (pend_on) { const uint32_t el = (cycles() - pend_t0) / CLK_HZ; msel_clean_s = el; if (el >= MTR_COMMIT_SECS) commit_now(); }
}
