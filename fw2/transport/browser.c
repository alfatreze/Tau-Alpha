// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "browser.h"
#include "../platform/mmio.h"
#include "../platform/platform.h"
#include "../cores/browse_core.h"
#include "../stream/library.h"
#include "mp3play.h"
#include "../cores/chapters_core.h"
#include "../cores/nowplaying_core.h"
#include "ustate.h"

static const br_ops_t ops = { library_br_count, library_br_child };
static br_t b; static uint8_t inited; static browser_view_t view;
/* The X menu and the QUEUE tab draw through the same rows as a list. */
enum { PG_LIST, PG_MENU, PG_QUEUE };
enum { MI_NEXT, MI_ADD, MI_FAV };
static struct { uint8_t page, sel, n_items; uint16_t qsel, qtop; uint32_t sig; const char *note; char num[24]; } ui;

static void cp(char *d, const char *s, uint32_t cap) { uint32_t i = 0; for (; s[i] && i + 1u < cap; i++) d[i] = s[i]; d[i] = 0; }

static int track_rows(uint8_t k) { return k == BK_TRACKS_OF || k == BK_TRACKS || k == BK_TRACKS_LIST || k == BK_FAVS || k == BK_MOST || k == BK_RECENT; }

static void refresh(void);
static void refresh_list(void)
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
}

