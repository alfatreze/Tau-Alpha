// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/aout/halcyon_hw.h -- the Halcyon loader: builds a coefficient bank from the six controls (fw2/cores/halcyon_core.h) or from raw biquads and writes it to the
 * Halcyon engine's shadow bank through the MMIO of mp3_soc.v (docs/specs/reference/MMIO_ALLOCATION.md, 0x178-0x180), then commits it. Portable: the includer provides
 * R_HAL_CTRL / R_HAL_IDX / R_HAL_DATA, REG(a) for the one read, and may override HAL_WR(a, v) (the host test logs the writes with it).
 * Stage order in the bank: stage 0.. are the stages that are written (the six tone stages for a control preset; raw biquads for an imported profile); the engine runs
 * `nact` of them and then the preamp (index HAL_PRE_IDX). A bank is always written complete: the engine keeps the live bank until the next sample boundary. */
#ifndef TAU_HALCYON_HW_H
#define TAU_HALCYON_HW_H
#include <stdint.h>
#include "halcyon_core.h"

#ifndef HAL_WR
#define HAL_WR(a, v) (REG(a) = (v))
#endif
#define HAL_NST      17u                    /* stages the engine has (tau_halcyon.sv NST) */
#define HAL_PRE_IDX  (HAL_NST * 5u)         /* coefficient index of the preamp */
#define HAL_CTRL(en, byp, commit, clr, nact) (((uint32_t)(en) << 0) | ((uint32_t)(byp) << 1) | ((uint32_t)(commit) << 2) | ((uint32_t)(clr) << 3) | ((uint32_t)(nact) << 8))

HAL_FN uint32_t hal_hw_present(void) { return (REG(R_HAL_CTRL) >> 31) & 1u; }

/* Writes `nstage` biquads (b0 b1 b2 a1 a2 each, Q2.22) and the preamp (Q2.22) into the shadow bank, commits it, and enables the engine; `bypass` keeps the engine running
 * but passes the input through (FLAT). A clear pulse follows, so the new filter starts from silence (a recall is done inside a gain dip, the caller's job). */
HAL_FN void hal_hw_commit_bank(const int32_t *coef, uint32_t nstage, int32_t pre, uint32_t bypass, uint32_t clear)
{
    if (nstage > HAL_NST) nstage = HAL_NST;
    HAL_WR(R_HAL_IDX, 0u);
    for (uint32_t i = 0; i < nstage * 5u; i++) HAL_WR(R_HAL_DATA, (uint32_t)coef[i] & 0xFFFFFFu);
    HAL_WR(R_HAL_IDX, HAL_PRE_IDX);
    HAL_WR(R_HAL_DATA, (uint32_t)pre & 0xFFFFFFu);
    HAL_WR(R_HAL_CTRL, HAL_CTRL(1u, bypass, 1u, 0u, nstage));
    if (clear) HAL_WR(R_HAL_CTRL, HAL_CTRL(1u, bypass, 0u, 1u, nstage));
}

/* Prepends the fixed infrasonic high-pass (hal_infra, stage 0 of every bank that is not bypassed: DC and infrasound protection first, so the boosts after it never see it) to `n` stages
 * and commits. At most HAL_NST - 1 stages follow it. */
HAL_FN void hal_hw_commit_with_infra(const int32_t *coef, uint32_t n, int32_t pre, uint32_t bypass, uint32_t clear)
{
    int32_t bank[HAL_NST * 5u];
    if (n > HAL_NST - 1u) n = HAL_NST - 1u;
    for (uint32_t k = 0; k < 5u; k++) bank[k] = hal_infra[k];
    for (uint32_t i = 0; i < n * 5u; i++) bank[5u + i] = coef[i];
    hal_hw_commit_bank(bank, n + 1u, pre, bypass, clear);
}

/* A control preset: the infrasonic stage, the six tone stages from the tables and the peak-safe preamp. All six controls at zero is FLAT: the engine stays selected but bypassed
 * (a true bypass: no infrasonic filter either, the bit-exact reference). */
/* `clear` 1 = a recall (the new filter starts from silence, inside a gain dip); 0 = a live control move (the state keeps running: no click from the clear). */
HAL_FN void hal_hw_apply_ctl_x(const hal_ctl_t *c, uint32_t clear)
{
    uint8_t step[HAL_NSTAGE];
    int32_t bank[HAL_NSTAGE * 5];
    uint32_t flat = 1u;
    hal_steps(c, step);
    for (uint32_t s = 0; s < HAL_NSTAGE; s++) {
        if (step[s] != 18u) flat = 0u;
        for (uint32_t k = 0; k < 5u; k++) bank[s * 5u + k] = hal_coef[s][step[s]][k];
    }
    hal_hw_commit_with_infra(bank, HAL_NSTAGE, hal_preamp_q22(hal_atten_eighths(step)), flat, clear);
}
HAL_FN void hal_hw_apply_ctl(const hal_ctl_t *c) { hal_hw_apply_ctl_x(c, 1u); }
HAL_FN void hal_hw_apply_ctl_live(const hal_ctl_t *c) { hal_hw_apply_ctl_x(c, 0u); }

/* Takes the engine out of the audio path (the unequalised audio drives the output). */
HAL_FN void hal_hw_off(void) { HAL_WR(R_HAL_CTRL, HAL_CTRL(0u, 0u, 0u, 0u, 0u)); }
#endif
