// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host check of fw2/cores/scrub_core.h: prints "ok" / "FAIL" per property; exit 1 if any failed. Float is used here only, as the independent statement of the speed curve. */
#include <math.h>
#include <stdint.h>
#include <stdio.h>
#include "../fw2/cores/scrub_core.h"
static int bad;
static void chk(int c, const char *m) { if (!c) { printf("FAIL %s\n", m); bad++; } else printf("ok   %s\n", m); }
/* hold a key from the begin for `ms` real milliseconds in ticks of `dt`; returns the position */
static uint32_t hold(scrub_t *s, uint32_t ms, uint32_t dt) { uint32_t p = s->pos; for (uint32_t t = 0; t < ms; t += dt) p = scrub_tick(s, dt < ms - t ? dt : ms - t); return p; }
/* real ms from the begin until the position reaches the clamp (forward from 0, or backward from the end) at 16 ms ticks; 0 if never within 60 s */
static uint32_t cross_ms(uint32_t total, uint32_t dir)
{
    scrub_t s; scrub_begin(&s, dir ? 0u : scrub_last(total), total, dir, 0u);
    const uint32_t goal = dir ? scrub_last(total) : 0u;
    for (uint32_t t = 16u; t < 60000u; t += 16u) if (scrub_tick(&s, 16u) == goal) return t;
    return 0u;
}
int main(void)
{
    const uint32_t lens[] = { 500u, 5000u, 20000u, 120000u, 180000u, 600000u, 3600000u, 10800000u, 36000000u, 360000000u };
    int ok;
    /* the top speed: length / 8, floor 10 s/s, cap 8000 s/s */
    chk(scrub_vmax(500u) == SCRUB_VFLOOR && scrub_vmax(60000u) == SCRUB_VFLOOR && scrub_vmax(120000u) == 15000u && scrub_vmax(10800000u) == 1350000u && scrub_vmax(0xF0000000u) == SCRUB_VCAP, "top speed is length/8 within the floor and the cap");
    /* the curve against an independent float statement: vmin * 2^(t*octs/T), clamped to vmax, within 3 % */
    ok = 1;
    for (unsigned i = 0; i < sizeof lens / sizeof lens[0]; i++) {
        scrub_t s; scrub_begin(&s, 0u, lens[i], 1u, 0u);
        for (uint32_t t = 0; t <= SCRUB_RAMP_MS + 500u; t += 7u) {
            const int octs_ref = s.vmax <= 2u * SCRUB_VMIN ? 1 : (int)ceil(log2((double)s.vmax / SCRUB_VMIN) - 1e-9); if (s.octs != octs_ref) { ok = 0; printf("   len %u octs %d want %d\n", lens[i], s.octs, octs_ref); break; }
            double want = SCRUB_VMIN * pow(2.0, (double)t * s.octs / SCRUB_RAMP_MS); if (want > s.vmax) want = s.vmax; if (t >= SCRUB_RAMP_MS) want = s.vmax;
            const double got = scrub_speed(&s, t);
            if (fabs(got - want) > 0.03 * want + 1.0) { ok = 0; printf("   len %u t %u got %.0f want %.0f\n", lens[i], t, got, want); break; }
        }
    }
    chk(ok, "speed follows vmin * 2^(t*octs/T) within 3 %, ends at the top speed");
    ok = 1;
    for (unsigned i = 0; i < sizeof lens / sizeof lens[0]; i++) {
        scrub_t s; scrub_begin(&s, 0u, lens[i], 1u, 0u); uint32_t prev = 0u;
        for (uint32_t t = 0; t <= SCRUB_RAMP_MS + 2000u; t++) { const uint32_t v = scrub_speed(&s, t); if (v < prev || v > s.vmax || (t == 0u && v != SCRUB_VMIN)) ok = 0; prev = v; }
    }
    chk(ok, "speed starts at vmin, never falls, never exceeds the top speed");
    /* the step jump: at the begin, clamped, and a short hold moves nothing more */
    { scrub_t s; scrub_begin(&s, 100000u, 180000u, 1u, 30000u); chk(scrub_pos(&s) == 130000u, "begin forward jumps by the step");
      scrub_begin(&s, 100000u, 180000u, 0u, 30000u); chk(scrub_pos(&s) == 70000u, "begin backward jumps by the step");
      scrub_begin(&s, 10000u, 180000u, 0u, 30000u); chk(scrub_pos(&s) == 0u, "a backward step past the start parks at 0");
      scrub_begin(&s, 170000u, 180000u, 1u, 30000u); chk(scrub_pos(&s) == 179000u, "a forward step past the end parks 1 s before it (no wrap)");
      scrub_begin(&s, 100000u, 180000u, 1u, 10000u); const uint32_t p = hold(&s, SCRUB_DELAY_MS, 16u);
      chk(p == 110000u, "nothing moves during the delay after the begin (a short hold is a pure step)");
      chk(hold(&s, 2000u, 16u) > 110000u + 5000u, "after the delay it moves"); }
    /* direction and clamps over long holds */
    ok = 1;
    for (unsigned i = 0; i < sizeof lens / sizeof lens[0]; i++) {
        scrub_t s; scrub_begin(&s, lens[i] / 2u, lens[i], 1u, 0u); uint32_t prev = scrub_pos(&s);
        for (int n = 0; n < 2000; n++) { const uint32_t p = scrub_tick(&s, 16u); if (p < prev || p > scrub_last(lens[i])) ok = 0; prev = p; }
        scrub_begin(&s, lens[i] / 2u, lens[i], 0u, 0u); prev = scrub_pos(&s);
        for (int n = 0; n < 2000; n++) { const uint32_t p = scrub_tick(&s, 16u); if (p > prev) ok = 0; prev = p; }
    }
    chk(ok, "forward never falls and stops at the end minus 1 s; backward never rises and stops at 0");
    { scrub_t s; scrub_begin(&s, 0u, 500u, 1u, 10000u); chk(scrub_pos(&s) == 0u && hold(&s, 5000u, 16u) == 0u, "a track shorter than 1 s stays at 0"); }
    /* the crossing time: the whole track in a bounded time, short tracks not instantly */
    ok = 1; uint32_t worst = 0u;
    for (unsigned i = 0; i < sizeof lens / sizeof lens[0]; i++) { if (lens[i] < 60000u || scrub_vmax(lens[i]) == SCRUB_VCAP) continue;      /* (a 100 hour track hits the speed cap: its crossing is length / cap) */ const uint32_t a = cross_ms(lens[i], 1u), b = cross_ms(lens[i], 0u); if (!a || !b || a > 14000u || b > 14000u) { ok = 0; printf("   len %u fwd %u back %u\n", lens[i], a, b); } if (a > worst) worst = a; }
    chk(ok, "every track of a minute or more is crossed end to end in under 14 s of holding");
    chk(cross_ms(120000u, 1u) > 4000u && cross_ms(180000u, 1u) > 5000u, "a 2 or 3 minute track is not crossed in a flash (over 4 s, over 5 s)");
    chk(cross_ms(10800000u, 1u) > 5000u, "a 3 hour book is not crossed in a flash either");
    /* the result does not depend on the tick rate (a slow frame or a fast one) */
    ok = 1;
    for (unsigned i = 3; i < sizeof lens / sizeof lens[0]; i++) {
        scrub_t a, b, c; scrub_begin(&a, 0u, lens[i], 1u, 0u); scrub_begin(&b, 0u, lens[i], 1u, 0u); scrub_begin(&c, 0u, lens[i], 1u, 0u);
        const uint32_t pa = hold(&a, 3500u, 8u), pb = hold(&b, 3500u, 40u), pc = hold(&c, 3500u, 100u);
        const double d = fabs((double)pa - pb), e = fabs((double)pa - pc);
        if (d > 0.02 * pa + 50.0 || e > 0.04 * pa + 100.0) { ok = 0; printf("   len %u: %u %u %u\n", lens[i], pa, pb, pc); }
    }
    chk(ok, "8, 40 and 100 ms ticks land within 2-4 % of each other");
    { scrub_t a, b; scrub_begin(&a, 0u, 3600000u, 1u, 0u); scrub_begin(&b, 0u, 3600000u, 1u, 0u); hold(&a, 2000u, 16u); hold(&b, 2000u, 16u);
      (void)scrub_tick(&a, 10000u); (void)scrub_tick(&b, SCRUB_DT_MAX);
      chk(scrub_pos(&a) == scrub_pos(&b), "a tick of 10 s counts as 250 ms (one stalled frame cannot throw the position)"); }
    { scrub_t s; scrub_begin(&s, 0u, 360000000u, 1u, 0u); chk(cross_ms(360000000u, 1u) > 40000u && s.vmax == SCRUB_VCAP, "a 100 hour track is held to the speed cap (about 45 s end to end)"); }
    /* the fractional carry: 1 ms ticks add up to the integral of the speed (a truncated product per tick would lose about a sixth) */
    { scrub_t s; scrub_begin(&s, 0u, 3600000u, 1u, 0u); hold(&s, SCRUB_DELAY_MS, 20u); const uint32_t p0 = scrub_pos(&s); double ideal = 0.0;
      for (uint32_t t = 0; t < 500u; t++) { ideal += scrub_speed(&s, t) / 1000.0; (void)scrub_tick(&s, 1u); }
      const double moved = (double)scrub_pos(&s) - p0; chk(fabs(moved - ideal) < 0.012 * ideal + 2.0, "1 ms ticks add up to the integral of the speed (the carry keeps sub-millisecond movement)"); }
    /* ms -> pairs */
    chk(scrub_ms_to_pairs(1500u, 44100u) == 66150u && scrub_ms_to_pairs(0u, 48000u) == 0u && scrub_ms_to_pairs(1u, 44100u) == 44u && scrub_ms_to_pairs(10800000u, 48000u) == 518400000u && scrub_ms_to_pairs(999u, 8000u) == 7992u, "ms to pairs is exact, and 3 h at 48 kHz does not overflow");
    /* the one-slot request */
    { seek_req_t r = {0}; uint32_t t = 0u;
      chk(seek_req_take(&r, 1u, &t) == 0, "nothing pending, nothing taken");
      seek_req_post(&r, 111u); chk(seek_req_take(&r, 0u, &t) == 0, "not ready: it waits"); chk(seek_req_take(&r, 1u, &t) == 1 && t == 111u, "ready: it is taken once");
      chk(seek_req_take(&r, 1u, &t) == 0, "and not again");
      seek_req_post(&r, 1u); seek_req_post(&r, 2u); seek_req_post(&r, 3u); chk(seek_req_take(&r, 1u, &t) == 1 && t == 3u && seek_req_take(&r, 1u, &t) == 0, "the latest request wins, older ones are replaced");
      seek_req_post(&r, 5u); int n = 0, last = 0; for (; n < 1000; n++) { last = seek_req_take(&r, 0u, &t); if (last) break; }
      chk(last == -1 && n == (int)SEEK_REQ_TRIES, "a request that never gets ready is dropped after SEEK_REQ_TRIES polls");
      seek_req_post(&r, 7u); for (int k = 0; k < (int)SEEK_REQ_TRIES; k++) (void)seek_req_take(&r, 0u, &t); chk(seek_req_take(&r, 1u, &t) == 1 && t == 7u, "ready on the last allowed poll still sends it");
      seek_req_post(&r, 8u); for (int k = 0; k < 100; k++) (void)seek_req_take(&r, 0u, &t); seek_req_post(&r, 9u); for (int k = 0; k < 150; k++) (void)seek_req_take(&r, 0u, &t); chk(seek_req_take(&r, 1u, &t) == 1 && t == 9u, "a new post restarts the wait"); }
    return bad != 0;
}
