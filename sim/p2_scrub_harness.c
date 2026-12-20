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

/* ---- the Left/Right keys: a simulated pad, 16 ms passes, 100 cycles per ms ---- */
enum { KL = 1, KR = 2, KS = 4 };
typedef struct { scrub_keys_t g; uint32_t now, keys, taps, commits, last_commit, shows, last_show, tap_key, free_keys; scrub_np_t np; uint32_t step_ms; } sim_t;
static void sim_init(sim_t *m, uint32_t now0, uint32_t pos_s)
{
    *m = (sim_t){ 0 }; m->now = now0; m->free_keys = 1u; m->step_ms = 30000u;
    m->np = (scrub_np_t){ 1u, pos_s * 44100u, 240u * 44100u, 44100u, 7u };
}
static void sim_pass(sim_t *m, uint32_t keys)
{
    const uint32_t edge = keys & ~m->keys, rel = m->keys & ~keys; m->keys = keys; m->now += 1600u;
    const scrub_out_t o = scrub_keys(&m->g, keys, edge, rel, m->now, 100u, m->free_keys && !(keys & KS), KL | KR, KR, &m->np, m->step_ms);
    if (o.tap) { m->taps++; m->tap_key = o.tap; }
    if (o.commit) { m->commits++; m->last_commit = o.pairs; }
    if (o.show) { m->shows++; m->last_show = o.pairs; }
}
static void sim_hold(sim_t *m, uint32_t keys, uint32_t ms) { for (uint32_t t = 0; t < ms; t += 16u) sim_pass(m, keys); }
static void key_tests(void)
{
    sim_t m; const uint32_t at130 = scrub_ms_to_pairs(130000u, 44100u), at70 = scrub_ms_to_pairs(70000u, 44100u);
    sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 200u); sim_pass(&m, 0u);
    chk(m.taps == 1u && m.tap_key == KR && !m.commits && !m.shows, "a tap (200 ms) changes track: no scrub, no seek");
    sim_init(&m, 1000u, 100u); sim_hold(&m, KL, 380u); sim_pass(&m, 0u);
    chk(m.taps == 1u && !m.commits, "released before 400 ms is still a tap");
    sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 700u); const uint32_t shows_before = m.shows; sim_pass(&m, 0u);
    chk(m.commits == 1u && !m.taps && m.last_commit == at130, "a hold of 0.7 s seeks ONE step forward (30 s) at the release, no track change");
    chk(shows_before > 0u && m.last_show == at130, "the step jump is shown while the key is down");
    sim_init(&m, 1000u, 100u); sim_hold(&m, KL, 700u); sim_pass(&m, 0u);
    chk(m.commits == 1u && m.last_commit == at70, "a short hold on Left steps back");
    sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 3000u); sim_pass(&m, 0u);
    chk(m.commits == 1u && !m.taps && m.last_commit > scrub_ms_to_pairs(150000u, 44100u) && m.last_commit <= scrub_ms_to_pairs(179000u, 44100u), "a 3 s hold on Right seeks once, further than the step, and not past the end minus 1 s");
    sim_init(&m, 1000u, 100u); sim_hold(&m, KL, 3000u); sim_pass(&m, 0u);
    chk(m.commits == 1u && m.last_commit < at70 && m.last_commit < scrub_ms_to_pairs(66000u, 44100u), "a 3 s hold on Left seeks once, further back than the step");
    { sim_init(&m, 1000u, 100u); uint32_t prev = 0u; int ok2 = 1; sim_hold(&m, KR, 600u); for (int i = 0; i < 120; i++) { sim_pass(&m, KR); if (m.last_show < prev) ok2 = 0; prev = m.last_show; } chk(ok2 && prev > at130, "the shown position never falls while Right is held and rises after the delay"); }
    sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 300u); sim_hold(&m, KR | KS, 300u); sim_hold(&m, KS, 100u); sim_pass(&m, 0u);
    chk(!m.taps && !m.commits && !m.shows, "Select pressed during a hold cancels it: no tap, no seek");
    sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 1500u); sim_hold(&m, KR | KS, 100u); sim_pass(&m, KS); sim_pass(&m, 0u);
    chk(!m.commits && !m.taps, "Select pressed in the middle of a scrub cancels it: nothing is sought");
    { sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 1500u); sim_pass(&m, KS); sim_pass(&m, 0u); chk(!m.commits && !m.taps, "Right released in the same pass Select goes down: no seek, no track change"); }
    { sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 1500u); m.np.gen = 8u; sim_pass(&m, 0u); chk(!m.commits && !m.taps, "the track changes in the very pass Right is released: no seek into the new track"); }
    { sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 1500u); m.np.gen = 8u; sim_hold(&m, KR, 100u); sim_pass(&m, 0u); chk(!m.commits && !m.taps, "a track change under the scrub drops it: no seek into the new track, no track change"); }
    { sim_init(&m, 1000u, 100u); m.np.total = 0u; sim_hold(&m, KR, 1500u); sim_pass(&m, 0u); chk(!m.commits && !m.taps && !m.shows, "a track of unknown length cannot scrub, and a hold is not a tap"); }
    { sim_init(&m, 1000u, 100u); m.np.valid = 0u; sim_hold(&m, KR, 1500u); sim_pass(&m, 0u); chk(!m.commits && !m.taps && !m.shows, "with no valid track nothing scrubs or taps"); }
    { sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 1000u); m.free_keys = 0u; sim_hold(&m, KR, 100u); m.free_keys = 1u; sim_pass(&m, 0u); chk(!m.commits && !m.taps, "leaving Now Playing mid-scrub cancels it"); }
    sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 1000u); sim_hold(&m, KR | KL, 500u); sim_hold(&m, KR, 100u); sim_pass(&m, 0u);
    chk(m.commits == 1u && !m.taps, "the other direction pressed during a scrub is ignored: still one seek, at the Right release");
    sim_init(&m, 1000u, 100u); sim_hold(&m, KR, 700u); sim_pass(&m, 0u); sim_hold(&m, KL, 200u); sim_pass(&m, 0u);
    chk(m.commits == 1u && m.taps == 1u && m.tap_key == KL, "after a scrub the next tap works (the key state is clean)");
    sim_init(&m, 0xFFFFFF00u, 100u); sim_hold(&m, KR, 700u); sim_pass(&m, 0u);
    chk(m.commits == 1u && m.last_commit == at130, "a cycle counter that wraps mid-hold changes nothing");
    sim_init(&m, 1000u, 100u); sim_pass(&m, 0u); sim_hold(&m, 0u, 500u);
    chk(!m.taps && !m.commits && !m.shows, "no key, no events");
}
static void total_tests(void)
{
    chk(scrub_total_est(1000u, 284u, 44100u) == 1000u, "the decoder's own length wins over the library's");
    chk(scrub_total_est(0u, 284u, 44100u) == 284u * 44100u, "no decoder length: the library's seconds times the rate");
    chk(scrub_total_est(0u, 0u, 44100u) == 0u && scrub_total_est(0u, 284u, 0u) == 0u, "unknown seconds or rate: still unknown");
    chk(scrub_total_est(0u, 65535u, 48000u) == 65535u * 48000u, "the longest length the index holds at the highest MP3 rate fits 32 bits");
    chk(scrub_total_est(0u, 3u * 3600u, 48000u) == 10800u * 48000u, "a 3 hour book at 48 kHz stays exact");
}
static void hold_tests(void)
{
    scrub_hold_t h; const uint32_t ms = 1000u, rate = 44100u;                       /* 1 cycle = 1 ms: cyc_ms 1 */
    scrub_hold_start(&h, 100u * rate, 5u, 0u);
    chk(scrub_hold_active(&h, 40u * rate, rate, 5u, 10u * ms / ms, 1u), "after the release the target stays shown while the heard position is still the old one");
    chk(scrub_hold_active(&h, 40u * rate, rate, 5u, 2900u, 1u), "and still at 2.9 s");
    chk(!scrub_hold_active(&h, 40u * rate, rate, 5u, 3100u, 1u) && !h.on, "a seek that never lands is given up after 3 s");
    scrub_hold_start(&h, 100u * rate, 5u, 0u);
    chk(!scrub_hold_active(&h, 99u * rate, rate, 5u, 500u, 1u), "it ends when the heard position has reached the target (within 2 s)");
    scrub_hold_start(&h, 100u * rate, 5u, 0u);
    chk(!scrub_hold_active(&h, 101u * rate, rate, 5u, 500u, 1u), "also when it is just past the target");
    scrub_hold_start(&h, 100u * rate, 5u, 0u);
    chk(!scrub_hold_active(&h, 40u * rate, rate, 6u, 100u, 1u), "a track change ends it");
    scrub_hold_start(&h, 100u * rate, 5u, 0xFFFFFF00u);
    chk(scrub_hold_active(&h, 40u * rate, rate, 5u, 0xFFFFFF00u + 1000u, 1u), "a cycle counter that wraps mid-hold changes nothing");
    scrub_hold_start(&h, 100u * rate, 5u, 0u); scrub_hold_stop(&h);
    chk(!scrub_hold_active(&h, 40u * rate, rate, 5u, 10u, 1u), "a new scrub stops the hold");
}
int main(void)
{
    key_tests();
    hold_tests();
    total_tests();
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
    { scrub_t s; scrub_begin(&s, 100000u, 240000u, 1u, 30000u); chk(scrub_pos(&s) == 130000u, "begin forward jumps by the step");
      scrub_begin(&s, 100000u, 240000u, 0u, 30000u); chk(scrub_pos(&s) == 70000u, "begin backward jumps by the step");
      scrub_begin(&s, 10000u, 240000u, 0u, 30000u); chk(scrub_pos(&s) == 0u, "a backward step past the start parks at 0");
      scrub_begin(&s, 230000u, 240000u, 1u, 30000u); chk(scrub_pos(&s) == 239000u, "a forward step past the end parks 1 s before it (no wrap)");
      scrub_begin(&s, 20000u, 70000u, 1u, 30000u); chk(scrub_pos(&s) == 28750u, "a 70 s track jumps by one eighth of it (8.75 s), not the 30 s step");
      scrub_begin(&s, 20000u, 70000u, 0u, 30000u); chk(scrub_pos(&s) == 11250u, "the cap applies backward too");
      scrub_begin(&s, 5000u, 20000u, 1u, 30000u); chk(scrub_pos(&s) == 8000u, "the cap never goes below 3 s (a 20 s track jumps 3 s)");
      scrub_begin(&s, 100000u, 240000u, 1u, 30000u); chk(scrub_pos(&s) == 130000u, "a 4 minute track keeps the full 30 s step");
      scrub_begin(&s, 0u, 3600000u, 1u, 120000u); chk(scrub_pos(&s) == 120000u, "a 1 hour track keeps the 120 s step");
      scrub_begin(&s, 20000u, 70000u, 1u, 5000u); chk(scrub_pos(&s) == 25000u, "a step below the cap is unchanged");
      scrub_begin(&s, 100000u, 240000u, 1u, 10000u); const uint32_t p = hold(&s, SCRUB_DELAY_MS, 16u);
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
