// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host check of fw2/cores/cue_seg_core.h (cue tracks in the transport, docs/specs/features/library/CUE_CHAPTERS_SCOPE.md sections 5.3 and 6): prints "ok" / "FAIL" per property,
 * exit 1 if any failed. Two parts: the pure rules (plain tracks do exactly what the transport did before, stated here again independently, in 64 bits; segments are held inside themselves),
 * and a pump model that drives the real core, queue_core.h and timeline_core.h the way fw2/transport/cue_glue.c and flac_glue.c do, with random decoder frame sizes. */
#include <stdint.h>
#include <stdio.h>
#include <string.h>
#include "../fw2/cores/timeline_core.h"
#include "../fw2/cores/cue_seg_core.h"
static int bad;
static void chk(int c, const char *m) { if (!c) { printf("FAIL %s\n", m); bad++; } else printf("ok   %s\n", m); }
static uint32_t rng = 12345u; static uint32_t rnd(uint32_t n) { return q_rng(&rng) % n; }

/* ---- the library as the transport sees it: id -> {cue, start, end, file} ---- */
#define NT 16
static struct { int cue; uint32_t s, e, file; } lib[NT];
static int lk(void *c, uint32_t id, uint32_t *s, uint32_t *e) { (void)c; if (id >= NT || !lib[id].cue) return 0; *s = lib[id].s; *e = lib[id].e; return 1; }
static int same(void *c, uint32_t a, uint32_t b) { (void)c; return lib[a].file == lib[b].file; }

/* ---- the old transport's seek formulas, restated in 64 bits ---- */
static uint32_t old_rel(uint32_t cur, int32_t secs, uint32_t rate, uint32_t total)
{
    if (secs >= 0) { uint64_t t = (uint64_t)cur + (uint64_t)secs * rate; if (total && t + rate >= total) return 0u; return (uint32_t)t; }
    uint64_t d = (uint64_t)(-(int64_t)secs) * rate; return d > cur ? 0u : (uint32_t)(cur - d);
}
static uint32_t old_abs(uint32_t t, uint32_t rate, uint32_t total) { if (total && (uint64_t)t + rate >= total) return total > rate ? total - rate : 0u; return t; }

static void pure_tests(void)
{
    int plain_ok = 1;
    for (int i = 0; i < 20000; i++) {
        const uint32_t rate = 8000u + rnd(5) * 11025u, total = rnd(4) ? 1000u + rnd(rate * 4000u) : 0u, cur = rnd(total ? total : 1u << 24);
        const int32_t secs = (int32_t)rnd(121) - 60;
        cseg_t c; cseg_begin(&c, 0, 0, 0); cseg_total(&c, total);
        if (cseg_seek_rel(&c, cur, secs, rate) != old_rel(cur, secs, rate, total)) plain_ok = 0;
        const uint32_t t = rnd(rate * 4000u);
        if (cseg_seek_abs(&c, t, rate) != old_abs(t, rate, total)) plain_ok = 0;
    }
    chk(plain_ok, "a plain track seeks exactly as the transport did before (relative and absolute, 20000 random cases)");

    int in_ok = 1, nowrap = 1, abs_ok = 1;
    for (int i = 0; i < 20000; i++) {
        const uint32_t rate = 44100u, total = 600u * rate, s = rnd(300u) * rate, e = s + (5u + rnd(200u)) * rate;
        cseg_t c; cseg_begin(&c, 1, s, e); cseg_total(&c, total);
        const uint32_t cur = s + rnd(e - s); const int32_t secs = (int32_t)rnd(401) - 200;
        const uint32_t t = cseg_seek_rel(&c, cur, secs, rate), last = e - rate;
        if (t < s || t > last) in_ok = 0;
        if (secs > 0 && t < s) nowrap = 0;
        const uint32_t ta = cseg_seek_abs(&c, rnd(e - s + 100u * rate), rate);
        if (ta < s || ta > last) abs_ok = 0;
    }
    chk(in_ok, "a cue segment's relative seek stays between its start and its end minus one second");
    chk(nowrap, "a forward seek past a cue segment's end never goes to the start of the file");
    chk(abs_ok, "a cue segment's absolute seek stays inside the segment");
    { cseg_t c; cseg_begin(&c, 1, 100000u, 400000u); cseg_total(&c, 1000000u);
      chk(cseg_seek_abs(&c, 5000u, 44100u) == 105000u, "an absolute seek is relative to the track's start (the transport adds the start)");
      chk(cseg_seek_abs(&c, 299999u, 44100u) == 400000u - 44100u, "an absolute seek near the end is held one second before the segment's end");
      chk(cseg_seek_rel(&c, 110000u, -30, 44100u) == 100000u, "a backward seek before the start stops at the start");
      chk(cseg_rel(&c, 105000u) == 5000u && cseg_abs(&c, 5000u) == 105000u && cseg_rel(&c, 50u) == 0u, "absolute and relative positions convert both ways (never negative)"); }
    { cseg_t c; cseg_begin(&c, 1, 100u, 900u); cseg_total(&c, 500u);
      chk(c.lim == 500u, "a cue end past the file's end is held to the file");
      cseg_begin(&c, 1, 600u, 900u); cseg_total(&c, 500u); chk(!cseg_valid(&c), "a cue start past the file's end is invalid");
      cseg_begin(&c, 1, 100u, 0u); cseg_total(&c, 500u); chk(c.lim == 500u && cseg_valid(&c) && cseg_len(&c) == 400u, "a cue with no end runs to the file's end"); }
}

