// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include <stdio.h>
#include <string.h>
#include "theme_seeds.h"
#include "thememaker_core.h"
int main(void)
{
    static tm_set_t s; static uint8_t img[TM_BYTES];
    tm_load(&s, img, 0);
    char c; unsigned a, b, d; int n;
    while (scanf(" %c", &c) == 1) {
        if (c == 'N' && scanf("%u", &a) == 1) printf("%d\n", tm_new(&s, &th_builtin[a % TH_BUILTIN_N]));
        else if (c == 'D' && scanf("%u", &a) == 1) { tm_delete(&s, a); printf("%u\n", s.n); }
        else if (c == 'A' && scanf("%u %u", &a, &b) == 2) { const int r = tm_acc_add(&s.t[a], b); printf("%d %u\n", r, s.t[a].n_acc); }
        else if (c == 'R' && scanf("%u %u", &a, &b) == 2) { const int r = tm_acc_remove(&s.t[a], b); printf("%d %u\n", r, s.t[a].n_acc); }
        else if (c == 'V' && scanf("%u %u %d", &a, &b, &n) == 3) printf("%u\n", tm_acc_move(&s.t[a], b, n));
        else if (c == 'P' && scanf("%u", &a) == 1) { const tm_lch_t v = tm_to_lch((uint16_t)a); printf("%u %u %u\n", tm_mid_row(v), tm_refine_col(v), tm_refine(v, 0, tm_refine_col(v), tm_mid_row(v))); }
        else if (c == 'E' && scanf("%u", &a) == 1) {          /* copy built-in a: the copy derives the same colours as its source */
            static tm_set_t q; tm_load(&q, img, 0); (void)tm_new(&q, &th_builtin[a % TH_BUILTIN_N]); unsigned bad = 0;
            for (unsigned m = 0; m < 2; m++) for (unsigned k = 0; k < q.t[0].n_acc; k++) { tg_out_t x, y; tg_derive(&th_builtin[a % TH_BUILTIN_N], m, k, &x); tg_derive(&q.t[0], m, k, &y); bad += memcmp(&x, &y, sizeof x) != 0; }
            printf("%u\n", bad);
        }
        else if (c == 'X') {                                  /* exact: an unreadable pick is drawn as picked and a readable one is suggested */
            static tm_set_t q; tm_load(&q, img, 0); (void)tm_new(&q, &th_builtin[0]); tg_theme_t *t = &q.t[0]; tg_out_t o;
            t->m[0].acc[0] = 0x0003u; t->m[0].text = 0x0821u; tg_derive(t, 0, 0, &o);
            const uint16_t s = tm_suggest(t, 0, TM_ACC, 0);
            printf("%u %u %u %u %u\n", o.accent, o.text, s != 0x0003u, tg_contrast10(s, t->m[0].bg) >= 450u && (s & 31u) > (s >> 11) + 6u, tm_suggest(t, 0, TM_BG, 0) == t->m[0].bg);     /* and the blue one stays blue */
        }
        else if (c == 'W' && scanf("%u %u %u", &a, &b, &d) == 3) { for (unsigned k = 0; k < 8; k++) s.t[a].m[b].acc[k] = (uint16_t)(d + k); printf("0\n"); }
        else if (c == 'S') { for (unsigned i = 0; i < s.n; i++) { printf("[%s %u", s.t[i].name, s.t[i].n_acc); for (unsigned m = 0; m < 2; m++) for (unsigned k = 0; k < s.t[i].n_acc; k++) printf(" %u", s.t[i].m[m].acc[k]); printf("]"); } printf("\n"); }
        else if (c == 'L' && scanf("%u %u", &a, &b) == 2) {   /* save, damage byte a (xor b), load */
            const uint32_t n = tm_length(&s); memcpy(img, &s, n); if (a < n) img[a] ^= (uint8_t)b;
            tm_set_t r; tm_load(&r, img, n); printf("%u %u\n", r.n, r.n == s.n && !memcmp(&r, &s, n));
        }
        else if (c == 'T' && scanf("%u", &a) == 1) { s.n = s.n; const uint32_t n = tm_length(&s); memcpy(img, &s, n); tm_set_t r; tm_load(&r, img, a < n ? a : n); printf("%u\n", r.n); }
        else if (c == 'H' && scanf("%u", &a) == 1) { const tm_lch_t v = tm_to_lch((uint16_t)a); printf("%d %d %d %d %u\n", v.l, v.c, v.a, v.b, tm_from_lch(v)); }
        else if (c == 'G') { for (unsigned i = 0; i < TM_COLS * TM_ROWS; i++) printf("%u ", tm_grid(i % TM_COLS, i / TM_COLS)); printf("\n"); }
        else if (c == 'F' && scanf("%u %d", &a, &n) == 2) { const tm_lch_t v = tm_to_lch((uint16_t)a); for (unsigned i = 0; i < TM_COLS * TM_ROWS; i++) printf("%u ", tm_refine(v, n, i % TM_COLS, i / TM_COLS)); printf("\n"); }
        else if (c == 'M' && scanf("%u", &a) == 1) printf("%u\n", tm_nearest((uint16_t)a));
    }
    return 0;
}
