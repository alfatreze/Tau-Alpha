// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera WP-19 (own code, Tau Alpha): the register-level model of the MP3 window unit for the host build of the frame driver (sim/p2_mp3_harness.c,
 * sim/test_p2_mp3v2.py). The same protocol as tools/mp3v2/decode_harness.c (WP-18) and backend_unit_harness.c (WP-17): pushes are ignored while busy,
 * a compute needs exactly 64 pushed words, the status reads busy for a few polls after a clear or a compute, and the arithmetic is the unit's golden model
 * sim/mp3_poly_model_core.h (docs/features/MP3_WINDOW_UNIT_ABI_2026-11-25.md section 6). fw2/decode/poly_hw.c reaches it through tools/mp3v2/backend_host_regs.h.
 * Build with TABLES_H naming the unit ROM tables (tools/mp3v2/backend_check.py poly_tables()). */
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <stdint.h>
#include TABLES_H
#include "mp3_poly_model_core.h"

static int32_t u_words[64];
static int u_pending, u_idx;
static long u_busy;
static short u_out[2][32];
long mera_unit_gos, mera_unit_ign;

void mera_reg_wr(uint32_t a, uint32_t v)
{
    switch (a) {
    case 0x80000100u:
        if (v & 1u) { memset(ring, 0, sizeof ring); head[0] = head[1] = 0; u_pending = 0; u_busy = 2; }
        if (v & 2u) {
            if (u_pending != 64 || u_busy != 0) { mera_unit_ign++; break; }
            push(0, u_words); push(1, u_words + 32);
            window(0, u_out[0]); window(1, u_out[1]);
            u_pending = 0; u_busy = 3; mera_unit_gos++;
        }
        break;
    case 0x80000104u:
        if (u_busy != 0 || u_pending >= 64) { mera_unit_ign++; break; }
        u_words[u_pending++] = (int32_t)v;
        break;
    case 0x80000108u: u_idx = (int)(v & 31u); break;
    default: fprintf(stderr, "write to unknown register %08x\n", a); exit(3);
    }
}

uint32_t mera_reg_rd(uint32_t a)
{
    switch (a) {
    case 0x80000110u: if (u_busy > 0) { u_busy--; return 3u; } return 1u;
    case 0x8000010Cu: return (uint32_t)(uint16_t)u_out[0][u_idx] | ((uint32_t)(uint16_t)u_out[1][u_idx] << 16);
    default: fprintf(stderr, "read of unknown register %08x\n", a); exit(3);
    }
}
