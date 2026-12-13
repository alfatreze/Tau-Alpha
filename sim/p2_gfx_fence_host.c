// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host model for fw2/gfx/gfx.c (sim/test_p2_gfx_fence.py): the REAL gfx.c against a model of the engine queue. The engine is modelled as the slowest legal one: a queued command runs only
 * when a FENCE retires, so any change of the drawing-buffer register (R_DBUF_CPU) made while commands are still queued is visible as pending > 0 at that write (the contract's C-DBUF-4:
 * the engine takes the buffer per row, so those commands would land in the other buffer). Prints "KEY value" lines. */
#define P2_HOST 1
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#define CLK_HZ 66666667u
static uint32_t pending, fence_retired, fences_issued, disp_buf, dbuf_cpu, bad_target_writes, target_writes, redirected_cmds;
static uint32_t REG_RD_impl(uint32_t a)
{
    switch (a) {
    case 0x80000054u: return 0;                                  /* R_FB_GO: queue never full, not busy */
    case 0x800001BCu: return 0x80000000u | 0x10000u | 0x1FFu;   /* R_GFX_STATUS: the T3 block is present */
    case 0x800001B8u: return fence_retired;                      /* R_GFX_FENCE */
    case 0x800001C0u: return 0;
    case 0x8000011Cu: return 0x80000000u | disp_buf;             /* R_DBUF_DISP: no flip pending */
    case 0x80000118u: return 0x80000000u | dbuf_cpu;
    default: return 0;
    }
}
static void REG_WR_impl(uint32_t a, uint32_t v)
{
    if (a == 0x80000054u) {                                      /* R_FB_GO */
        if (v == 0x4001u) { fences_issued++; fence_retired++; pending = 0; }     /* OP_FENCE: retires after everything queued before it */
        else { const uint32_t op = v & 7u; if (op != 4u && op != 6u && op != 7u) pending++; }      /* blit-class commands (BLIT/SBLIT/CBLIT) take their buffer from the bases, never from R_DBUF_CPU (C-DBUF-1): a target change cannot redirect them */
    } else if (a == 0x80000118u) {                               /* R_DBUF_CPU */
        target_writes++;
        if (pending && (v & 1u) != dbuf_cpu) { bad_target_writes++; redirected_cmds += pending; }      /* a write of the value it already has redirects nothing */
        dbuf_cpu = v & 1u;
    } else if (a == 0x8000011Cu) { disp_buf ^= v & 1u; }        /* flip: lands at once in the model */
}
#define REG_RD(a) REG_RD_impl(a)
#define REG_WR(a, v) REG_WR_impl((a), (v))
#include "../fw2/gfx/gfx.c"
caps_t caps;
int main(void)
{
    caps.dbuf = 1;
    uint32_t f0, w0;
    /* 1. frame begin right after drawing into the displayed buffer */
    gfx_rect(10, 10, 50, 20, 0x1234); gfx_text(10, 40, "TIME", 0xFFFF, 0);
    f0 = fences_issued; w0 = bad_target_writes;
    int a = gfx_frame_begin();
    printf("FRAME_BEGIN_ACTIVE %d\nFRAME_BEGIN_FENCES %u\nFRAME_BEGIN_BAD_TARGET %u\n", a, fences_issued - f0, bad_target_writes - w0);
    gfx_frame_end(a);
    /* 2. compose begin right after drawing into the displayed buffer (Now Playing: text and bars, then meters_tick) */
    gfx_rect(10, 10, 50, 20, 0x4321); gfx_text(10, 40, "TIME", 0xFFFF, 0);
    f0 = fences_issued; w0 = bad_target_writes;
    int c = gfx_compose_begin(20, 100, 120, 60);
    printf("COMPOSE_BEGIN_ACTIVE %d\nCOMPOSE_BEGIN_FENCES %u\nCOMPOSE_BEGIN_BAD_TARGET %u\n", c, fences_issued - f0, bad_target_writes - w0);
    gfx_rect(30, 110, 10, 10, 0x1111);
    w0 = bad_target_writes;
    gfx_compose_present(20, 100, 120, 60);
    printf("COMPOSE_PRESENT_BAD_TARGET %u\n", bad_target_writes - w0);
    /* 3. setting the target it already has costs nothing */
    f0 = fences_issued; uint32_t t0 = target_writes;
    gfx_rect(10, 10, 5, 5, 0x2222);
    gfx_set_target(gfx_cur_buf());
    printf("SAME_TARGET_FENCES %u\nSAME_TARGET_WRITES %u\n", fences_issued - f0, target_writes - t0);
    /* 4. a real change fences first */
    f0 = fences_issued; w0 = bad_target_writes;
    gfx_rect(10, 10, 5, 5, 0x3333);
    gfx_set_target(gfx_cur_buf() ^ 1u);
    printf("CHANGE_TARGET_FENCES %u\nCHANGE_TARGET_BAD %u\n", fences_issued - f0, bad_target_writes - w0);
    printf("TOTAL_BAD_TARGET_WRITES %u\nTOTAL_REDIRECTED_COMMANDS %u\n", bad_target_writes, redirected_cmds);
    return 0;
}