/* ---- the pump model: one file, a list of tracks in a queue, frames of random size, the transport's accounting ---- */
typedef struct { uint32_t put[NT]; uint32_t first[NT], last[NT]; int opened[NT]; uint32_t hand, reopen, acct_err, order_bad; } res_t;
static uint16_t qids[NT];
/* frames of one size; after this track opened, its successor is made non-contiguous (the queue changed after the segment's `cont` was decided) */
static uint32_t fixed_frame; static int no_cont;                                    /* MP3 under a tempo change: nothing is handed over, every segment is cut and re-opened (fw2/transport/cue_glue.c cue_repeek) */ static int sabotage = -1;

/* Plays the queue from entry 0 as the transport does: open, lead seek, decode frames, cap, account, hand over or end; returns when the queue ends. */
static void pump(uint32_t total, uint32_t n, int repeat, res_t *r, uint32_t maxframe)
{
    queue_t q; memset(&q, 0, sizeof q); queue_set(&q, qids, n); q.repeat = (uint8_t)repeat;
    tl_t tl; tl_init(&tl, 0); uint32_t gen = 1, out = 0; memset(r, 0, sizeof *r);
    for (uint32_t guard = 0; guard < 64u && q.pos < q.n; guard++) {
        const uint16_t id = queue_cur(&q); uint32_t s = 0, e = 0; const int cue = lk(0, id, &s, &e);
        cseg_t c; cseg_begin(&c, (uint32_t)cue, s, e); cseg_total(&c, total);
        if (guard) r->reopen++;
        uint32_t pos = c.start;                                       /* the lead seek: the decoder is at the segment start */
        c.pos = pos; c.cont = (uint8_t)(cseg_peek(&c, &q, lk, same, 0) && !no_cont);
        if (sabotage == (int)id) lib[id + 1].s += 1000u;
        tl_seg_t *g = tl_open(&tl, gen, pos, c.lim - pos, 0, 1, 1, 0); int open = g != 0; uint16_t cur = id; r->opened[cur] = 1; r->first[cur] = pos;
        int ended = 0;
        for (int fr = 0; !ended && pos < total && fr < 4000000; fr++) {
            uint32_t np = fixed_frame ? fixed_frame : 1u + rnd(maxframe); if (np > total - pos) np = total - pos;
            const uint32_t npa = cseg_cap(&c, c.pos, np); out += npa;
            uint32_t n2 = npa;
            for (int spin = 0; ; spin++) {                                  /* cue_account_cue */
                if (spin > 64) { r->order_bad++; ended = 1; break; }
                const uint32_t k = cseg_take(&c, n2);
                if (k) { tl_put(&tl, k); r->put[cur] += k; r->last[cur] = c.pos; n2 -= k; }
                if (!cseg_done(&c)) break;
                if (no_cont) { ended = 1; break; }                          /* cue_mp3_tempo_took: the stretcher is not handed over */
                const uint16_t nx = cseg_advance(&c, &q, lk, same, 0);
                if (nx == Q_NONE) { if (n2) { tl_put(&tl, n2); r->put[cur] += n2; } ended = 1; break; }
                if (open && tl_close(&tl)) r->acct_err++;
                gen++; r->hand++; cur = nx; r->opened[cur] = 1; r->first[cur] = c.pos;
                if (r->first[cur] != lib[cur].s || c.start != lib[cur].s) r->order_bad++;
                if (sabotage == (int)cur) lib[cur + 1].s += 1000u;
                g = tl_open(&tl, gen, c.pos, c.lim - c.pos, 0, 1, 1, 0); open = g != 0;
            }
            pos += np;
            tl_advance(&tl, out);
        }
        if (open && tl_close(&tl)) r->acct_err++;
        gen++;
        if (queue_next(&q, 1) == Q_NONE) break;
    }
}

