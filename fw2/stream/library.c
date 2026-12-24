// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "library.h"
#include "../platform/mmio.h"
#include "slot.h"
#include "../platform/platform.h"
#pragma GCC diagnostic ignored "-Wunused-function"
#include "../cores/library_core.h"
#include "../cores/names_core.h"

#define PS_BASE   0xA4000000u
/* The addresses below are the Pocket's; sim/p2_library_names_harness.c (host build of this file) defines its own before including it. */
#ifndef LIB_IMG
#define LIB_IMG   ((volatile uint8_t *)(uintptr_t)(PS_BASE + 0x010000u))
#endif
#define LIB_CAP   0x400000u
#ifndef LIB_Q
#define LIB_Q     ((uint16_t *)(uintptr_t)(PS_BASE + 0x510000u))
#endif
#ifndef LIB_TAGWIN
#define LIB_TAGWIN ((uint8_t *)(uintptr_t)(0xC0000000u + (uint32_t)(uintptr_t)&_tag_start))      /* the tag zone through the uncached alias */
#endif

#ifndef NAMES_IMG
/* tau-names.bin image, 1 MiB cap: the reserved range +0x410000..+0x50FFFF between the index image and the queue. NOT +0x700000: that is the PCM audio ring
 * (aout.c RING_BASE_W), which would overwrite the image */
#define NAMES_IMG ((volatile uint8_t *)(uintptr_t)(PS_BASE + 0x410000u))
#endif
#define NAMES_SLOT 7u                                                       /* opened by path at boot, like the cover and the skip list: no data slot of its own */

#include "../platform/linker_syms.h"
uint8_t lib_state, lib_err; uint32_t lib_ms, lib_n_tracks;
uint8_t names_state, names_err; uint32_t names_ms;
static lib_t lib;
static names_t nms;

static int rd(void *ctx, uint32_t off, uint8_t *dst, uint32_t len)
{
    (void)ctx; (void)dst;
    return slot_read_blocking(SLOT_LIB, off, (uint32_t)(uintptr_t)&_tag_start, len, CLK_HZ * 5u);
}

static int nrd(void *ctx, uint32_t off, uint8_t *dst, uint32_t len)
{
    (void)ctx; (void)dst;
    return slot_read_blocking(NAMES_SLOT, off, (uint32_t)(uintptr_t)&_tag_start, len, CLK_HZ * 5u);
}

/* The words of track `id` from <root>/tau-lyrics.bin (cores/lyrics_core.h) into dst; -> their length, 0 = none. A card without the file is asked once. */
#define LY_FN P2_COLD_TEXT static __attribute__((unused))
#include "../cores/lyrics_core.h"
#define TK_FN P2_COLD_TEXT static __attribute__((unused))
#include "../cores/trackkey_core.h"
P2_COLD_TEXT static int lrd(void *ctx, uint32_t off, uint8_t *dst, uint32_t len)
{
    (void)ctx;
    if (!slot_read_blocking(NAMES_SLOT, off, (uint32_t)(uintptr_t)&_tag_start, len, CLK_HZ * 2u)) return 0;
    for (uint32_t i = 0; i < len; i++) dst[i] = LIB_TAGWIN[i];
    return 1;
}
P2_COLD_TEXT uint32_t library_lyrics(uint32_t id, uint8_t *dst, uint32_t cap, uint32_t *flags)
{
    static uint8_t no_file;
    char path[LIBP_MAX_PATH]; uint32_t n = library_root(path, sizeof path - 16u);
    *flags = 0;
    if (no_file || !n || id >= lib.n_tracks) return 0;
    if (path[n - 1u] != '/') path[n++] = '/';
    for (const char *f = "tau-lyrics.bin"; *f; f++) path[n++] = *f;
    path[n] = 0;
    if (!slot_open_path(NAMES_SLOT, path)) { no_file = 1; return 0; }
    ly_ent_t e;
    if (!ly_find(lrd, 0, tk_key(&lib, id), &e) || e.len > cap) return 0;
    for (uint32_t o = 0; o < e.len; o += 4096u) if (!lrd(0, e.off + o, dst + o, e.len - o < 4096u ? e.len - o : 4096u)) return 0;
    *flags = e.flags;
    return e.len;
}

