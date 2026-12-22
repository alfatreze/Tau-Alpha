// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "browser.h"
#include "../platform/mmio.h"
#include "../cores/browse_core.h"
#include "../stream/library.h"
#include "mp3play.h"
#include "../cores/chapters_core.h"
#include "../cores/nowplaying_core.h"
#include "ustate.h"

static const br_ops_t ops = { library_br_count, library_br_child };
static br_t b; static uint8_t inited; static browser_view_t view;

static void cp(char *d, const char *s, uint32_t cap) { uint32_t i = 0; for (; s[i] && i + 1u < cap; i++) d[i] = s[i]; d[i] = 0; }

static int track_rows(uint8_t k) { return k == BK_TRACKS_OF || k == BK_TRACKS || k == BK_TRACKS_LIST || k == BK_FAVS || k == BK_MOST || k == BK_RECENT; }

static void refresh(void)
{
    br_lv_t *l = br_cur(&b);
    static const char *const names[11] = { "LIBRARY", "ARTISTS", "ALBUMS", "ALBUMS", "TRACKS", "ALL TRACKS", "PLAYLISTS", "PLAYLIST", "FAVORITES", "MOST PLAYED", "RECENT" };
    cp(view.head, names[l->kind < 11u ? l->kind : 0u], sizeof view.head);
    view.sel = l->sel; view.top = l->top; view.count = l->count; view.depth = b.depth; view.n = 0;
    int trk = track_rows(l->kind);
    for (uint32_t i = 0; i < BROWSER_ROWS && l->top + i < l->count; i++, view.n++) {
        library_br_text(l->kind, l->parent, l->top + i, view.rows[i], sizeof view.rows[i]); view.is_track[i] = (uint8_t)trk;
        const uint32_t id = trk ? library_br_child(l->kind, l->parent, l->top + i) : 0u; uint32_t f;
        view.has_ch[i] = (uint8_t)(trk && library_chapters(id, &f)); view.is_fav[i] = (uint8_t)(trk && ustate_fav(id));
    }
    view.gen++;
}
void browser_enter(void)
{
    if (!inited) { br_init(&b, &ops, BROWSER_ROWS); inited = 1; }
    br_cur(&b)->count = library_br_count(br_cur(&b)->kind, br_cur(&b)->parent); br_fix(&b);      /* a favorite may have been set or cleared since */
    refresh();
}
int browser_key(uint32_t edge)
{
    int leave = 0;
    if (edge & KEY_DOWN) br_move(&b, 1);
    if (edge & KEY_UP) br_move(&b, -1);
    if (edge & KEY_RIGHT) br_page(&b, 1);
    if (edge & KEY_LEFT) br_page(&b, -1);
    if (edge & KEY_B) { if (!br_back(&b)) leave = 1; }
    if ((edge & KEY_Y) && chapters_open(0)) return 2;                     /* Y on a track with chapters: its CHAPTERS page */
    if (edge & KEY_A) {
        br_result_t r = br_enter(&b, &ops);
        if (r.act == BR_PLAY || r.act == BR_SHUFFLE_ALL) {
            uint32_t start = 0, n; uint16_t *qb = library_queue_buf();
            if (r.act == BR_SHUFFLE_ALL) { uint32_t seed = cycles() | 1u; n = library_build_queue(LQ_ALL_SHUFFLED, 0, 0, qb, 16384u, &start, seed); mp3play_play_queue(n, 0, LQ_ALL_NATURAL, 0, 1, seed); }
            else { n = library_build_queue(r.kind, r.parent, r.pos, qb, 16384u, &start, 0); mp3play_play_queue(n, start, r.kind, r.parent, 0, 0); }
            leave = 1;
        }
    }
    refresh();
    return leave;
}
const browser_view_t *browser_view(void) { return &view; }