static void model_tests(void)
{
    const uint32_t total = 3000000u; res_t r;
    memset(lib, 0, sizeof lib);
    /* an album of 6 tracks in one file, back to back */
    const uint32_t b[7] = { 0, 400000u, 900000u, 1300000u, 1900000u, 2500000u, 3000000u };
    for (int i = 0; i < 6; i++) { lib[i].cue = 1; lib[i].s = b[i]; lib[i].e = i == 5 ? 0u : b[i + 1]; lib[i].file = 1; qids[i] = (uint16_t)i; }
    for (uint32_t mf = 1; mf <= 4608u; mf *= 8u) {
        pump(total, 6, RPT_OFF, &r, mf);
        int ok = 1; for (int i = 0; i < 6; i++) if (r.put[i] != b[i + 1] - b[i]) ok = 0;
        char m[160];
        snprintf(m, sizeof m, "an album in one file (frames up to %u pairs): every track gets exactly its own pairs", mf); chk(ok, m);
        snprintf(m, sizeof m, "an album in one file (frames up to %u pairs): five hand-overs, no re-open, every segment closes exactly", mf);
        chk(r.hand == 5u && r.reopen == 0u && r.acct_err == 0u && r.order_bad == 0u, m);
    }
    { int cont = 1; for (int i = 0; i < 5; i++) { queue_t q; memset(&q, 0, sizeof q); queue_set(&q, qids, 6); q.pos = (uint32_t)i; cseg_t c; cseg_begin(&c, 1, lib[i].s, lib[i].e); cseg_total(&c, total); if (!cseg_peek(&c, &q, lk, same, 0)) cont = 0; }
      chk(cont, "each track but the last sees the next as its continuation"); }
    /* MP3 blocks (fw2/transport/mp3play.c): one decoded block is 1152 pairs (MPEG-1) or 576 (LSF), the first block of a segment starts exactly at its start (the lead seek drops what is before it) */
    for (uint32_t blk = 576u; blk <= 1152u; blk *= 2u) {
        fixed_frame = blk; pump(total, 6, RPT_OFF, &r, 0);
        int ok = 1; for (int i = 0; i < 6; i++) if (r.put[i] != b[i + 1] - b[i]) ok = 0;
        char m[160]; snprintf(m, sizeof m, "MP3 blocks of %u pairs: every cue track gets exactly its own pairs, five hand-overs, no re-open", blk);
        chk(ok && r.hand == 5u && r.reopen == 0u && r.acct_err == 0u && r.order_bad == 0u, m);
    }
    /* an MP3 played with a tempo change: the stretcher is not handed over, so every segment is cut at its end and the next is opened again */
    no_cont = 1; fixed_frame = 1152u; pump(total, 6, RPT_OFF, &r, 0);
    { int ok = 1; for (int i = 0; i < 6; i++) if (r.put[i] != b[i + 1] - b[i]) ok = 0;
      chk(ok && r.hand == 0u && r.reopen == 5u && r.acct_err == 0u, "a tempo change: each cue track puts exactly its own pairs, none is handed over, five re-opens"); }
    no_cont = 0; fixed_frame = 0;
    /* a track in the middle does not start where the previous ends: the previous is cut at its end, the next is opened again */
    lib[3].s = 1350000u;
    pump(total, 6, RPT_OFF, &r, 997u);
    chk(r.put[2] == b[3] - b[2], "a segment the next entry does not continue is cut exactly at its end");
    chk(r.hand == 4u && r.reopen == 1u, "a gap in the list is a re-open, the contiguous ones around it are hand-overs");
    chk(r.first[3] == 1350000u && r.put[3] == b[4] - 1350000u, "the track after the gap starts at its own mark");
    lib[3].s = b[3];
    /* a shuffle (or repeat) changes the next entry after the segment's continuation was decided, mid-frame: the frame that crosses the end was not cut, the excess pairs go onto the closing segment
     * (nothing is lost, nothing is attributed to the wrong track) and the timeline's accounting reports the difference (acct_bad in the firmware) */
    fixed_frame = 3777u; sabotage = 2; pump(total, 6, RPT_OFF, &r, 0);
    { const uint32_t k = (b[3] + 3776u) / 3777u, excess = k * 3777u - b[3];
      chk(excess > 0u && r.put[2] == b[3] - b[2] + excess, "a frame that crossed a segment's end after the queue changed: the excess pairs are put on the closing segment");
      chk(r.acct_err == 1u, "and the segment's accounting reports it (once)");
      uint32_t sum = 0; for (int i = 0; i < 3; i++) sum += r.put[i];
      chk(sum == k * 3777u, "no pair is lost or counted twice up to there"); }
    fixed_frame = 0; sabotage = -1; lib[3].s = b[3];
    /* the next entry is another file */
    lib[3].file = 2; pump(total, 6, RPT_OFF, &r, 1500u);
    chk(r.put[2] == b[3] - b[2] && r.reopen >= 1u, "a next entry in another file is not a continuation");
    lib[3].file = 1;
    /* a plain track after a cue track is not a continuation; a cue track with no queue entry after it ends */
    lib[3].cue = 0; pump(total, 6, RPT_OFF, &r, 800u);
    chk(r.put[2] == b[3] - b[2], "a plain next track is not a continuation (the cue track is cut at its end)");
    lib[3].cue = 1;
    { queue_t q; memset(&q, 0, sizeof q); queue_set(&q, qids, 6); q.pos = 5; cseg_t c; cseg_begin(&c, 1, lib[5].s, lib[5].e); cseg_total(&c, total); chk(!cseg_peek(&c, &q, lk, same, 0), "the last entry has no continuation");
      q.pos = 1; q.repeat = RPT_ONE; cseg_begin(&c, 1, lib[1].s, lib[1].e); cseg_total(&c, total); chk(!cseg_peek(&c, &q, lk, same, 0), "repeat-one repeats the segment: no continuation");
      q.repeat = RPT_ALL; q.pos = 5; cseg_begin(&c, 1, lib[5].s, lib[5].e); cseg_total(&c, total); chk(!cseg_peek(&c, &q, lk, same, 0), "a wrap to the first entry is not a continuation"); }
    /* a plain track in the queue: nothing changes for it */
    lib[0].cue = 0; qids[0] = 0; pump(total, 1, RPT_OFF, &r, 4608u);
    chk(r.put[0] == total && r.hand == 0u, "a plain track puts the whole file and hands nothing over");
    lib[0].cue = 1;
    /* one cue track alone: cut at its end, not at the file's */
    qids[0] = 2; pump(total, 1, RPT_OFF, &r, 4608u);
    chk(r.put[2] == b[3] - b[2] && r.acct_err == 0u, "a lone cue track ends at its own end, not the file's");
    qids[0] = 0;
    /* cue_cap on a frame that crosses the end of a segment nothing continues, and one that something does */
    { cseg_t c; cseg_begin(&c, 1, 1000u, 2000u); cseg_total(&c, 9000u); c.pos = 1900u;
      chk(cseg_cap(&c, 1900u, 4608u) == 100u, "a frame crossing a segment's end is cut there when nothing continues it");
      c.cont = 1; chk(cseg_cap(&c, 1900u, 4608u) == 4608u, "the same frame is not cut when the next entry continues the segment");
      c.cont = 0; c.pos = 2000u; chk(cseg_cap(&c, 2000u, 500u) == 0u, "nothing is staged past the end");
      cseg_t p; cseg_begin(&p, 0, 0, 0); cseg_total(&p, 9000u); chk(cseg_cap(&p, 8900u, 4608u) == 4608u, "a plain track is never cut (the decoder's own end decides)"); }
}
int main(void)
{
    pure_tests(); model_tests();
    printf(bad ? "FAILED (%d)\n" : "PASSED\n", bad);
    return bad ? 1 : 0;
}