#include "../cores/lang_core.h"
P2_COLD_TEXT uint32_t library_lang(const char *name, uint8_t *dst, uint32_t cap)
{
    char path[LIBP_MAX_PATH]; uint32_t n = library_root(path, sizeof path - 24u);
    if (!n) for (const char *d = "/Assets/tau/common"; *d; d++) path[n++] = *d;            /* no library, or a damaged one: where a release puts the files */
    if (path[n - 1u] != '/') path[n++] = '/';
    for (const char *f = name; *f; f++) path[n++] = *f;
    path[n] = 0;
    uint8_t head[16], ph[16];
    if (!slot_open_path(NAMES_SLOT, path) || !lrd(0, 0, head, 16u)) return 0;
    const uint32_t at = lg_pack_at(head);
    if (at < 16u || at > cap - 16u || !lrd(0, at, ph, 16u)) return 0;
    const uint32_t len = lg_length(at, ph);
    if (!len || len > cap) return 0;
    for (uint32_t o = 0; o < len; o += 4096u) if (!lrd(0, o, dst + o, len - o < 4096u ? len - o : 4096u)) return 0;
    return len;
}

/* The original-name sidecar <root>/tau-names.bin: optional. Absent, damaged, for another index or too big = no sidecar and the index text is shown as before. names_state
 * 0 none tried, 1 loaded, 2 absent or refused (names_err: 0 not on the card, 1 path, else NAMES_E_*). */
static void names_load_sidecar(void)
{
    names_state = 0; names_err = 0; names_ms = 0;
    char path[LIBP_MAX_PATH]; uint32_t n = library_root(path, sizeof path - 16u);
    if (!n) { names_state = 2; names_err = 1; return; }
    if (path[n - 1u] != '/') path[n++] = '/';
    const char *f = "tau-names.bin"; for (; *f; f++) path[n++] = *f;
    path[n] = 0;
    uint32_t t0 = cycles();
    if (!slot_open_path(NAMES_SLOT, path)) { names_state = 2; names_err = 0; return; }       /* not on the card: the normal case */
    uint8_t *win = LIB_TAGWIN;
    int e = names_load(&nms, nrd, 0, win, NAMES_IMG, NAMES_MAX_FILE, lib.build_id, lib.n_tracks, lib.n_albums, lib.n_artists);
    names_ms = (cycles() - t0) / (CLK_HZ / 1000u);
    if (e) { names_state = 2; names_err = (uint8_t)e; return; }
    names_state = 1;
}

static int psram_ok(void)           /* the window does not exist on an older bitstream: prove it before the first store */
{
    static const uint32_t pat[2] = { 0xA5C33C5Au, 0x5A3CC3A5u };
    if (REG_RD(R_PS_ID) != 0x50535231u || !((REG_RD(R_PS_CFG) >> 16) & 1u)) return 0;
    volatile uint32_t *w[2] = { (volatile uint32_t *)LIB_IMG, (volatile uint32_t *)(LIB_IMG + LIB_CAP - 4u) };
    for (uint32_t k = 0; k < 2u; k++) for (uint32_t i = 0; i < 2u; i++) { w[i][0] = pat[k] ^ i; if (w[i][0] != (pat[k] ^ i)) return 0; }
    return 1;
}

