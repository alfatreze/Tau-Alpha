// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host build of the player's statistics: the real fw2/transport/ustate.c (and cores/stats_core.h) over a RAM model of the slot and a scripted player. Commands on stdin:
 *   "lib TRACKS SECS" the library (every track SECS long) | "clock EPOCH" (0 = no clock) | "play ID MS" hear track ID from its start for MS | "go MS" hear on | "seek SECS" | "pause MS" |
 *   "top R" -> "T ids..." | "totals" -> "S listened played" | "dump FILE" the slot's 128 KiB */
#define P2_HOST 1
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint64_t ms_now; static uint32_t epoch;
static uint32_t reg_rd(uint32_t a) { if (a == 0x800000A0u) return 1u << 31; if (a == 0x800001C4u) return epoch ? 1u : 0u; if (a == 0x800001C8u) return epoch; return 0; }
#define REG_RD(a) reg_rd(a)
#define REG_WR(a, v) do { (void)(a); (void)(v); } while (0)
static uint32_t slot[32768], scratch[256];
#define US_PSRAM ((volatile uint32_t *)slot)
#define ST_IDS ((volatile uint16_t *)scratch)
#define ST_KEYS ((volatile uint32_t *)(scratch + 64))
#define ST_RUN_AT (scratch + 128)
static uint8_t ulbuf[10156];
#define UL_BUF ulbuf
#include "../fw2/platform/mmio.h"
#include "../fw2/platform/platform.h"
#include "../fw2/transport/mp3play.h"
#define cycles() ((uint32_t)(ms_now * (CLK_HZ / 1000u)))
#include "../fw2/transport/ustate.c"
static np_info_t np; static uint32_t n_tracks, secs;
const np_info_t *mp3play_np(void) { return &np; }
uint32_t library_build_id(void) { return 0x1234u; }
uint64_t library_track_key(uint32_t id) { return 0x1000u + id; }
uint32_t library_secs(uint32_t id) { (void)id; return secs; }
static void hear(uint32_t ms) { for (uint32_t t = 0; t < ms; t += 100u) { ms_now += 100u; if (np.playing && !np.held) np.pos += np.rate / 10u; ustate_tick(); } }
int main(void)
{
    char c[16]; unsigned a, b;
    np.rate = 44100u; ustate_boot();
    while (scanf("%15s", c) == 1) {
        if (!strcmp(c, "lib") && scanf("%u %u", &a, &b) == 2) { n_tracks = a; secs = b; }
        else if (!strcmp(c, "clock") && scanf("%u", &a) == 1) epoch = a;
        else if (!strcmp(c, "play") && scanf("%u %u", &a, &b) == 2) { np.valid = 1; np.id = a; np.pos = 0; np.playing = 1; np.held = 0; hear(b); }
        else if (!strcmp(c, "go") && scanf("%u", &a) == 1) { np.held = 0; hear(a); }
        else if (!strcmp(c, "seek") && scanf("%u", &a) == 1) np.pos = a * np.rate;
        else if (!strcmp(c, "pause") && scanf("%u", &a) == 1) { np.held = 1; hear(a); }
        else if (!strcmp(c, "top") && scanf("%u", &a) == 1) { const volatile uint16_t *ids; const uint32_t n = ustate_top((int)a, n_tracks, &ids); printf("T"); for (uint32_t i = 0; i < n; i++) printf(" %u", ids[i]); printf("\n"); }
        else if (!strcmp(c, "totals")) { uint32_t l = 0, p = 0; const int ok = ustate_totals(n_tracks, &l, &p); printf("S %d %u %u\n", ok, l, p); }
        else if (!strcmp(c, "dump")) { char f[512]; if (scanf("%511s", f) == 1) { FILE *o = fopen(f, "wb"); fwrite(slot, 1, sizeof slot, o); fclose(o); } }
        else return 2;
    }
    return 0;
}
