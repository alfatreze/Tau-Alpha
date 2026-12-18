// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")
#include "sleep_resume.h"
#include "mp3play.h"
#include "../stream/library.h"
#include "../platform/mmio.h"
#include "../platform/platform.h"
/* The registers are defined HERE, not in fw2/platform/mmio.h: the committed WebAssembly meter modules hash that header (a change would make every one of them stale). tau_soc.v: SLEEP_ENABLE. */
#define R_SLP_CTL   0x80000068u         /* read: [31] built in, [0] load_pending, [15:8] 00A0 saves, [23:16] 00A4 loads (8-bit counters); write bit 0: clear load_pending;
                                         * the read also serves as the status read after an index write */
#define R_SLP_IDX   0x800001F8u         /* word index of the record RAM (R/W); DATA steps it */
#define R_SLP_DATA  0x800001FCu         /* the word at IDX, little-endian (R/W); every access steps IDX. After writing IDX read R_SLP_CTL once before the first read (the RAM's output register) */
#ifdef P2_HOST
#define SL_COLD
#else
#define SL_COLD __attribute__((section(".cold_data")))      /* writable, in the cold image: no hot RAM */
#endif
#define SL_WRITE_MS  250u               /* the position is written this often while playing; any other change at once */
#define SL_SLACK_MS  2000u              /* a loaded record within this of the player's position means the core never stopped: nothing to apply */
SL_COLD sleep_stat_t sleep_stat = { 0 };
SL_COLD static sleep_rec_t last_rec;
SL_COLD static uint32_t inited, sleep_next, seq, t_write, have_last, n_save_prev, n_load_prev, deferred;

P2_COLD_TEXT static void blob_rd(uint32_t *w)
{
    REG_WR(R_SLP_IDX, 0u); (void)REG_RD(R_SLP_CTL);
    for (uint32_t i = 0; i < SLEEP_WORDS; i++) w[i] = REG_RD(R_SLP_DATA);
}

/* A wake: the Pocket has written the record back and asked for the load. 1 when it is handled (applied or refused), 0 when it must wait (the library is not loaded yet). */
P2_COLD_TEXT static uint32_t wake(void)
{
    uint32_t err = 0, n = 0;
    const uint32_t lib = mp3play_library(&err, &n);
    if (lib == 0u) { sleep_stat.reason = 3u; return 0u; }
    uint32_t w[SLEEP_WORDS]; sleep_rec_t r; uint32_t rseq = 0;
    blob_rd(w);
    if (lib != 1u || !sleep_pick(w, P2_CORE_VERSION, library_build_id(), &r, &rseq)) { sleep_stat.rejects++; sleep_stat.reason = lib != 1u ? 3u : 1u; return 1u; }
    sleep_stat.last_seq = rseq;
    if ((int32_t)(rseq - seq) >= 0) seq = rseq;                                    /* our next record is newer than the one just loaded, and lands in the other generation */
    uint32_t id = 0, pos = 0, st = 0, rate = 0; mp3play_sleep_now(&id, &pos, &st, &rate);
    if (sleep_already(&r, id, pos, st, rate ? rate / 1000u * SL_SLACK_MS : 96000u)) { sleep_stat.skipped++; sleep_stat.pos_delta = r.pos > pos ? r.pos - pos : pos - r.pos; return 1u; }
    if (!mp3play_sleep_apply(&r)) { sleep_stat.rejects++; sleep_stat.reason = 2u; return 1u; }
    sleep_stat.applied++; have_last = 0u;                                          /* write what the player is now, at once */
    return 1u;
}

/* The record, current: written when something but the position changed, and every SL_WRITE_MS while it plays. The older generation is the target; the sequence number then makes it the newer. */
P2_COLD_TEXT static void store(uint32_t now)
{
    sleep_rec_t r;
    if (!mp3play_sleep_get(&r)) return;
    const uint32_t running = r.started && r.playing && !r.held;
    const uint32_t due = running && (now - t_write) >= (CLK_HZ / 1000u) * SL_WRITE_MS;
    if (have_last && !sleep_differs(&r, &last_rec) && !due) return;
    uint32_t w[SLEEP_GEN_WORDS];
    seq++; sleep_encode(&r, seq, P2_CORE_VERSION, library_build_id(), w);
    REG_WR(R_SLP_IDX, (seq & 1u) * SLEEP_GEN_WORDS);
    for (uint32_t i = 0; i < SLEEP_GEN_WORDS; i++) REG_WR(R_SLP_DATA, w[i]);       /* the CRC word last: a copy taken in between fails its CRC and the other generation is used */
    last_rec = r; have_last = 1u; t_write = now; sleep_stat.writes++; sleep_stat.seq = seq;
}

P2_COLD_TEXT static void sleep_init(void)
{
    const uint32_t ctl = REG_RD(R_SLP_CTL);
    sleep_stat.present = (ctl >> 31) & 1u;
    n_save_prev = (ctl >> 8) & 0xFFu; n_load_prev = (ctl >> 16) & 0xFFu;
    sleep_next = cycles();                                                          /* due at once: a record the Pocket wrote before the CPU started is applied on the next pass */
}

P2_COLD_TEXT void sleep_service(uint32_t now)
{
    if (!inited) { inited = 1u; sleep_init(); return; }                             /* the first pass of the main loop: the library is loaded, the saved settings are applied */
    if ((int32_t)(now - sleep_next) < 0) return;                                    /* not due: the main loop calls this every pass */
    sleep_next = now + (CLK_HZ / 1000u) * SLEEP_PERIOD_MS;
    if (!sleep_stat.present) return;
    const uint32_t ctl = REG_RD(R_SLP_CTL);
    sleep_stat.saves += ((ctl >> 8) - n_save_prev) & 0xFFu; n_save_prev = (ctl >> 8) & 0xFFu;
    sleep_stat.loads += (((ctl >> 16) & 0xFFu) - n_load_prev) & 0xFFu; n_load_prev = (ctl >> 16) & 0xFFu;
    if (ctl & 1u) {
        if (wake()) REG_WR(R_SLP_CTL, 1u);                                          /* handled: clear the flag (a load that comes meanwhile sets it again) */
        else return;                                                                /* not yet: keep the flag, and do not overwrite the Pocket's record with this boot's */
    }
    store(now);
}