/* ---- CHAPTERS ---- */
static chapters_view_t cview; static chl_t cl;
static uint32_t ch_track; static uint8_t ch_lib;       /* the track; opened from the library (ch_lib: its level and row, still the browser's current one, rebuild the queue) */
static uint32_t ch_st(void *ctx, uint32_t k) { (void)ctx; return library_chapter_start(k); }
static void ch_refresh(void) { cview.sel = cl.sel; cview.top = cl.top; cview.count = cl.n; cview.n = cl.n - cl.top < BROWSER_ROWS ? cl.n - cl.top : BROWSER_ROWS; cview.gen++; }
void chapters_row(uint32_t i, char *title, uint32_t cap, char *time)
{
    const uint32_t k = cl.first + cl.top + i, rate = library_rate(ch_track) ? library_rate(ch_track) : 44100u;
    library_chapter_title(k, title, cap);
    if (!title[0]) {                                                                         /* no title: CHAPTER n */
        uint32_t n = 0, v = cl.top + i + 1u, d = 1u; static const char w[] = "CHAPTER ";
        for (; w[n]; n++) title[n] = w[n];
        while (v / d >= 10u) d *= 10u;
        for (; d; d /= 10u) title[n++] = (char)('0' + (v / d) % 10u);
        title[n] = 0;
    }
    np_time(time, library_chapter_start(k), rate);
}
int chapters_open(uint32_t from_playing)
{
    uint32_t sel = 0, f = 0, n;
    if (from_playing) {
        const np_info_t *p = mp3play_np();
        if (!p->valid) return 0;
        ch_track = p->id; ch_lib = 0; n = library_chapters(ch_track, &f);
        if (n) { chn_t c = { 0 }; const uint32_t k = chn_update(&c, ch_track, f, n, p->pos, ch_st, 0); sel = k == CH_NONE ? 0u : k; }       /* open on the chapter that is playing */
    } else {
        br_lv_t *l = br_cur(&b);
        if (!track_rows(l->kind) || !l->count) return 0;
        ch_track = library_br_child(l->kind, l->parent, l->sel); ch_lib = 1;
        n = library_chapters(ch_track, &f);
    }
    if (!n) return 0;
    chl_open(&cl, f, n, BROWSER_ROWS, sel);
    ch_refresh();
    return 1;
}
int chapters_key(uint32_t edge)
{
    if (edge & KEY_DOWN) chl_move(&cl, 1);
    if (edge & KEY_UP) chl_move(&cl, -1);
    if (edge & KEY_RIGHT) chl_page(&cl, 1);
    if (edge & KEY_LEFT) chl_page(&cl, -1);
    if (edge & KEY_B) return 1;
    if (edge & KEY_A) {                                                                    /* play the track from this chapter */
        const uint32_t mark = chl_sel_start(&cl, ch_st, 0);
        if (ch_lib) {
            const br_lv_t *l = br_cur(&b); uint32_t start = 0; uint16_t *qb = library_queue_buf();
            const uint32_t n = library_build_queue(l->kind, l->parent, l->sel, qb, 16384u, &start, 0);
            mp3play_mark_arm(mark); mp3play_play_queue(n, start, l->kind, l->parent, 0, 0);
        } else if (lp.cur_id == ch_track) mp3play_act(MPA_PLAY_MARK, (int32_t)mark);
        return 2;
    }
    ch_refresh();
    return 0;
}
const chapters_view_t *chapters_view(void) { return &cview; }

/* Now Playing's chapter line: the track's chapter table is looked up when the track changes, the chapter again only when the position leaves the one remembered (cores/chapters_core.h). */
const char *chapters_now(void)
{
    static chn_t c = { 0xFFFFFFFFu, 0, 0, 0, 0, 0, 0 }; static uint32_t shown, vgen;
    char *const title = view.rows[BROWSER_ROWS - 1u];       /* the library list's last row as scratch: refilled when the library is entered, and Now Playing is not the library */
    const np_info_t *p = mp3play_np();
    if (!p->valid) { title[0] = 0; c.id = 0xFFFFFFFFu; return title; }
    if (p->id != c.id) { c.id = p->id; c.n = library_chapters(c.id, &c.first); c.ok = 0; shown = CH_NONE - 1u; }
    if (!c.n) { title[0] = 0; return title; }
    const uint32_t k = chn_update(&c, c.id, c.first, c.n, p->pos, ch_st, 0);
    if (k != shown || vgen != view.gen) { shown = k; vgen = view.gen; if (k == CH_NONE) title[0] = 0; else library_chapter_title(c.first + k, title, sizeof view.rows[0]); }
    return title;
}
