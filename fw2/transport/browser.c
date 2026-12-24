// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "../cores/trstr_core.h"
#include "browser.h"
#include "../platform/mmio.h"
#include "../platform/platform.h"
#include "../cores/browse_core.h"
#include "../stream/library.h"
#include "mp3play.h"
#include "../cores/chapters_core.h"
#include "../cores/nowplaying_core.h"
#include "ustate.h"
#define UL_FN P2_COLD_TEXT static __attribute__((unused))
#include "../cores/uplist_core.h"

static br_t b; static uint8_t inited; static browser_view_t view;
/* NOW PLAYING, Home's first row: there while a track is loaded (np valid). id/kind/parent: what it was worked out for; pos (from 1, 0 = the track is not in that list: it came from Up next) of n */
static struct { uint32_t id, parent; uint16_t pos, n; uint8_t kind, on, run; } now;
static uint16_t home_n[8];                                                     /* the counts beside Home's items, read when Home opens (MOST and RECENT walk every track) */
/* the library's levels with the NOW PLAYING row in front of Home's */
P2_COLD_TEXT static uint32_t lv_count(uint8_t kind, uint32_t parent) { const uint32_t n = library_br_count(kind, parent); return kind == BK_HOME && n && now.on ? n + 1u : n; }
P2_COLD_TEXT static uint32_t lv_child(uint8_t kind, uint32_t parent, uint32_t pos)
{
    if (kind == BK_HOME && now.on) { if (!pos) return BR_ITEM_NOW; pos--; }
    return library_br_child(kind, parent, pos);
}
static const br_ops_t ops = { lv_count, lv_child };
/* The X menu and the QUEUE tab draw through the same rows as a list. */
enum { PG_LIST, PG_MENU, PG_QUEUE, PG_KEYB, PG_PICK, PG_DEL };
enum { MI_NEXT, MI_ADD, MI_FAV, MI_TOLIST, MI_UNLIST, MI_RENAME, MI_DELETE };
enum { KF_NEW, KF_NEW_ADD, KF_RENAME, KF_SAVE };                              /* what the typed name is for */
static struct { uint8_t page, sel, n_items, items[6], kf, target, layout; uint16_t qsel, qtop; uint32_t sig, ms, last; const char *note; char num[24]; kb_t kb; } ui;

static void cp(char *d, const char *s, uint32_t cap) { uint32_t i = 0; for (; s[i] && i + 1u < cap; i++) d[i] = s[i]; d[i] = 0; }

static int track_rows(uint8_t k) { return k == BK_TRACKS_OF || k == BK_TRACKS || k == BK_TRACKS_LIST || k == BK_FAVS || k == BK_MOST || k == BK_RECENT || k == BK_ULIST; }