void library_load(void)
{
    uint32_t t0 = cycles();
    lib_state = 0; lib_err = 0;
    if (!slot_read_blocking(SLOT_LIB, 0u, (uint32_t)(uintptr_t)&_tag_start, 1u, CLK_HZ * 3u)) { lib_state = 2; lib_err = LIB_E_NOFILE; return; }
    if (!psram_ok()) { lib_state = 2; lib_err = 0x80; return; }
    uint8_t *win = LIB_TAGWIN;
    int e = lib_load(&lib, rd, 0, win, LIB_IMG, LIB_CAP);
    lib_ms = (cycles() - t0) / (CLK_HZ / 1000u);
    if (e) { lib_state = 2; lib_err = (uint8_t)e; return; }
    lib_state = 1; lib_n_tracks = lib.n_tracks; library_ulist_changed();
    names_load_sidecar();
}
uint32_t library_path(uint32_t id, char *out, uint32_t cap) { return lib_state == 1 && id < lib.n_tracks ? lib_path(&lib, id, out, cap) : 0; }
uint32_t library_size(uint32_t id) { lib_det_t d; return lib_state == 1 && lib_details(&lib, id, &d) ? d.size : 0; }
uint16_t *library_queue_buf(void) { return LIB_Q; }
#ifndef LIB_ORIG
#define LIB_ORIG ((uint16_t *)(uintptr_t)(PS_BASE + 0x518000u))
#endif
uint16_t *library_orig_buf(void) { return LIB_ORIG; }
uint32_t library_secs(uint32_t id) { lib_track_t t; if (lib_state != 1 || id >= lib.n_tracks) return 0; lib_track(&lib, id, &t); return t.secs; }
uint32_t library_rate(uint32_t id) { lib_det_t d; return lib_state == 1 && lib_details(&lib, id, &d) ? d.rate : 0; }
uint32_t library_codec(uint32_t id) { lib_det_t d; if (lib_state != 1) return 0; if (lib_details(&lib, id, &d)) return d.codec; lib_track_t t; if (id >= lib.n_tracks) return 0; lib_track(&lib, id, &t); return t.fmt; }
int library_cue(uint32_t id, uint32_t *start, uint32_t *end)
{
    lib_cue_t c;
    if (lib_state != 1 || id >= lib.n_tracks || !lib_cue(&lib, id, &c)) return 0;
    *start = c.start; *end = c.end;
    return 1;
}
/* Chapters (ID3v2 CHAP, index version 2): how many a track has and where its first is; the start of chapter k (samples at the file's rate) and its title. */
uint32_t library_chapters(uint32_t id, uint32_t *first)
{
    uint32_t f = 0, n = 0;
    if (lib_state != 1 || id >= lib.n_tracks || !lib_chapters(&lib, id, &f, &n)) return 0;
    *first = f;
    return n;
}
uint32_t library_chapter_start(uint32_t k) { lib_chap_t c; if (lib_state != 1) return 0; lib_chapter(&lib, k, &c); return c.start; }
void library_chapter_title(uint32_t k, char *out, uint32_t cap) { lib_chap_t c; out[0] = 0; if (lib_state != 1) return; lib_chapter(&lib, k, &c); lib_str(&lib, c.title, out, cap); }
/* The MP3 seek table of a track (index section TSEK, spec section 18): a pointer to its 8-byte {byte offset, frame index} entries and their number, 0 when the track has none. */
uint32_t library_seek_table(uint32_t id, const volatile uint8_t **ent)
{
    if (lib_state != 1 || id >= lib.n_tracks) return 0;
    return lib_seek_find(&lib, id, ent);
}
int library_same_file(uint32_t a, uint32_t b)
{
    lib_track_t x, y;
    if (lib_state != 1 || a >= lib.n_tracks || b >= lib.n_tracks) return 0;
    lib_track(&lib, a, &x); lib_track(&lib, b, &y);
    return x.album == y.album && x.file == y.file;
}
uint32_t library_album_jump(uint32_t id, int dir)
{
    lib_track_t t; lib_album_t a;
    if (lib_state != 1 || id >= lib.n_tracks) return 0xFFFFFFFFu;
    lib_track(&lib, id, &t); lib_album(&lib, t.album, &a);
    if (dir > 0) { uint32_t n = (uint32_t)a.first_track + a.n_tracks; return n < lib.n_tracks ? n : 0xFFFFFFFFu; }
    if (id > a.first_track) return a.first_track;                       /* inside an album: back to its first track */
    if (!a.first_track) return 0xFFFFFFFFu;
    lib_track(&lib, a.first_track - 1u, &t); lib_album(&lib, t.album, &a); return a.first_track;
}
int library_rg(uint32_t id, uint32_t *flags, int32_t *tg, int32_t *ag, uint32_t *tp, uint32_t *ap)
{
    lib_det_t d; if (lib_state != 1 || !lib_details(&lib, id, &d)) return 0;
    *flags = d.flags; *tg = d.tg; *ag = d.ag; *tp = d.tp; *ap = d.ap; return 1;
}
void library_meta(uint32_t id, char *title, uint32_t tcap, char *artist, uint32_t acap, char *album, uint32_t bcap)
{
    title[0] = artist[0] = album[0] = 0;
    if (lib_state != 1 || id >= lib.n_tracks) return;
    lib_track_t t; lib_album_t a; lib_artist_t r;
    lib_track(&lib, id, &t); title[lib_str(&lib, t.title, title, tcap - 1u)] = 0;
    lib_album(&lib, t.album, &a); album[lib_str(&lib, a.title, album, bcap - 1u)] = 0;
    lib_artist(&lib, a.artist, &r); artist[lib_str(&lib, r.name, artist, acap - 1u)] = 0;
    if (names_state == 1) {                                             /* the original text where the font can draw all of it; else the index text above stays */
        names_display(&nms, NAMES_TRACK, id, NF_TITLE, title, tcap);
        if (!names_display(&nms, NAMES_TRACK, id, NF_ARTIST, artist, acap)) names_display(&nms, NAMES_ARTIST, a.artist, 0, artist, acap);
        if (!names_display(&nms, NAMES_TRACK, id, NF_ALBUM, album, bcap)) names_display(&nms, NAMES_ALBUM, t.album, NF_ALBUM_TITLE, album, bcap);
    }
}
int library_facts(uint32_t id, uint32_t *codec, uint32_t *ch, uint32_t *kbps, uint32_t *rate)
{
    lib_det_t d; if (lib_state != 1 || !lib_details(&lib, id, &d)) return 0;
    *codec = d.codec; *ch = d.ch; *kbps = d.kbps; *rate = d.rate; return 1;
}

