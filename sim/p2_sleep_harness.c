// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host harness of fw2/cores/sleep_core.h (sim/test_p2_sleep.py). One command per line on stdin, numbers in decimal:
 *   e seq cv bid <20 record fields>            -> the 32 words of the generation
 *   d cv bid <32 words>                        -> "seq <20 fields>" or "-"
 *   p cv bid <64 words>                        -> the newest valid generation: "seq <20 fields>" or "-"
 *   s <20 fields> <20 fields>                  -> 1 when the two records differ in anything but the position
 *   a <20 fields> cur_id cur_pos cur_started slack -> sleep_already
 *   b <20 fields> n id0 .. id(n-1)             -> sleep_rebuild of the natural queue: "pos id0 id1 .." in play order, or "-"
 * The 20 fields: started playing held repeat shuffle keep exact kind parent qpos qn seed anchor id pos volume rg_mode rate_mode sel_pitch sel_stretch. */
#include <stdio.h>
#include <string.h>
#include "sleep_core.h"
static int rd_rec(sleep_rec_t *r)
{
    unsigned long v[20];
    for (int i = 0; i < 20; i++) if (scanf("%lu", &v[i]) != 1) return 0;
    r->started = v[0]; r->playing = v[1]; r->held = v[2]; r->repeat = v[3]; r->shuffle = v[4]; r->keep = v[5]; r->exact = v[6]; r->kind = v[7]; r->parent = v[8]; r->qpos = v[9]; r->qn = v[10];
    r->seed = v[11]; r->anchor = v[12]; r->id = v[13]; r->pos = v[14]; r->volume = v[15]; r->rg_mode = v[16]; r->rate_mode = v[17]; r->sel_pitch = v[18]; r->sel_stretch = v[19];
    return 1;
}
static void pr_rec(uint32_t seq, const sleep_rec_t *r)
{
    printf("%u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u %u\n", seq, r->started, r->playing, r->held, r->repeat, r->shuffle, r->keep, r->exact, r->kind, r->parent, r->qpos, r->qn, r->seed, r->anchor, r->id, r->pos,
           r->volume, r->rg_mode, r->rate_mode, r->sel_pitch, r->sel_stretch);
}
int main(void)
{
    char c[8]; static uint16_t ids[20000]; static uint32_t w[64];
    while (scanf("%7s", c) == 1) {
        sleep_rec_t r, r2; uint32_t seq = 0, cv, bid;
        if (c[0] == 'e') { unsigned s; if (scanf("%u %u %u", &s, &cv, &bid) != 3 || !rd_rec(&r)) return 2; sleep_encode(&r, s, cv, bid, w); for (int i = 0; i < 32; i++) printf("%u%c", w[i], i == 31 ? '\n' : ' '); }
        else if (c[0] == 'd' || c[0] == 'p') {
            const int n = c[0] == 'd' ? 32 : 64; unsigned x;
            if (scanf("%u %u", &cv, &bid) != 2) return 2;
            for (int i = 0; i < n; i++) { if (scanf("%u", &x) != 1) return 2; w[i] = x; }
            const int ok = c[0] == 'd' ? sleep_decode(w, cv, bid, &r, &seq) : sleep_pick(w, cv, bid, &r, &seq);
            if (ok) pr_rec(seq, &r); else puts("-");
        }
        else if (c[0] == 's') { if (!rd_rec(&r) || !rd_rec(&r2)) return 2; printf("%d\n", sleep_differs(&r, &r2)); }
        else if (c[0] == 'a') { unsigned i, p, st, sl; if (!rd_rec(&r) || scanf("%u %u %u %u", &i, &p, &st, &sl) != 4) return 2; printf("%d\n", sleep_already(&r, i, p, st, sl)); }
        else if (c[0] == 'b') {
            unsigned n, x; queue_t q; memset(&q, 0, sizeof q);
            if (!rd_rec(&r) || scanf("%u", &n) != 1) return 2;
            for (unsigned i = 0; i < n; i++) { if (scanf("%u", &x) != 1) return 2; ids[i] = (uint16_t)x; }
            if (!sleep_rebuild(&q, ids, n, &r)) { puts("-"); continue; }
            printf("%u %u", q.pos, (unsigned)q.repeat); for (unsigned i = 0; i < n; i++) printf(" %u", ids[i]); putchar('\n');
        }
        else return 2;
    }
    return 0;
}