/* the row of track `id` in a level, or -1 */
P2_COLD_TEXT static int32_t row_of(uint8_t kind, uint32_t parent, uint32_t id)
{
    if (kind == BK_FAVS) {                                                         /* a favorite's place is a walk of the bitmap: read them all once */
        uint32_t st; const uint16_t *v = library_orig_buf(); const uint32_t n = library_build_queue(kind, parent, 0, library_orig_buf(), 16384u, &st, 0);
        for (uint32_t i = 0; i < n; i++) if (v[i] == id) return (int32_t)i;
        return -1;
    }
    const uint32_t n = library_br_count(kind, parent);
    for (uint32_t i = 0; i < n; i++) if (library_br_child(kind, parent, i) == id) return (int32_t)i;
    return -1;
}
/* what is playing, and from which list; 1 = it changed */
P2_COLD_TEXT static int now_read(void)
{
    const np_info_t *p = mp3play_np(); uint32_t par; uint32_t k = mp3play_queue_src(&par);
    const uint8_t on = p->valid != 0, run = p->playing && !p->held;
    if (k > 255u || !track_rows((uint8_t)k)) { k = BK_TRACKS; par = 0; }               /* the whole library (LQ_ALL_NATURAL) */
    if (on == now.on && run == now.run && (!on || (p->id == now.id && k == now.kind && par == now.parent))) return 0;
    const int moved = !on || p->id != now.id || k != now.kind || par != now.parent;
    if (inited && on != now.on) {                                                  /* the row came or went: Home's cursor stays on its item */
        br_lv_t *h = &b.st[0];
        if (on) { h->sel++; h->count++; } else { if (h->sel) h->sel--; h->count--; }
        h->top = 0;
    }
    now.on = on; now.run = run;
    if (!moved) return 1;
    now.id = p->id; now.kind = (uint8_t)k; now.parent = par; now.pos = now.n = 0;
    if (!on) return 1;
    now.n = (uint16_t)library_br_count(now.kind, par); now.pos = (uint16_t)(row_of(now.kind, par, now.id) + 1);
    return 1;
}
P2_COLD_TEXT static void home_counts(void)
{
    static const uint8_t kind[8] = { BK_ARTISTS, BK_ALBUMS, BK_TRACKS, 0, BK_LISTS, BK_FAVS, BK_MOST, BK_RECENT };
    const uint32_t n = library_br_count(BK_HOME, 0);
    for (uint32_t i = 0; i < n; i++) { const uint32_t it = library_br_child(BK_HOME, 0, i); if (it < 8u && it != 3u) home_n[it] = (uint16_t)library_br_count(kind[it], 0); }
    const ul_t *u = ustate_lists();
    if (u && ul_count(u) < UL_LISTS && home_n[4]) home_n[4]--;                      /* "+ NEW PLAYLIST" is a row, not a playlist */
}
P2_COLD_TEXT void browser_now(browser_now_t *o)
{
    o->pos = now.pos; o->n = now.n; o->running = now.run;
    static const char *const general[12] = { "", "", "", "", "", "ALL TRACKS", "", "PLAYLIST", "FAVORITES", "MOST PLAYED", "RECENT", "PLAYLIST" };
    if (!library_src_name(now.kind, now.parent, o->name, sizeof o->name)) cp(o->name, gfx_str(general[now.kind < 12u ? now.kind : 0u]), sizeof o->name);
}
P2_COLD_TEXT uint32_t browser_queued(void) { return mp3play_upnext()->n; }
P2_COLD_TEXT uint32_t browser_item(uint32_t i) { return lv_child(BK_HOME, 0, view.top + i); }
P2_COLD_TEXT static uint32_t dec(char *o, uint32_t v) { char t[8]; uint32_t k = 0, n = 0; do { t[k++] = (char)('0' + v % 10u); v /= 10u; } while (v); while (k) o[n++] = t[--k]; o[n] = 0; return n; }
P2_COLD_TEXT int browser_right(uint32_t i, char *o)
{
    const br_lv_t *l = br_cur(&b); o[0] = 0;
    if (ui.page != PG_LIST) return 0;
    const uint32_t id = lv_child(l->kind, l->parent, l->top + i);
    if (l->kind == BK_HOME) { if (id < 8u && id != 3u) dec(o, home_n[id]); return 0; }
    if (l->kind == BK_ARTISTS) { dec(o, library_br_count(BK_ALBUMS_OF, id)); return 0; }
    if (l->kind == BK_ALBUMS || l->kind == BK_ALBUMS_OF) { dec(o, library_br_count(BK_TRACKS_OF, id)); return 0; }
    if (l->kind == BK_LISTS) { if (!(id & BL_NEW)) dec(o, library_br_count((id & BL_USER) ? BK_ULIST : BK_TRACKS_LIST, id & 0xFFFFu)); return 0; }
    const uint32_t s = library_secs(id);
    if (s) np_time(o, s, 1u);
    return now.on && id == now.id;
}
/* the line under an album's name: its artist and "2019  12 TRACKS  47 MIN"; 1 = it is the album of the cover Now Playing loaded */
P2_COLD_TEXT int browser_album(char *artist, uint32_t cap, char *facts)
{
    const br_lv_t *l = br_cur(&b); uint32_t y, n, s, k = 0;
    library_album_facts(l->parent, artist, cap, &y, &n, &s);
    if (y) { k = dec(facts, y); facts[k++] = ' '; facts[k++] = ' '; }
    k += dec(facts + k, n); facts[k++] = ' ';
    for (const char *w = gfx_str("TRACKS"); *w && k < 28u; ) facts[k++] = *w++;
    facts[k++] = ' '; facts[k++] = ' '; k += dec(facts + k, (s + 30u) / 60u);
    for (const char *w = gfx_str(" MIN"); *w && k < 47u; ) facts[k++] = *w++;
    facts[k] = 0;
    return now.on && now.id - library_br_child(BK_TRACKS_OF, l->parent, 0) < n;
}