#include "../cores/browse_core.h"
/* ---- user playlists (cores/uplist_core.h): the app hands over the section; tracks are stored by key and found again here ---- */
#define UL_FN P2_COLD_TEXT static __attribute__((unused))
#include "../cores/uplist_core.h"
#ifndef UL_WANT                                                     /* free PSRAM above the playlist copy (transport/ustate.c) */
#define UL_WANT ((uint64_t *)(uintptr_t)0xA4574000u)
#define UL_IDS  ((uint16_t *)(uintptr_t)0xA4575000u)
#endif
static const ul_t *(*ul_get)(void);
static uint32_t ul_cached = 0xFFFFFFFFu;
void library_set_ulists(const ul_t *(*get)(void)) { ul_get = get; }
void library_ulist_changed(void) { ul_cached = 0xFFFFFFFFu; }
/* a move or a removal inside one playlist: the resolved ids follow, without hashing the whole library again while music plays */
P2_COLD_TEXT void library_ulist_moved(uint32_t i, uint32_t from, uint32_t to)
{
    if (ul_cached != i) return;
    const uint16_t t = UL_IDS[from]; UL_IDS[from] = UL_IDS[to]; UL_IDS[to] = t;
}
P2_COLD_TEXT void library_ulist_removed(uint32_t i, uint32_t k, uint32_t left)
{
    if (ul_cached != i) return;
    for (; k < left; k++) UL_IDS[k] = UL_IDS[k + 1u];
}
P2_COLD_TEXT static const ul_t *ulists(void) { return ul_get ? ul_get() : 0; }
P2_COLD_TEXT uint64_t library_track_key(uint32_t id) { return lib_state == 1 ? tk_key(&lib, id) : 0u; }
/* the ids of user playlist i (TK_MISSING / TK_AMBIGUOUS where a key finds no single track), -> how many entries */
P2_COLD_TEXT static uint32_t ul_resolved(uint32_t i)
{
    const ul_t *u = ulists();
    if (!u || i >= ul_count(u)) return 0;
    const uint32_t n = ul_n(u, i);
    if (ul_cached != i) {
        for (uint32_t k = 0; k < n; k++) UL_WANT[k] = ul_key(u, i, k);
        tk_resolve(&lib, UL_WANT, n, UL_IDS); ul_cached = i;
    }
    return n;
}
P2_COLD_TEXT static uint32_t lists_count(void)
{
    const ul_t *u = ulists();
    return lib.n_lists + (u ? ul_count(u) + (ul_count(u) < UL_LISTS ? 1u : 0u) : 0u);
}
P2_COLD_TEXT static uint32_t lists_child(uint32_t pos)
{
    const ul_t *u = ulists();
    if (pos < lib.n_lists || !u) return pos;
    return pos - lib.n_lists < ul_count(u) ? BL_USER | (pos - lib.n_lists) : BL_NEW;
}
P2_COLD_TEXT static uint32_t ul_child(uint32_t i, uint32_t pos) { return pos < ul_resolved(i) ? UL_IDS[pos] : TK_MISSING; }
P2_COLD_TEXT static void ul_cp(char *d, const char *s, uint32_t cap) { uint32_t i = 0; for (; s[i] && i + 1u < cap; i++) d[i] = s[i]; d[i] = 0; }
/* the tracks of a user playlist that can be played; *start = where entry `pos` (or the next one that can) lands */
P2_COLD_TEXT static uint32_t ul_queue(uint32_t i, uint32_t pos, uint16_t *q, uint32_t cap, uint32_t *start)
{
    const uint32_t n = ul_resolved(i);
    uint32_t m = 0;
    for (uint32_t k = 0; k < n && m < cap; k++) {
        if (k == pos) *start = m;
        if (UL_IDS[k] < lib.n_tracks) q[m++] = UL_IDS[k];
    }
    if (*start >= m) *start = 0;
    return m;
}
static uint32_t (*fav_word)(uint32_t w);
void library_set_favs(uint32_t (*word)(uint32_t w)) { fav_word = word; }
/* The favorites in id (album) order: the id of the want-th one, or how many there are when want is past them; with q, their ids are written there (up to cap). */
P2_COLD_TEXT static uint32_t fav_walk(uint32_t want, uint16_t *q, uint32_t cap)
{
    uint32_t n = 0;
    for (uint32_t w = 0; fav_word && w * 32u < lib.n_tracks; w++) {
        uint32_t v = fav_word(w);
        for (uint32_t id = w * 32u; v && id < lib.n_tracks; id++, v >>= 1) {
            if (!(v & 1u)) continue;
            if (q) { if (n == cap) return n; q[n] = (uint16_t)id; }
            else if (n == want) return id;
            n++;
        }
    }
    return q || want == 0xFFFFFFFFu ? n : TK_MISSING;          /* past the last favorite: no track, never the count used as an id */
}
static uint32_t (*stat_top)(int recent, uint32_t n_tracks, const volatile uint16_t **ids);
void library_set_stats(uint32_t (*top)(int recent, uint32_t n_tracks, const volatile uint16_t **ids)) { stat_top = top; }
/* MOST PLAYED / RECENT: the list as built by the last count (`fresh` = build it again). */
P2_COLD_TEXT static uint32_t stat_list(uint8_t kind, int fresh, const volatile uint16_t **ids)
{
    static const volatile uint16_t *at; static uint32_t n; static uint8_t of;
    if (stat_top && (fresh || of != kind)) { n = stat_top(kind == BK_RECENT, lib.n_tracks, &at); of = kind; }
    *ids = at;
    return stat_top ? n : 0u;
}
P2_COLD_TEXT static uint32_t stat_child(uint8_t kind, uint32_t pos) { const volatile uint16_t *ids; return pos < stat_list(kind, 0, &ids) ? ids[pos] : 0u; }
/* which Home item row `pos` is (browse_core.h): the listener's own lists first (FAVORITES, PLAYLISTS, RECENT, MOST PLAYED: PLAYLISTS only with playlists, the others only with the
 * user-state file), then the collection, then SHUFFLE ALL */