P2_COLD_TEXT static void title_of(uint32_t id, char *out, uint32_t cap) { char x[4], y[4]; library_meta(id, out, cap, x, sizeof x, y, sizeof y); }
P2_COLD_TEXT static void row_text(uint32_t i, const char *pre, const char *s)
{
    uint32_t n = 0;
    for (; *pre && n + 1u < sizeof view.rows[0]; pre++) view.rows[i][n++] = *pre;
    for (; *s && n + 1u < sizeof view.rows[0]; s++) view.rows[i][n++] = *s;
    view.rows[i][n] = 0; view.is_track[i] = view.has_ch[i] = view.is_fav[i] = 0;
}
/* the row the menu was opened on: its ids go to library_orig_buf() (scratch: the player rebuilds it before every use), -> how many; `track` set for a single track */
P2_COLD_TEXT static uint32_t menu_ids(int *track)
{
    br_lv_t *l = br_cur(&b); uint16_t *out = library_orig_buf(); uint32_t start = 0;
    *track = track_rows(l->kind);
    if (!l->count || l->kind == BK_HOME || l->kind == BK_ARTISTS) return 0;
    const uint32_t id = library_br_child(l->kind, l->parent, l->sel);
    if (*track) { out[0] = (uint16_t)id; return 1; }
    return library_build_queue(l->kind == BK_LISTS ? BK_TRACKS_LIST : BK_TRACKS_OF, id, 0, out, 16384u, &start, 0);
}
P2_COLD_TEXT static void refresh_menu(void)
{
    int track; const uint32_t n = menu_ids(&track);
    br_lv_t *l = br_cur(&b);
    library_br_text(l->kind, l->parent, l->sel, view.rows[BROWSER_ROWS - 1u], sizeof view.rows[0]);       /* the row's name, as the heading */
    { uint32_t i = 0; for (; view.rows[BROWSER_ROWS - 1u][i] && i + 1u < sizeof view.head; i++) view.head[i] = view.rows[BROWSER_ROWS - 1u][i]; view.head[i] = 0; }
    ui.n_items = (uint8_t)(track && n && ustate_present() ? 3u : 2u);
    row_text(0, "", "PLAY NEXT"); row_text(1, "", "ADD TO QUEUE");
    if (ui.n_items > 2u) row_text(2, "", ustate_fav(library_orig_buf()[0]) ? "UNFAVORITE" : "FAVORITE");
    view.n = ui.n_items; view.count = ui.n_items; view.sel = ui.sel; view.top = 0; view.depth = 1;
}
P2_COLD_TEXT static uint32_t queue_sig(void)
{
    const un_t *u = mp3play_upnext();
    uint32_t h = u->n * 2654435761u ^ mp3play_upnext_then();
    for (uint32_t i = ui.qtop; i < u->n && i < (uint32_t)ui.qtop + BROWSER_ROWS; i++) h = (h ^ u->id[i]) * 16777619u;
    return h;
}
P2_COLD_TEXT static void refresh_queue(void)
{
    const un_t *u = mp3play_upnext(); char t[44];
    if (ui.qsel >= u->n) ui.qsel = (uint16_t)(u->n ? u->n - 1u : 0u);
    if (ui.qsel < ui.qtop) ui.qtop = ui.qsel;
    if (ui.qsel >= ui.qtop + BROWSER_ROWS - 1u) ui.qtop = (uint16_t)(ui.qsel - (BROWSER_ROWS - 2u));     /* one row is kept for "THEN" */
    { static const char q[] = "UP NEXT"; uint32_t i = 0; for (; q[i]; i++) view.head[i] = q[i]; view.head[i] = 0; }
    uint32_t r = 0;
    for (uint32_t i = ui.qtop; i < u->n && r < BROWSER_ROWS - 1u; i++, r++) { title_of(u->id[i], t, sizeof t); row_text(r, "", t); }
    if (!u->n) row_text(r++, "", "NOTHING QUEUED: X ON A TRACK");
    const uint32_t then = mp3play_upnext_then();
    if (then != 0xFFFFFFFFu && r < BROWSER_ROWS) { title_of(then, t, sizeof t); row_text(r++, "THEN: ", t); }
    view.n = r; view.count = u->n; view.sel = u->n ? ui.qsel : 0xFFFFFFFFu; view.top = ui.qtop; view.depth = 1;
    ui.sig = queue_sig();
}
static void refresh(void)
{
    if (ui.page == PG_MENU) refresh_menu();
    else if (ui.page == PG_QUEUE) refresh_queue();
    else refresh_list();
    if (ui.note) { uint32_t i = 0; for (; ui.note[i] && i + 1u < sizeof view.head; i++) view.head[i] = ui.note[i]; view.head[i] = 0; }
    view.page = ui.page;
    view.gen++;
}
/* "ADDED 12 TRACKS" */
P2_COLD_TEXT static void note_added(uint32_t n, int next)
{
    if (!n) { ui.note = "QUEUE FULL (256)"; return; }
    if (n == 1u) { ui.note = next ? "PLAYING NEXT" : "ADDED TO QUEUE"; return; }
    char *o = ui.num; const char *a = "ADDED "; while (*a) *o++ = *a++;
    char d[6]; uint32_t k = 0; do { d[k++] = (char)('0' + n % 10u); n /= 10u; } while (n);
    while (k) *o++ = d[--k];
    a = " TRACKS"; while (*a) *o++ = *a++; *o = 0;
    ui.note = ui.num;
}
P2_COLD_TEXT static void menu_key(uint32_t edge)
{
    if (edge & KEY_DOWN) ui.sel = (uint8_t)((ui.sel + 1u) % ui.n_items);
    if (edge & KEY_UP) ui.sel = (uint8_t)((ui.sel + ui.n_items - 1u) % ui.n_items);
    if (edge & (KEY_B | KEY_X)) ui.page = PG_LIST;
    if (edge & KEY_A) {
        int track; const uint32_t n = menu_ids(&track);
        ui.page = PG_LIST;
        if (!n) return;
        if (ui.sel == MI_FAV) { const int f = ustate_fav_toggle(library_orig_buf()[0]); ui.note = f < 0 ? "FAVORITES NOT AVAILABLE" : f ? "FAVORITE" : "REMOVED FROM FAVORITES"; }
        else note_added(mp3play_upnext_add(library_orig_buf(), n, ui.sel == MI_NEXT), ui.sel == MI_NEXT);
    }
}
/* 1 = a track was started (leave to Now Playing) */
P2_COLD_TEXT static int queue_key(uint32_t edge, int sel)
{
    const uint32_t n = mp3play_upnext()->n;
    if (edge & (KEY_B | KEY_L1 | KEY_R1)) { ui.page = PG_LIST; return 0; }
    if (!n) return 0;
    if (edge & KEY_UP)   { if (sel) ui.qsel = (uint16_t)mp3play_upnext_edit(UNE_UP, ui.qsel); else ui.qsel = (uint16_t)(ui.qsel ? ui.qsel - 1u : n - 1u); }
    if (edge & KEY_DOWN) { if (sel) ui.qsel = (uint16_t)mp3play_upnext_edit(UNE_DOWN, ui.qsel); else ui.qsel = (uint16_t)(ui.qsel + 1u < n ? ui.qsel + 1u : 0u); }
    if (edge & KEY_X) (void)mp3play_upnext_edit(sel ? UNE_CLEAR : UNE_REMOVE, ui.qsel);
    if (edge & KEY_A) { mp3play_upnext_play(ui.qsel); return 1; }
    return 0;
}
void browser_enter(void)
{
    if (!inited) { br_init(&b, &ops, BROWSER_ROWS); inited = 1; }
    if (ui.page == PG_MENU) ui.page = PG_LIST;
    ui.note = 0;
    br_cur(&b)->count = library_br_count(br_cur(&b)->kind, br_cur(&b)->parent); br_fix(&b);      /* a favorite may have been set or cleared since */
    refresh();
}
int browser_key(uint32_t edge)
{
    int leave = 0;
    const int sel = (REG_RD(R_INPUT) & KEY_SELECT) != 0;                                     /* Select held: the second meaning of a key */
    ui.note = 0;
    if (ui.page == PG_MENU) { menu_key(edge); refresh(); return 0; }
    if (ui.page == PG_QUEUE) { leave = queue_key(edge, sel); refresh(); return leave; }
    if (edge & (KEY_L1 | KEY_R1)) { ui.page = PG_QUEUE; ui.qsel = ui.qtop = 0; refresh(); return 0; }
    if (edge & KEY_X) {
        int track; const uint32_t n = menu_ids(&track);
        if (n && sel && track) { const int f = ustate_fav_toggle(library_orig_buf()[0]); ui.note = f < 0 ? "FAVORITES NOT AVAILABLE" : f ? "FAVORITE" : "REMOVED FROM FAVORITES"; }
        else if (n && !sel) { ui.page = PG_MENU; ui.sel = 0; }
        refresh(); return 0;
    }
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
const browser_view_t *browser_view(void)
{
    if (ui.page == PG_QUEUE && queue_sig() != ui.sig) refresh();                             /* a track ended: the list moved on */
    return &view;
}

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