static void refresh(void);
static void refresh_list(void)
{
    br_lv_t *l = br_cur(&b);
    static const char *const names[12] = { "LIBRARY", "ARTISTS", "ALBUMS", "ALBUMS", "TRACKS", "ALL TRACKS", "PLAYLISTS", "PLAYLIST", "FAVORITES", "MOST PLAYED", "RECENT", "PLAYLIST" };
    cp(view.head, gfx_str(names[l->kind < 12u ? l->kind : 0u]), sizeof view.head);
    { char own[sizeof view.head]; if (library_src_name(l->kind, l->parent, own, sizeof own)) cp(view.head, own, sizeof view.head); }
    view.level = l->kind;
    view.sel = l->sel; view.top = l->top; view.count = l->count; view.depth = b.depth; view.n = 0;
    int trk = track_rows(l->kind);
    for (uint32_t i = 0; i < BROWSER_ROWS && l->top + i < l->count; i++, view.n++) {
        view.rows[i][0] = 0;
        const uint32_t skip = l->kind == BK_HOME && now.on ? 1u : 0u;                      /* the NOW PLAYING row's text is browser_now's */
        if (l->top + i >= skip) library_br_text(l->kind, l->parent, l->top + i - skip, view.rows[i], sizeof view.rows[i]);
        view.is_track[i] = (uint8_t)trk;
        const uint32_t id = trk ? library_br_child(l->kind, l->parent, l->top + i) : 0u; uint32_t f;
        view.has_ch[i] = (uint8_t)(trk && library_chapters(id, &f)); view.is_fav[i] = (uint8_t)(trk && ustate_fav(id));
    }
}