P2_COLD_TEXT static uint32_t home_item(uint32_t pos)
{
    static const uint8_t order[8] = { 5, 4, 7, 6, 0, 1, 2, 3 };
    for (uint32_t i = 0; i < 8u; i++) {
        const uint32_t it = order[i];
        if (it == 5u ? !fav_word : it == 4u ? !(lib.n_lists || ulists()) : it >= 6u ? !stat_top : 0) continue;
        if (!pos--) return it;
    }
    return 3u;
}
uint32_t library_br_count(uint8_t kind, uint32_t parent)
{
    if (lib_state != 1) return 0;
    switch (kind) {
    case BK_HOME: return 4u + (lib.n_lists || ulists() ? 1u : 0u) + (fav_word ? 1u : 0u) + (stat_top ? 2u : 0u);
    case BK_MOST: case BK_RECENT: { const volatile uint16_t *ids; return stat_list(kind, 1, &ids); }
    case BK_FAVS: return fav_walk(0xFFFFFFFFu, 0, 0);
    case BK_ARTISTS: return lib.n_artists;
    case BK_ALBUMS: return lib.n_albums;
    case BK_ALBUMS_OF: { lib_artist_t r; lib_artist(&lib, parent, &r); return r.n_albums; }
    case BK_TRACKS_OF: { lib_album_t a; lib_album(&lib, parent, &a); return a.n_tracks; }
    case BK_TRACKS: return lib.n_tracks;
    case BK_LISTS: return lists_count();
    case BK_ULIST: return ul_resolved(parent);
    case BK_TRACKS_LIST: { lib_list_t l; lib_list(&lib, parent, &l); return l.n; }
    }
    return 0;
}
uint32_t library_br_child(uint8_t kind, uint32_t parent, uint32_t pos)
{
    switch (kind) {
    case BK_HOME: return home_item(pos);
    case BK_FAVS: return fav_walk(pos, 0, 0);
    case BK_MOST: case BK_RECENT: return stat_child(kind, pos);
    case BK_ARTISTS: return pos;
    case BK_LISTS: return lists_child(pos);
    case BK_ULIST: return ul_child(parent, pos);
    case BK_ALBUMS: return lib_album_by_title(&lib, pos);
    case BK_ALBUMS_OF: { lib_artist_t r; lib_artist(&lib, parent, &r); return (uint32_t)r.first_album + pos; }
    case BK_TRACKS_OF: { lib_album_t a; lib_album(&lib, parent, &a); return (uint32_t)a.first_track + pos; }
    case BK_TRACKS: return lib_track_by_title(&lib, pos);
    case BK_TRACKS_LIST: return lib_list_item(&lib, parent, pos);
    }
    return 0;
}
void library_br_text(uint8_t kind, uint32_t parent, uint32_t pos, char *out, uint32_t cap)
{
    static const char *const home[8] = { "ARTISTS", "ALBUMS", "ALL TRACKS", "SHUFFLE ALL", "PLAYLISTS", "FAVORITES", "MOST PLAYED", "RECENT" };
    out[0] = 0;
    if (lib_state != 1) return;
    switch (kind) {
    case BK_HOME: { const char *s = home[home_item(pos)]; uint32_t i = 0; for (; s[i] && i + 1u < cap; i++) out[i] = s[i]; out[i] = 0; break; }
    case BK_ARTISTS: { lib_artist_t r; lib_artist(&lib, pos, &r); lib_str(&lib, r.name, out, cap); if (names_state == 1) names_display(&nms, NAMES_ARTIST, pos, 0, out, cap); break; }
    case BK_ALBUMS: case BK_ALBUMS_OF: {
        uint32_t ai = library_br_child(kind, parent, pos); lib_album_t a; lib_album(&lib, ai, &a); lib_str(&lib, a.title, out, cap);
        if (names_state == 1) names_display(&nms, NAMES_ALBUM, ai, NF_ALBUM_TITLE, out, cap);
        break; }
    case BK_LISTS: {
        const uint32_t c = lists_child(pos);
        if (c & BL_NEW) ul_cp(out, "+ NEW PLAYLIST", cap);
        else if (c & BL_USER) (void)ul_name(ulists(), c & 0xFFFFu, out, cap);
        else { lib_list_t l; lib_list(&lib, c, &l); lib_str(&lib, l.name, out, cap); }
        break; }
    default: { uint32_t ti = library_br_child(kind, parent, pos); lib_track_t t;
        if (ti >= lib.n_tracks) { ul_cp(out, ti == TK_AMBIGUOUS ? "(TWO FILES MATCH)" : "(FILE MISSING)", cap); break; } lib_track(&lib, ti, &t); lib_str(&lib, t.title, out, cap); if (names_state == 1) names_display(&nms, NAMES_TRACK, ti, NF_TITLE, out, cap); break; }
    }
}
/* the name of what a level shows: an album's title, an artist, a playlist; 0 when the level has only its general name (ALL TRACKS, FAVORITES, ...) */
P2_COLD_TEXT int library_src_name(uint8_t kind, uint32_t parent, char *out, uint32_t cap)
{
    out[0] = 0;
    if (lib_state != 1) return 0;
    if (kind == BK_TRACKS_OF && parent < lib.n_albums) {
        lib_album_t a; lib_album(&lib, parent, &a); lib_str(&lib, a.title, out, cap);
        if (names_state == 1) names_display(&nms, NAMES_ALBUM, parent, NF_ALBUM_TITLE, out, cap);
    } else if (kind == BK_ALBUMS_OF && parent < lib.n_artists) {
        lib_artist_t r; lib_artist(&lib, parent, &r); lib_str(&lib, r.name, out, cap);
        if (names_state == 1) names_display(&nms, NAMES_ARTIST, parent, 0, out, cap);
    } else if (kind == BK_TRACKS_LIST && parent < lib.n_lists) { lib_list_t l; lib_list(&lib, parent, &l); lib_str(&lib, l.name, out, cap); }
    else if (kind == BK_ULIST) { const ul_t *u = ulists(); if (u && parent < ul_count(u)) (void)ul_name(u, parent, out, cap); }
    return out[0] != 0;
}
/* an album's artist, year (0 unknown), tracks and total length in seconds */
P2_COLD_TEXT void library_album_facts(uint32_t album, char *artist, uint32_t cap, uint32_t *year, uint32_t *n, uint32_t *secs)
{
    artist[0] = 0; *year = *n = *secs = 0;
    if (lib_state != 1 || album >= lib.n_albums) return;
    lib_album_t a; lib_artist_t r; lib_album(&lib, album, &a); lib_artist(&lib, a.artist, &r);
    lib_str(&lib, r.name, artist, cap);
    if (names_state == 1) names_display(&nms, NAMES_ARTIST, a.artist, 0, artist, cap);
    *year = a.year; *n = a.n_tracks;
    for (uint32_t i = 0; i < a.n_tracks; i++) *secs += library_secs((uint32_t)a.first_track + i);
}
uint32_t library_build_id(void) { return lib_state == 1 ? lib.build_id : 0u; }
uint32_t library_build_queue(uint8_t kind, uint32_t parent, uint32_t pos, uint16_t *q, uint32_t cap, uint32_t *start, uint32_t seed)
{
    uint32_t n = 0; *start = 0;
    if (lib_state != 1) return 0;
    switch (kind) {
    case BK_TRACKS_OF: { lib_album_t a; lib_album(&lib, parent, &a); n = a.n_tracks; if (n > cap) n = cap; for (uint32_t i = 0; i < n; i++) q[i] = (uint16_t)(a.first_track + i); *start = pos; break; }
    case BK_TRACKS: n = lib.n_tracks < cap ? lib.n_tracks : cap; for (uint32_t i = 0; i < n; i++) q[i] = (uint16_t)lib_track_by_title(&lib, i); *start = pos; break;
    case BK_TRACKS_LIST: { lib_list_t l; lib_list(&lib, parent, &l); n = l.n < cap ? l.n : cap; for (uint32_t i = 0; i < n; i++) q[i] = (uint16_t)lib_list_item(&lib, parent, i); *start = pos; break; }
    case BK_FAVS: n = fav_walk(0, q, cap); *start = pos; break;
    case BK_ULIST: n = ul_queue(parent, pos, q, cap, start); break;
    case BK_MOST: case BK_RECENT: { const volatile uint16_t *ids; n = stat_list(kind, 0, &ids); if (n > cap) n = cap; for (uint32_t i = 0; i < n; i++) q[i] = ids[i]; *start = pos; break; }
    case LQ_ALL_NATURAL: n = lib.n_tracks < cap ? lib.n_tracks : cap; for (uint32_t i = 0; i < n; i++) q[i] = (uint16_t)i; break;
    case LQ_ALL_SHUFFLED: n = lib_queue_shuffle_all(&lib, q, seed); break;
    }
    return n;
}
uint32_t library_root(char *out, uint32_t cap)                       /* the media root the library was built for ("/Assets/tau/common"): where Omega puts the per-core files that are not tracks (the meter presets); 0 when no library is loaded */
{
    return lib_state == 1 ? lib_str(&lib, lib.root, out, cap) : 0u;
}
uint32_t library_cover_path(uint32_t id, char *out, uint32_t cap)
{
    lib_det_t d; char p[LIBP_MAX_PATH];
    if (lib_state != 1 || !lib_details(&lib, id, &d) || !(d.flags & 4u)) return 0;          /* flag bit 2: a tau-art sidecar exists */
    uint32_t n = lib_path(&lib, id, p, sizeof p), last = 0;
    if (!n) return 0;
    for (uint32_t i = 0; i < n; i++) if (p[i] == '/') last = i + 1u;
    static const char tail[] = "tau-art/cover_128.pal256.timg";
    if (!last || last + sizeof tail > cap) return 0;
    for (uint32_t i = 0; i < last; i++) out[i] = p[i];
    for (uint32_t i = 0; i < sizeof tail; i++) out[last + i] = tail[i];
    return last + (uint32_t)sizeof tail - 1u;
}
uint32_t library_albums(void) { return lib_state == 1u ? lib.n_albums : 0u; }
uint32_t library_artists(void) { return lib_state == 1u ? lib.n_artists : 0u; }
