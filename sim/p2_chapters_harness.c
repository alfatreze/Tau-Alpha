// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host check of fw2/cores/chapters_core.h: prints "ok" / "FAIL" per property, exit 1 if any failed. */
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include "../fw2/cores/chapters_core.h"
static int bad;
static void chk(int c, const char *m) { if (!c) { printf("FAIL %s\n", m); bad++; } else printf("ok   %s\n", m); }
static uint32_t rng = 777u; static uint32_t rnd(uint32_t n) { rng ^= rng << 13; rng ^= rng >> 17; rng ^= rng << 5; return rng % n; }

/* A table of 20,000 chapters (more than the index's 16,384) with strictly rising starts per "track" and a call counter. */
#define TOT 20000u
static uint32_t tab[TOT]; static uint32_t calls;
static uint32_t st(void *c, uint32_t k) { (void)c; calls++; return tab[k]; }
static uint32_t naive(uint32_t first, uint32_t n, uint32_t pos)         /* the independent statement: a linear scan */
{
    uint32_t r = CH_NONE;
    for (uint32_t i = 0; i < n; i++) if (tab[first + i] <= pos) r = i;
    return r;
}
int main(void)
{
    uint32_t v = 100000u; for (uint32_t i = 0; i < TOT; i++) { v += 1u + rnd(100000u); tab[i] = v; }
    /* ---- the list ---- */
    chl_t c; chl_open(&c, 5, 16384u, 9, 0);
    chk(c.sel == 0 && c.top == 0, "a list opens on the first chapter");
    int inv = 1;
    for (int i = 0; i < 60000; i++) {
        const uint32_t r = rnd(6);
        if (r == 0) chl_move(&c, 1); else if (r == 1) chl_move(&c, -1); else if (r == 2) chl_page(&c, 1); else if (r == 3) chl_page(&c, -1); else if (r == 4) chl_move(&c, 1); else chl_move(&c, -1);
        if (c.sel >= c.n || c.sel < c.top || c.sel >= c.top + c.rows || c.top + c.rows > c.n) inv = 0;
    }
    chk(inv, "the selection stays inside the window and the window inside the list (60000 random moves over 16,384 chapters)");
    chl_open(&c, 0, 20, 9, 0); chl_move(&c, -1); chk(c.sel == 19 && c.top == 11, "Up on the first chapter wraps to the last");
    chl_move(&c, 1); chk(c.sel == 0 && c.top == 0, "Down on the last chapter wraps to the first");
    chl_open(&c, 0, 20, 9, 0); chl_page(&c, 1); chl_page(&c, 1); chl_page(&c, 1); chk(c.sel == 19, "a page forward stops at the last chapter");
    chl_page(&c, -1); chl_page(&c, -1); chl_page(&c, -1); chl_page(&c, -1); chk(c.sel == 0, "a page back stops at the first chapter");
    chl_open(&c, 0, 3, 9, 1); chk(c.sel == 1 && c.top == 0, "a list shorter than the window never scrolls");
    chl_open(&c, 0, 0, 9, 0); chl_move(&c, 1); chl_page(&c, 1); chk(c.sel == 0, "an empty list does nothing");
    chl_open(&c, 0, 100, 9, 57); chk(c.sel == 57 && c.sel >= c.top && c.sel < c.top + 9, "opening on a given chapter (the one playing) shows it");
    chl_open(&c, 10, 50, 9, 3); chk(chl_sel_start(&c, st, 0) == tab[13], "A plays from the selected chapter's start (first + selected)");
    { const uint8_t hc[9] = { 0, 1, 0, 0, 1, 0, 0, 0, 1 };                 /* the footer hint follows the highlighted row */
      chk(ch_hint(hc, 9, 40, 41) == 1 && ch_hint(hc, 9, 40, 44) == 1 && ch_hint(hc, 9, 40, 48) == 1, "the hint shows on a highlighted row that has chapters");
      chk(ch_hint(hc, 9, 40, 40) == 0 && ch_hint(hc, 9, 40, 42) == 0 && ch_hint(hc, 9, 40, 47) == 0, "the hint is hidden on a highlighted row without chapters, whatever the other rows hold");
      chk(ch_hint(hc, 5, 40, 44) == 1 && ch_hint(hc, 4, 40, 44) == 0, "a highlighted row beyond the rows drawn never shows it");
      chk(ch_hint(hc, 9, 40, 39) == 0 && ch_hint(hc, 0, 0, 0) == 0, "a selection above the window, or an empty list, never shows it");
      chk(ch_hint(hc, 9, 0, 1) == 1 && ch_hint(hc, 9, 1000, 1004) == 1, "it works at any scroll offset"); }
    calls = 0; chl_open(&c, 0, 16384u, 9, 0); for (int i = 0; i < 1000; i++) chl_move(&c, 1); chk(calls == 0, "moving the selection never reads the chapter table (the view asks for the nine visible rows only)");

    /* ---- which chapter is this ---- */
    int same = 1;
    for (int i = 0; i < 20000; i++) {
        const uint32_t n = 1u + rnd(400u), first = rnd(TOT - n), pos = rnd(2) ? tab[first + rnd(n)] + rnd(3) - 1u : tab[first] + rnd(tab[first + n - 1u] - tab[first] + 200000u) - 50000u;
        if (ch_find(first, n, pos, st, 0) != naive(first, n, pos)) same = 0;
    }
    chk(same, "the binary search agrees with a linear scan (20000 random tracks and positions, edges included)");
    chk(ch_find(0, 5, tab[0] - 1u, st, 0) == CH_NONE, "before the first chapter starts there is no chapter");
    chk(ch_find(0, 5, tab[0], st, 0) == 0 && ch_find(0, 5, tab[1] - 1u, st, 0) == 0 && ch_find(0, 5, tab[1], st, 0) == 1, "a chapter starts exactly at its start and ends one pair before the next");
    chk(ch_find(0, 5, 0xFFFFFFFEu, st, 0) == 4, "the last chapter runs to the end of the track");
    chk(ch_find(0, 0, 100, st, 0) == CH_NONE, "a track with no chapters has none");
    chn_t cn = { 0 }; calls = 0;
    uint32_t pos = tab[100], ok = 1;
    for (int i = 0; i < 100000 && ok; i++) {                       /* a track playing on: one search per chapter, not one per frame */
        const uint32_t k = chn_update(&cn, 7, 100, 300, pos, st, 0);
        if (k != naive(100, 300, pos)) ok = 0;
        pos += 20000u;
    }
    chk(ok, "playing on, the remembered chapter is always the right one");
    chk(calls < 300u * 16u, "playing through chapters costs a handful of reads per chapter, not per frame");
    chn_update(&cn, 7, 100, 300, tab[110], st, 0); calls = 0;
    chn_update(&cn, 7, 100, 300, tab[110] + 1u, st, 0); chn_update(&cn, 7, 100, 300, tab[110] + 2u, st, 0);
    chk(calls == 0, "inside the remembered chapter the table is not read");
    chk(chn_update(&cn, 8, 100, 300, tab[110], st, 0) == 10u && calls > 0, "another track id searches again even at the same position");
    chn_update(&cn, 9, 100, 300, tab[100] - 5u, st, 0); calls = 0;
    chk(chn_update(&cn, 9, 100, 300, tab[100] - 4u, st, 0) == CH_NONE && calls == 0, "before the first chapter the answer is remembered too");
    chk(chn_update(&cn, 9, 100, 300, tab[100], st, 0) == 0, "and it ends when the first chapter starts");
    printf(bad ? "FAILED (%d)\n" : "PASSED\n", bad);
    return bad ? 1 : 0;
}