P2_COLD_TEXT static void title_of(uint32_t id, char *out, uint32_t cap) { char x[4], y[4]; library_meta(id, out, cap, x, sizeof x, y, sizeof y); }
P2_COLD_TEXT static void row_text(uint32_t i, const char *pre, const char *s)
{
    uint32_t n = 0;
    pre = gfx_str(pre); s = gfx_str(s);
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
    if (*track) { out[0] = (uint16_t)id; return id < 16384u ? 1u : 0u; }              /* an entry whose file is missing has no id */
    if (l->kind == BK_LISTS && (id & BL_NEW)) return 0;
    const uint8_t k = l->kind != BK_LISTS ? BK_TRACKS_OF : (id & BL_USER) ? BK_ULIST : BK_TRACKS_LIST;
    return library_build_queue(k, id & 0xFFFFu, 0, out, 16384u, &start, 0);
}
/* the user playlist under the cursor in PLAYLISTS, or -1 */
P2_COLD_TEXT static int row_ulist(void)
{
    br_lv_t *l = br_cur(&b);
    if (l->kind != BK_LISTS || !l->count) return -1;
    const uint32_t c = library_br_child(l->kind, l->parent, l->sel);
    return (c & BL_USER) ? (int)(c & 0xFFFFu) : -1;
}
/* fills ui.items for the row under the cursor; 0 = it has no menu */
P2_COLD_TEXT static uint32_t menu_build(void)
{
    br_lv_t *l = br_cur(&b); int track; const uint32_t n = menu_ids(&track); const int own = row_ulist();
    uint32_t m = 0;
    if (n) { ui.items[m++] = MI_NEXT; ui.items[m++] = MI_ADD; }
    if (n && track && ustate_present()) ui.items[m++] = MI_FAV;
    if (n && own < 0 && ustate_lists()) ui.items[m++] = MI_TOLIST;
    if (l->kind == BK_ULIST && l->count) ui.items[m++] = MI_UNLIST;
    if (own >= 0) { ui.items[m++] = MI_RENAME; ui.items[m++] = MI_DELETE; }
    ui.n_items = (uint8_t)m;
    return m;
}
P2_COLD_TEXT static void head_row(void)          /* the row's name as the heading */
{
    br_lv_t *l = br_cur(&b); char t[44];
    library_br_text(l->kind, l->parent, l->sel, t, sizeof t);
    uint32_t i = 0; for (; t[i] && i + 1u < sizeof view.head; i++) view.head[i] = t[i]; view.head[i] = 0;
}
P2_COLD_TEXT static void set_head(const char *s) { uint32_t i = 0; s = gfx_str(s); for (; s[i] && i + 1u < sizeof view.head; i++) view.head[i] = s[i]; view.head[i] = 0; }
P2_COLD_TEXT static void refresh_menu(void)
{
    static const char *const label[7] = { "PLAY NEXT", "ADD TO QUEUE", "FAVORITE", "ADD TO PLAYLIST", "REMOVE FROM PLAYLIST", "RENAME", "DELETE" };
    head_row();
    for (uint32_t i = 0; i < ui.n_items; i++) row_text(i, "", label[ui.items[i]]);
    for (uint32_t i = 0; i < ui.n_items; i++) if (ui.items[i] == MI_FAV && ustate_fav(library_br_child(br_cur(&b)->kind, br_cur(&b)->parent, br_cur(&b)->sel))) row_text(i, "", "UNFAVORITE");
    view.n = ui.n_items; view.count = ui.n_items; view.sel = ui.sel; view.top = 0; view.depth = 1;
}
P2_COLD_TEXT static void refresh_pick(void)          /* which playlist takes the tracks; the last row makes one */
{
    const ul_t *u = ustate_lists(); char t[44];
    const uint32_t n = u ? ul_count(u) + (ul_count(u) < UL_LISTS ? 1u : 0u) : 0u;
    if (ui.qsel < ui.qtop) ui.qtop = ui.qsel;
    if (ui.qsel >= ui.qtop + BROWSER_ROWS) ui.qtop = (uint16_t)(ui.qsel - (BROWSER_ROWS - 1u));
    set_head("ADD TO PLAYLIST");
    uint32_t r = 0;
    for (uint32_t i = ui.qtop; i < n && r < BROWSER_ROWS; i++, r++) {
        if (i < ul_count(u)) (void)ul_name(u, i, t, sizeof t);
        row_text(r, "", i < ul_count(u) ? t : "+ NEW PLAYLIST");
    }
    view.n = r; view.count = n; view.sel = ui.qsel; view.top = ui.qtop; view.depth = 1;
}
P2_COLD_TEXT static void refresh_del(void)
{
    set_head("DELETE THIS PLAYLIST?");
    br_lv_t *l = br_cur(&b); char t[44];
    library_br_text(l->kind, l->parent, l->sel, t, sizeof t);
    row_text(0, "", t); row_text(1, "", "A DELETE    B KEEP");
    view.n = 2; view.count = 0; view.sel = 0xFFFFFFFFu; view.top = 0; view.depth = 1;
}
P2_COLD_TEXT static void refresh_keyb(void)
{
    set_head(ui.kf == KF_RENAME ? "RENAME PLAYLIST" : "NEW PLAYLIST");
    view.rows[0][0] = 0;
    { const ul_t *u = ustate_lists(); if (u && ui.kf != KF_RENAME) ul_default_name(u, view.rows[0]); }
    view.kb = &ui.kb; view.n = 0; view.count = 0; view.sel = 0; view.top = 0; view.depth = 1;
}
P2_COLD_TEXT static void keyb_open(uint32_t kf, uint32_t target)
{
    char name[UL_NAME + 1u]; name[0] = 0;
    const ul_t *u = ustate_lists();
    if (!u) return;
    if (kf == KF_RENAME) (void)ul_name(u, target, name, sizeof name);
    else if (ul_count(u) >= UL_LISTS) { ui.note = "32 PLAYLISTS IS THE MOST"; return; }
    kb_open(&ui.kb, name, ui.layout); ui.kf = (uint8_t)kf; ui.target = (uint8_t)target; ui.page = PG_KEYB; ui.last = cycles();
}
/* the list changed: write it, forget what was resolved, and fit the cursor to the new length */
P2_COLD_TEXT static void lists_saved(void)
{
    if (!ustate_lists_save()) ui.note = "COULD NOT SAVE";
    br_cur(&b)->count = library_br_count(br_cur(&b)->kind, br_cur(&b)->parent); br_fix(&b);
}
/* appends tracks to playlist i and writes it (a playlist just created is written even when nothing goes in) */
P2_COLD_TEXT static void lists_edited(void) { library_ulist_changed(); lists_saved(); }
P2_COLD_TEXT static void add_ids(uint32_t i, const uint16_t *ids, uint32_t n)
{
    ul_t *u = ustate_lists();
    uint32_t done = 0;
    while (u && done < n && ul_add(u, i, library_track_key(ids[done]))) done++;
    if (done < n) ui.note = "PLAYLIST IS FULL"; else if (n) ui.note = "ADDED TO PLAYLIST";
    lists_edited();
}
P2_COLD_TEXT static void add_to(uint32_t i) { int track; const uint32_t n = menu_ids(&track); add_ids(i, library_orig_buf(), n); }          /* the row under the cursor */
/* "Save as playlist": the Up next list when it has anything, else the whole play queue */
P2_COLD_TEXT static const uint16_t *save_source(uint32_t *n)
{
    const un_t *u = mp3play_upnext();
    if (u->n) { *n = u->n; return u->id; }
    return mp3play_queue(n);
}
P2_COLD_TEXT int browser_typing(void) { return ui.page == PG_KEYB; }     /* Select then switches keyboards: it must not arrive as B as well */
P2_COLD_TEXT static void keyb_key(uint32_t edge)
{
    static const struct { uint32_t pad; uint8_t key; } map[11] = { { KEY_UP, KBK_UP }, { KEY_DOWN, KBK_DOWN }, { KEY_LEFT, KBK_LEFT }, { KEY_RIGHT, KBK_RIGHT }, { KEY_A, KBK_PRESS },
                                                                   { KEY_B, KBK_DEL }, { KEY_X, KBK_SPACE }, { KEY_Y, KBK_CASE }, { KEY_L1, KBK_LAYOUT }, { KEY_R1, KBK_DONE },
                                                                   { KEY_SELECT, KBK_LAYOUT } };
    for (uint32_t m = 0; m < 11u && ui.page == PG_KEYB; m++) {
        if (!(edge & map[m].pad)) continue;
        int r = kb_key(&ui.kb, map[m].key, ui.ms);
        ui.layout = ui.kb.layout;
        if (r == KBR_CANCEL) { ui.page = ui.kf == KF_SAVE ? PG_QUEUE : PG_LIST; return; }
        if (map[m].key == KBK_DONE && !ui.kb.len && ui.kf != KF_RENAME) r = KBR_DONE;      /* an empty name takes the automatic one */
        if (r != KBR_DONE) continue;
        ul_t *u = ustate_lists(); char name[UL_NAME + 1u];
        ui.page = ui.kf == KF_SAVE ? PG_QUEUE : PG_LIST;
        if (!u) return;
        if (ui.kb.len) cp(name, ui.kb.text, sizeof name); else ul_default_name(u, name);
        if (ui.kf == KF_RENAME) { if (ul_rename(u, ui.target, name)) lists_edited(); else ui.note = "NO ROOM"; return; }
        const int i = ul_create(u, name);
        if (i < 0) { ui.note = "NO ROOM"; return; }
        if (ui.kf == KF_NEW_ADD) add_to((uint32_t)i);
        else if (ui.kf == KF_SAVE) { uint32_t n; const uint16_t *ids = save_source(&n); add_ids((uint32_t)i, ids, n); }
        else { ui.note = "PLAYLIST CREATED"; lists_edited(); }
    }
}
P2_COLD_TEXT static void pick_key(uint32_t edge)
{
    const ul_t *u = ustate_lists();
    if (!u || (edge & (KEY_B | KEY_X))) { ui.page = PG_LIST; return; }
    const uint32_t n = ul_count(u) + (ul_count(u) < UL_LISTS ? 1u : 0u);
    if (edge & KEY_DOWN) ui.qsel = (uint16_t)((ui.qsel + 1u) % n);
    if (edge & KEY_UP) ui.qsel = (uint16_t)((ui.qsel + n - 1u) % n);
    if (!(edge & KEY_A)) return;
    if (ui.qsel >= ul_count(u)) keyb_open(KF_NEW_ADD, 0);
    else { ui.page = PG_LIST; add_to(ui.qsel); }
}
P2_COLD_TEXT static void del_key(uint32_t edge)
{
    if (edge & KEY_A) {
        ul_t *u = ustate_lists(); const int i = row_ulist();
        ui.page = PG_LIST;
        if (u && i >= 0 && ul_delete(u, (uint32_t)i)) { mp3play_ulist_deleted((uint32_t)i); ui.note = "PLAYLIST DELETED"; lists_edited(); }
    } else if (edge & (KEY_B | KEY_X)) ui.page = PG_LIST;
}
P2_COLD_TEXT static void recount(void)
{
    br_cur(&b)->count = lv_count(br_cur(&b)->kind, br_cur(&b)->parent); br_fix(&b);
    if (br_cur(&b)->kind == BK_HOME) home_counts();
}
P2_COLD_TEXT static void fav_note(uint32_t id)
{
    const int f = ustate_fav_toggle(id);
    ui.note = f < 0 ? "FAVORITES NOT AVAILABLE" : f ? "FAVORITE" : "REMOVED FROM FAVORITES";
    if (br_cur(&b)->kind == BK_FAVS) recount();              /* the row just cleared leaves the list */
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
    { set_head("UP NEXT"); }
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
    else if (ui.page == PG_KEYB) refresh_keyb();
    else if (ui.page == PG_PICK) refresh_pick();
    else if (ui.page == PG_DEL) refresh_del();
    else refresh_list();
    if (ui.note) set_head(ui.note);
    view.page = ui.page;
    view.gen++;
}
/* "ADDED 12 TRACKS" */
P2_COLD_TEXT static void note_added(uint32_t n, int next)
{
    if (!n) { ui.note = "QUEUE FULL (256)"; return; }
    if (n == 1u) { ui.note = next ? "PLAYING NEXT" : "ADDED TO QUEUE"; return; }
    char *o = ui.num; const char *a = gfx_str("ADDED "); while (*a && o < ui.num + 10) *o++ = *a++;
    char d[6]; uint32_t k = 0; do { d[k++] = (char)('0' + n % 10u); n /= 10u; } while (n);
    while (k) *o++ = d[--k];
    a = gfx_str(" TRACKS"); while (*a && o < ui.num + sizeof ui.num - 1u) *o++ = *a++; *o = 0;
    ui.note = ui.num;
}
P2_COLD_TEXT static void menu_key(uint32_t edge)
{
    if (edge & KEY_DOWN) ui.sel = (uint8_t)((ui.sel + 1u) % ui.n_items);
    if (edge & KEY_UP) ui.sel = (uint8_t)((ui.sel + ui.n_items - 1u) % ui.n_items);
    if (edge & (KEY_B | KEY_X)) ui.page = PG_LIST;
    if (!(edge & KEY_A)) return;
    const uint32_t what = ui.items[ui.sel];
    int track; const uint32_t n = menu_ids(&track); const int own = row_ulist();
    ui.page = PG_LIST;
    if (what == MI_NEXT || what == MI_ADD) { if (n) note_added(mp3play_upnext_add(library_orig_buf(), n, what == MI_NEXT), what == MI_NEXT); }
    else if (what == MI_FAV) { if (n) fav_note(library_orig_buf()[0]); }
    else if (what == MI_TOLIST) { ui.page = PG_PICK; ui.qsel = ui.qtop = 0; }
    else if (what == MI_UNLIST) {
        ul_t *u = ustate_lists(); const br_lv_t *l = br_cur(&b);
        if (u && ul_remove(u, l->parent, l->sel)) { ui.note = "REMOVED"; library_ulist_removed(l->parent, l->sel, ul_n(u, l->parent)); lists_saved(); }
    }
    else if (what == MI_RENAME && own >= 0) keyb_open(KF_RENAME, (uint32_t)own);
    else if (what == MI_DELETE && own >= 0) ui.page = PG_DEL;
}
/* 1 = a track was started (leave to Now Playing) */
P2_COLD_TEXT static int queue_key(uint32_t edge, int sel)
{
    const uint32_t n = mp3play_upnext()->n;
    if (edge & (KEY_B | KEY_L1 | KEY_R1)) { ui.page = PG_LIST; return 0; }
    if (edge & KEY_Y) {                                                 /* save the list (or, with nothing queued, the play queue) as a new playlist */
        uint32_t k; (void)save_source(&k);
        if (k) keyb_open(KF_SAVE, 0); else ui.note = "NOTHING TO SAVE";
        return 0;
    }
    if (!n) return 0;
    if (edge & KEY_UP)   { if (sel) ui.qsel = (uint16_t)mp3play_upnext_edit(UNE_UP, ui.qsel); else ui.qsel = (uint16_t)(ui.qsel ? ui.qsel - 1u : n - 1u); }
    if (edge & KEY_DOWN) { if (sel) ui.qsel = (uint16_t)mp3play_upnext_edit(UNE_DOWN, ui.qsel); else ui.qsel = (uint16_t)(ui.qsel + 1u < n ? ui.qsel + 1u : 0u); }
    if (edge & KEY_X) (void)mp3play_upnext_edit(sel ? UNE_CLEAR : UNE_REMOVE, ui.qsel);
    if (edge & KEY_A) { mp3play_upnext_play(ui.qsel); return 1; }
    return 0;
}
void browser_enter(void)
{
    now.id = 0xFFFFFFFFu;                                                                     /* the lists may have changed since: find the track again */
    (void)now_read();
    if (!inited) { br_init(&b, &ops, BROWSER_ROWS); inited = 1; }
    if (ui.page != PG_QUEUE) ui.page = PG_LIST;
    ui.note = 0;
    recount();                                                                                /* a favorite may have been set or cleared since */
    refresh();
}
int browser_key(uint32_t edge)
{
    int leave = 0;
    const int sel = (REG_RD(R_INPUT) & KEY_SELECT) != 0;                                     /* Select held: the second meaning of a key */
    ui.note = 0;
    if (ui.page == PG_MENU) { menu_key(edge); refresh(); return 0; }
    if (ui.page == PG_KEYB) { keyb_key(edge); refresh(); return 0; }
    if (ui.page == PG_PICK) { pick_key(edge); refresh(); return 0; }
    if (ui.page == PG_DEL) { del_key(edge); refresh(); return 0; }
    if (sel && (edge & (KEY_UP | KEY_DOWN)) && br_cur(&b)->kind == BK_ULIST) {          /* Select+Up/Down: move the track in its playlist */
        ul_t *u = ustate_lists(); br_lv_t *l = br_cur(&b);
        if (u && l->count) {
            const uint32_t to = ul_move(u, l->parent, l->sel, (edge & KEY_UP) ? -1 : 1);
            if (to != l->sel) { library_ulist_moved(l->parent, l->sel, to); lists_saved(); br_move(&b, to > l->sel ? 1 : -1); }
        }
        refresh(); return 0;
    }
    if (ui.page == PG_QUEUE) { leave = queue_key(edge, sel); refresh(); return leave; }
    if (edge & (KEY_L1 | KEY_R1)) { ui.page = PG_QUEUE; ui.qsel = ui.qtop = 0; refresh(); return 0; }
    if (edge & KEY_X) {
        int track; const uint32_t n = menu_ids(&track);
        if (sel) { if (n && track) fav_note(library_orig_buf()[0]); }
        else if (menu_build()) { ui.page = PG_MENU; ui.sel = 0; }
        refresh(); return 0;
    }
    if (edge & KEY_DOWN) br_move(&b, 1);
    if (edge & KEY_UP) br_move(&b, -1);
    if (edge & KEY_RIGHT) br_page(&b, 1);
    if (edge & KEY_LEFT) br_page(&b, -1);
    if (edge & KEY_B) {
        if (!br_back(&b)) leave = 1;
        /* a playlist or a first favorite made deeper down adds rows here */
        else if (br_cur(&b)->kind == BK_HOME || br_cur(&b)->kind == BK_LISTS) { now.id = 0xFFFFFFFFu; (void)now_read(); recount(); }
    }
    if ((edge & KEY_Y) && chapters_open(0)) return 2;                     /* Y on a track with chapters: its CHAPTERS page */
    if (edge & KEY_A) {
        br_result_t r = br_enter(&b, &ops);
        if (r.act == BR_NEWLIST) keyb_open(KF_NEW, 0);
        /* the album or playlist that is playing, on its track */
        if (r.act == BR_NOW) (void)br_push(&b, &ops, now.kind, now.parent, now.pos ? now.pos - 1u : 0u);
        if (ustate_stale() && (br_cur(&b)->kind == BK_FAVS || br_cur(&b)->kind == BK_MOST || br_cur(&b)->kind == BK_RECENT)) ui.note = "SYNC WITH TAU OMEGA";
        if (r.act == BR_PLAY && r.kind == BK_ULIST && library_br_child(r.kind, r.parent, r.pos) >= 16384u) { ui.note = "FILE NOT FOUND"; r.act = BR_NONE; }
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
    if (now_read() && ui.page == PG_LIST) refresh();                                         /* another track, or play / pause */
    if (ui.page == PG_QUEUE && queue_sig() != ui.sig) refresh();                             /* a track ended: the list moved on */
    if (ui.page == PG_KEYB) {                                                                /* T9: the pending character is applied after a pause */
        const uint32_t now = cycles(), dt = (now - ui.last) / (CLK_HZ / 1000u);
        if (dt) { ui.last = now; ui.ms += dt; if (kb_tick(&ui.kb, ui.ms)) refresh(); }
    }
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
        uint32_t n = 0, v = cl.top + i + 1u, d = 1u; const char *const w = gfx_str("CHAPTER ");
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
