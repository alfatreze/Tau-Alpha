// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* tools/screens/app.c -- the exact screen preview: the player's own views (fw2/ui), drawing layer, fonts, icons, themes, cover code and meter host, compiled to WebAssembly. This file supplies only what
 * is not a screen: a sample library and track, the transport's state (play, volume, position), the files a card would hold, and the key rules of the main loop (fw2/app/main_player.c, kept in step by hand
 * and named line by line below). Nothing here draws. */
#include "host_pre.h"
#include "engine.h"
#include "../../fw2/platform/mmio.h"
#include "../../fw2/platform/platform.h"
#include "../../fw2/transport/mp3play.h"
#include "../../fw2/transport/browser.h"
#include "../../fw2/stream/library.h"
#include "../../fw2/stream/slot.h"
#include "../../fw2/cores/browse_core.h"
#include "../../fw2/cores/key_repeat.h"
#include "../../fw2/cores/view_core.h"
#include "../../fw2/settings/settings.h"
#include "../../fw2/diagnostics/info_counters.h"
#include "../../fw2/diagnostics/about_page.h"
#include "../../fw2/aout/aout.h"
#include "../../fw2/aout/halcyon.h"
#include "../../fw2/gfx/gfx.h"
#include "../../fw2/gfx/font.h"
#include "../../fw2/ui/views.h"
#include "../../fw2/ui/theme.h"
#include "../../fw2/ui/meter.h"
#include "../../fw2/ui/meters_toc.h"
#include "../../fw2/ui/nowplaying.h"
#include "../../fw2/ui/settings_view.h"
#include "../../fw2/ui/chapters_view.h"
#include "../../fw2/ui/lang.h"
#include "../../fw2/transport/ustate.h"
#include "../../fw2/transport/lyrics_load.h"
#include "../../fw2/cores/lyrics_row.h"
#include "../../fw2/cores/uplist_core.h"
#include "../../fw2/cores/trackkey_core.h"
#include "../../fw2/cores/glyphpack_core.h"
#include "../../fw2/cores/lyrics_core.h"
#include "../../fw2/cores/theme_seeds.h"
#include "../../fw2/cores/thememaker_core.h"
#define EXPORT(n) __attribute__((export_name(#n)))

void *memcpy(void *d, const void *s, unsigned long n) { uint8_t *a = d; const uint8_t *b = s; while (n--) *a++ = *b++; return d; }
void *memset(void *d, int v, unsigned long n) { uint8_t *a = d; while (n--) *a++ = (uint8_t)v; return d; }
void *memmove(void *d, const void *s, unsigned long n) { uint8_t *a = d; const uint8_t *b = s; if (a < b) while (n--) *a++ = *b++; else while (n--) a[n] = b[n]; return d; }
int memcmp(const void *x, const void *y, unsigned long n) { const uint8_t *a = x, *b = y; for (; n--; a++, b++) if (*a != *b) return *a - *b; return 0; }

/* ---- the card: a few files the page hands over ---- */
#define FILES 160u
#define BLOB  0xA0000u
static uint8_t blob[BLOB], bin[0x440000u + 65536u], assets[65536u] __attribute__((aligned(4))), out_rgba[400u * 360u * 4u];
static struct { char path[96]; uint32_t off, len; } files[FILES];
static uint32_t file_n, blob_n, bin_n; static int open_file = -1;
char _tag_start[4096] __attribute__((aligned(16)));
volatile uint32_t host_mph_cache[1024];
uint8_t slot_err, slot_errcode; uint32_t slot_opens, slot_open_fails, slot_open_ms_last, slot_open_ms_max;
static int same(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return *a == *b; }
int slot_open_path(uint32_t slot, const char *path) { (void)slot; open_file = -1; for (uint32_t i = 0; i < file_n; i++) if (same(files[i].path, path)) { open_file = (int)i; return 1; } slot_err = SLOT_E_OPEN; return 0; }
int slot_read_blocking(uint32_t slot, uint32_t off, uint32_t dst, uint32_t len, uint32_t t)
{
    (void)slot; (void)t;
    if (open_file < 0 || len > sizeof _tag_start || (uint64_t)off + len > files[open_file].len) return 0;
    memcpy((void *)(uintptr_t)dst, blob + files[open_file].off + off, len); return 1;
}
static int bin_read(void *c, uint32_t off, uint8_t *d, uint32_t n) { (void)c; if ((uint64_t)off + n > bin_n) return 0; memcpy(d, bin + off, n); return 1; }
uint32_t host_user_themes[(TM_BYTES + 3u) / 4u], host_glyph_cache[(sizeof(gc_t) + 3u) / 4u], host_lyrics[LY_MAX_BLOB / 4u], host_lyric_at[LY_MAX_LINES / 2u + 1u];
char _cold_start, _cold_end; uint8_t host_lang[0x20000u];                /* the literals are in the module's data (host_pre.h); the language file in use */
static uint32_t whole(const char *path, uint8_t *d, uint32_t cap) { if (!slot_open_path(0, path) || files[open_file].len > cap) return 0; memcpy(d, blob + files[open_file].off, files[open_file].len); return files[open_file].len; }
/* a track's words in the records of tau-lyrics.bin, timed: the page writes them as "/lyrics/NN" */
uint32_t lyrics_load(uint32_t id, uint8_t *d, uint32_t cap, uint32_t *f) { char p[] = "/lyrics/00"; p[8] = (char)('0' + id / 10u % 10u); p[9] = (char)('0' + id % 10u); const uint32_t n = whole(p, d, cap); *f = n ? LY_TIMED : 0u; return n; }
uint32_t lang_load(const char *n, uint8_t *d, uint32_t cap) { return whole(n, d, cap); }
uint32_t stream_io_degrade(void) { return 0; }
void stream_io_quiesce(void) { }

/* ---- a sample library (made-up names) ---- */
#define T_PER 8u
static const char *const artists[] = { "Ada Marlow", "Clockwork Harbour", "Field Notes", "Juniper Static", "Low Tide Radio", "Nine Paper Moons" };
static const struct { const char *t; uint8_t artist; } albums[] = { { "Copper Wire", 0 }, { "Glasshouse", 0 }, { "Night Ferry", 1 }, { "Soft Machinery", 2 }, { "Second Draft", 2 }, { "Orbit Garden", 3 }, { "Saltwater Clocks", 4 }, { "Paper Weather", 5 } };
static const char *const titles[] = {
    "Morning Relay", "Kite String", "Under Glass", "Signal Fire", "Slow Arithmetic", "Half Light", "The Long Room", "Postcard", "Greenhouse", "Pane by Pane", "Condensation", "Seedling", "Trellis", "Warm Air", "Latch", "Late Frost",
    "Harbour Lights", "Departures", "Deck Chairs", "Engine Room", "Two Buoys", "Black Water", "Landfall", "Home Port", "Small Motors", "Felt Hammer", "Idle Hands", "Gear Song", "Soft Machinery", "Ribbon Cable", "Dust Cover", "Off Switch",
    "Margin Notes", "Erasure", "Carbon Copy", "Loose Leaf", "Second Draft", "Footnote", "Fair Copy", "The End, Again", "Orbit Garden", "Static Bloom", "Perigee", "Moss", "Telemetry", "Night Shade", "Lagrange", "Drift Seeds",
    "Tide Table", "Saltwater Clocks", "Shingle", "Low Tide Radio", "Groyne", "Kelp", "Marker Buoy", "Slack Water", "Paper Weather", "Origami Rain", "Fold Lines", "Ninth Moon", "Crease", "Lantern", "Cut and Paste", "Blank Page" };
#define N(a) (sizeof(a) / sizeof((a)[0]))
#define N_TRK N(titles)
_Static_assert(N_TRK == N(albums) * T_PER, "every album has eight tracks");
uint8_t lib_state = 1, lib_err; uint32_t lib_n_tracks = N_TRK;
static uint16_t by_title[N_TRK], by_album[N(albums)], queue[16384];
static void cp(char *d, const char *s, uint32_t cap) { uint32_t i = 0; for (; s[i] && i + 1u < cap; i++) d[i] = s[i]; d[i] = 0; }
static int before(const char *a, const char *b) { while (*a && *a == *b) a++, b++; return (uint8_t)*a < (uint8_t)*b; }
static void sort(uint16_t *v, uint32_t n, int alb) { for (uint32_t i = 0; i < n; i++) { uint32_t j = i; for (; j && (alb ? before(albums[i].t, albums[v[j - 1u]].t) : before(titles[i], titles[v[j - 1u]])); j--) v[j] = v[j - 1u]; v[j] = (uint16_t)i; } }
uint32_t library_albums(void) { return N(albums); }
uint32_t library_artists(void) { return N(artists); }
uint32_t library_root(char *o, uint32_t cap) { cp(o, "/Assets/tau/common/", cap); return 19u; }
uint32_t library_chapters(uint32_t id, uint32_t *f) { (void)id; *f = 0; return 0; }
uint32_t library_chapter_start(uint32_t k) { (void)k; return 0; }
void library_chapter_title(uint32_t k, char *o, uint32_t cap) { (void)k; (void)cap; o[0] = 0; }
uint32_t library_rate(uint32_t id) { (void)id; return 44100u; }
uint16_t *library_queue_buf(void) { return queue; }
static uint16_t orig[16384];
uint16_t *library_orig_buf(void) { return orig; }
uint32_t library_secs(uint32_t id) { return (150000u + (id * 7919u) % 170000u) / 1000u; }
uint32_t lyrics_secs(uint32_t id) { return library_secs(id); }
uint64_t library_track_key(uint32_t id) { return id + 1u; }
void library_ulist_changed(void) { }
void library_ulist_moved(uint32_t i, uint32_t a, uint32_t b) { (void)i; (void)a; (void)b; }
void library_ulist_removed(uint32_t i, uint32_t k, uint32_t n) { (void)i; (void)k; (void)n; }
void library_meta(uint32_t id, char *t, uint32_t tc, char *a, uint32_t ac, char *b, uint32_t bc) { cp(t, titles[id % N_TRK], tc); cp(a, artists[albums[id / T_PER % N(albums)].artist], ac); cp(b, albums[id / T_PER % N(albums)].t, bc); }
/* the user-state file: favorites, playlists and the user themes, kept in memory (fw2/transport/ustate.c keeps them on the card) */
static uint32_t favs[(N_TRK + 31u) / 32u] = { 1u << 3 | 1u << 9 | 1u << 16 | 1u << 28, 1u << 8 | 1u << 19 };
static uint8_t ul_bytes[UL_CAP], themes_saved[TM_BYTES]; static uint32_t themes_len; static ul_t lists = { ul_bytes, 0 };
static const uint16_t recent[] = { 16, 17, 40, 41, 8, 9, 57, 24, 32, 49 }, most[] = { 16, 9, 57, 3, 40, 28, 51 };
int ustate_present(void) { return 1; }
int ustate_stale(void) { return 0; }
int ustate_fav(uint32_t t) { return t < N_TRK && (favs[t >> 5] >> (t & 31u) & 1u); }
uint32_t ustate_fav_word(uint32_t w) { return w < N(favs) ? favs[w] : 0u; }
int ustate_fav_toggle(uint32_t t) { if (t >= N_TRK) return -1; favs[t >> 5] ^= 1u << (t & 31u); return ustate_fav(t); }
int ustate_totals(uint32_t n, uint32_t *s, uint32_t *p) { (void)n; *s = 92460u; *p = 418u; return 1; }
struct ul_s *ustate_lists(void) { return &lists; }
int ustate_lists_save(void) { return 1; }
uint32_t ustate_themes_load(uint8_t *d, uint32_t cap) { const uint32_t n = themes_len < cap ? themes_len : cap; memcpy(d, themes_saved, n); return n; }
int ustate_themes_save(const uint8_t *s, uint32_t n) { if (n > sizeof themes_saved) return 0; memcpy(themes_saved, s, n); themes_len = n; return 1; }
static uint32_t fav_at(uint32_t want) { uint32_t n = 0; for (uint32_t i = 0; i < N_TRK; i++) if (ustate_fav(i)) { if (n == want) return i; n++; } return want == ~0u ? n : TK_MISSING; }
static uint32_t ul_track(uint32_t i, uint32_t k) { return i < ul_count(&lists) && k < ul_n(&lists, i) ? (uint32_t)ul_key(&lists, i, k) - 1u : TK_MISSING; }
static uint32_t first_album(uint32_t ar, uint32_t *n) { uint32_t f = N(albums); *n = 0; for (uint32_t i = 0; i < N(albums); i++) if (albums[i].artist == ar) { if (f == N(albums)) f = i; ++*n; } return f; }
uint32_t library_br_count(uint8_t k, uint32_t p)
{
    uint32_t n;
    switch (k) { case BK_HOME: return 8u; case BK_FAVS: return fav_at(~0u); case BK_MOST: return N(most); case BK_RECENT: return N(recent); case BK_LISTS: return ul_count(&lists) + 1u; case BK_ULIST: return p < ul_count(&lists) ? ul_n(&lists, p) : 0u; case BK_ARTISTS: return N(artists); case BK_ALBUMS: return N(albums); case BK_ALBUMS_OF: first_album(p, &n); return n; case BK_TRACKS_OF: return T_PER; case BK_TRACKS: return N_TRK; default: return 0; }
}
uint32_t library_br_child(uint8_t k, uint32_t p, uint32_t i)
{
    uint32_t n;
    switch (k) { case BK_HOME: { static const uint8_t order[8] = { 5, 4, 7, 6, 0, 1, 2, 3 }; return order[i & 7u]; } case BK_FAVS: return fav_at(i); case BK_MOST: return most[i % N(most)]; case BK_RECENT: return recent[i % N(recent)]; case BK_LISTS: return i < ul_count(&lists) ? BL_USER | i : BL_NEW; case BK_ULIST: return ul_track(p, i); case BK_ARTISTS: return i; case BK_ALBUMS: return by_album[i % N(albums)]; case BK_ALBUMS_OF: return first_album(p, &n) + i; case BK_TRACKS_OF: return p * T_PER + i; case BK_TRACKS: return by_title[i % N_TRK]; default: return 0; }
}
void library_br_text(uint8_t k, uint32_t p, uint32_t i, char *o, uint32_t cap)
{
    static const char *const home[8] = { "ARTISTS", "ALBUMS", "ALL TRACKS", "SHUFFLE ALL", "PLAYLISTS", "FAVORITES", "MOST PLAYED", "RECENT" };
    const uint32_t c = library_br_child(k, p, i);
    if (k == BK_LISTS) { if (c & BL_NEW) cp(o, "+ NEW PLAYLIST", cap); else (void)ul_name(&lists, i, o, cap); return; }
    cp(o, k == BK_HOME ? home[c & 7u] : k == BK_ARTISTS ? artists[c % N(artists)] : k == BK_ALBUMS || k == BK_ALBUMS_OF ? albums[c % N(albums)].t : titles[c % N_TRK], cap);
}
int library_src_name(uint8_t k, uint32_t p, char *o, uint32_t cap)
{
    o[0] = 0;
    if (k == BK_TRACKS_OF && p < N(albums)) cp(o, albums[p].t, cap); else if (k == BK_ALBUMS_OF && p < N(artists)) cp(o, artists[p], cap); else if (k == BK_ULIST && p < ul_count(&lists)) (void)ul_name(&lists, p, o, cap);
    return o[0] != 0;
}
void library_album_facts(uint32_t a, char *artist, uint32_t cap, uint32_t *year, uint32_t *n, uint32_t *secs)
{
    artist[0] = 0; *year = *n = *secs = 0; if (a >= N(albums)) return;
    cp(artist, artists[albums[a].artist], cap); *year = 2008u + a * 5u % 17u; *n = T_PER; for (uint32_t i = 0; i < T_PER; i++) *secs += library_secs(a * T_PER + i);
}
uint32_t library_build_queue(uint8_t k, uint32_t p, uint32_t pos, uint16_t *q, uint32_t cap, uint32_t *start, uint32_t seed)
{
    (void)cap; *start = pos;
    if (k == BK_FAVS || k == BK_MOST || k == BK_RECENT || k == BK_ULIST) { const uint32_t n = library_br_count(k, p); for (uint32_t i = 0; i < n; i++) q[i] = (uint16_t)library_br_child(k, p, i); return n; }
    if (k == BK_TRACKS_OF) { for (uint32_t i = 0; i < T_PER; i++) q[i] = (uint16_t)(p * T_PER + i); return T_PER; }
    for (uint32_t i = 0; i < N_TRK; i++) q[i] = k == BK_TRACKS ? by_title[i] : (uint16_t)i;
    if (k == LQ_ALL_SHUFFLED) { *start = 0; for (uint32_t i = N_TRK - 1u; i; i--) { seed = seed * 1664525u + 1013904223u; const uint32_t j = (seed >> 8) % (i + 1u); const uint16_t t = q[i]; q[i] = q[j]; q[j] = t; } }
    return N_TRK;
}

/* ---- the transport's state ---- */
lp_t lp; stream_t lp_stream; mp_t mp; caps_t caps; aout_stats_t aout_stats; settings_stats_t settings_stats; uint8_t mp3play_accept_all;
const char p2_ver_field[48] = "TAUVER:0.9.0-dev"; uint32_t counters_uptime_s; mc_t counters_up_clk;
static np_info_t np; static uint32_t pref[PREF_COUNT] = { 94, 0, 0, 0, 0, 1, 0, 0 }, pos_ms, len_ms, a16, cymo_off;
static un_t up; static uint32_t xfeed;
static void track_id(uint32_t id)
{
    const uint32_t al = id / T_PER;
    lp.cur_id = id; np.id = id; np.gen++; np.valid = 1; np.rate = 44100u; pos_ms = 0; len_ms = 150000u + (id * 7919u) % 170000u;
    cp(np.title, titles[id], sizeof np.title); cp(np.artist, artists[albums[al].artist], sizeof np.artist); cp(np.album, albums[al].t, sizeof np.album);
    cp(np.quality, id & 1u ? "FLAC 16/44.1 STEREO" : "MP3 320K 44.1K STEREO", sizeof np.quality); cp(np.cover, "/cover", sizeof np.cover);
}
static void track(uint32_t qi) { lp.cur_pos = qi; track_id(queue[qi]); }
static void np_sync(void)
{
    np.playing = mp.playing; np.held = mp.held; np.volume = pref[PREF_VOLUME]; np.rg_mode = pref[PREF_RG]; np.repeat = pref[PREF_REPEAT]; np.shuffle = pref[PREF_SHUFFLE]; np.tempo_q8 = 256u;
    np.pos = (uint32_t)((uint64_t)pos_ms * np.rate / 1000u); np.total = (uint32_t)((uint64_t)len_ms * np.rate / 1000u); if (!np.scrub) np.pos_shown = np.pos;
    lp.repeat = np.repeat; lp.shuffle = np.shuffle; lp.state = np.playing;
}
const np_info_t *mp3play_np(void) { return &np; }
uint32_t mp3play_library(uint32_t *e, uint32_t *n) { *e = 0; *n = lib_n_tracks; return lib_state; }
uint32_t mp3play_degrade_now(void) { return 0; }
uint32_t mp3play_paused_now(void) { return !mp.playing || mp.held; }
void mp3play_io_quiesce(void) { }
void mp3play_mark_arm(uint32_t p) { (void)p; }
static uint32_t qsrc_kind = LQ_ALL_NATURAL, qsrc_parent;
uint32_t mp3play_queue_src(uint32_t *p) { *p = qsrc_parent; return qsrc_kind; }
void mp3play_play_queue(uint32_t n, uint32_t start, uint32_t k, uint32_t p, int sh, uint32_t seed) { (void)seed; if (!n) return; qsrc_kind = k; qsrc_parent = p; lp.qn = n; pref[PREF_SHUFFLE] = (uint32_t)(sh != 0); mp.playing = 1; mp.held = 0; track(start < n ? start : 0u); np_sync(); }
void mp3play_act(uint32_t act, int32_t arg)
{
    const uint32_t q = lp.qn ? lp.qn : 1u;
    switch (act) {
    case MPA_PLAYPAUSE: if (!mp.playing) mp.playing = 1; else mp.held = !mp.held; break;
    case MPA_RESTART: pos_ms = 0; mp.playing = 1; mp.held = 0; break;
    case MPA_NEXT: if (up.n) track_id(un_take(&up)); else track((lp.cur_pos + 1u) % q); break;
    case MPA_PREV: track((lp.cur_pos + q - 1u) % q); break;
    case MPA_SEEK: { static const int32_t st[4] = { 10000, 30000, 60000, 120000 }; int32_t v = (int32_t)pos_ms + arg * st[pref[PREF_SEEKSTEP] & 3u]; pos_ms = (uint32_t)(v < 0 ? 0 : v > (int32_t)len_ms ? (int32_t)len_ms : v); break; }
    case MPA_SEEK_ABS: pos_ms = (uint32_t)((uint64_t)(uint32_t)arg * 1000u / 44100u); if (pos_ms > len_ms) pos_ms = len_ms; break;
    case MPA_VOL: { int32_t v = (int32_t)pref[PREF_VOLUME] + arg; pref[PREF_VOLUME] = (uint32_t)(v < 0 ? 0 : v > 100 ? 100 : v); break; }
    case MPA_ALBUM: track((lp.cur_pos + (arg > 0 ? T_PER : q - T_PER % q)) % q); break;
    case MPA_REPEAT: pref[PREF_REPEAT] = (pref[PREF_REPEAT] + 1u) % 3u; break;
    case MPA_SHUFFLE: pref[PREF_SHUFFLE] ^= 1u; break;
    default: break;
    }
    np_sync();
}
void mp3play_scrub_set(uint32_t on, uint32_t p) { np.scrub = on; if (on) np.pos_shown = p; }
uint32_t mp3play_pref_get(uint32_t i) { return i < PREF_COUNT ? pref[i] : 0u; }
void mp3play_pref_set(uint32_t i, uint32_t v) { if (i < PREF_COUNT) { if (i == PREF_STRETCH && v != pref[i]) pref[PREF_SPEED] = 0; pref[i] = v; } np_sync(); }
uint32_t mp3play_xfeed_get(void) { return xfeed; }
void mp3play_xfeed_set(uint32_t v) { xfeed = v & 3u; }
int mp3play_xfeed_present(void) { return 1; }
const un_t *mp3play_upnext(void) { return &up; }
const uint16_t *mp3play_queue(uint32_t *n) { *n = lp.qn; return queue; }
uint32_t mp3play_upnext_add(const uint16_t *ids, uint32_t n, int next) { uint32_t i = 0; while (i < n && un_add(&up, ids[i], next)) i++; return i; }
uint32_t mp3play_upnext_edit(int op, uint32_t i) { if (op == UNE_REMOVE) un_remove(&up, i); else if (op == UNE_CLEAR) un_clear(&up); else i = un_move(&up, i, op == UNE_UP ? -1 : 1); return i; }
void mp3play_upnext_play(uint32_t i) { if (i >= up.n) return; un_drop(&up, i); track_id(un_take(&up)); np_sync(); }
uint32_t mp3play_upnext_then(void) { return lp.qn && lp.cur_pos + 1u < lp.qn ? queue[lp.cur_pos + 1u] : pref[PREF_REPEAT] == 1u && lp.qn ? queue[0] : 0xFFFFFFFFu; }
void mp3play_ulist_deleted(uint32_t i) { (void)i; }
uint32_t mp3play_a16_get(void) { return a16; }
void mp3play_a16_set(uint32_t v) { a16 = v; }
int aout_cymo_user_is_off(void) { return (int)cymo_off; }
void aout_cymo_user_off(int v) { cymo_off = (uint32_t)v; }

static void none(void) { }
static void none_u(uint32_t k) { (void)k; }
static int yes(uint32_t k) { (void)k; return 1; }
static uint32_t no(void) { return 0; }
static void none_p(const uint8_t *p, uint32_t n) { (void)p; (void)n; }
static const views_diag_t pages = { about_page_init, none_u, about_page_draw, none, none, yes, none, none, no, none, none, none_p, about_page_init, about_page_key, about_page_draw };

/* ---- what the page calls ---- */
EXPORT(scr_blob)   uint8_t *scr_blob(void) { return blob + blob_n; }
EXPORT(scr_blob_room) uint32_t scr_blob_room(void) { return BLOB - blob_n; }
EXPORT(scr_bin)    uint8_t *scr_bin(void) { return bin; }
EXPORT(scr_bin_cap) uint32_t scr_bin_cap(void) { return sizeof bin; }
EXPORT(scr_assets) uint8_t *scr_assets(void) { return assets; }
EXPORT(scr_audio)  host_audio_t *scr_audio(void) { return &host_audio; }
EXPORT(scr_text)   char *scr_text(void) { static char t[128]; return t; }
/* the file just written at scr_blob() under the name in scr_text() */
EXPORT(scr_file)   uint32_t scr_file(uint32_t len)
{
    const char *nm = scr_text(); uint32_t i = 0; while (i < file_n && !same(files[i].path, nm)) i++;
    if (i >= FILES || len > BLOB - blob_n) return 0;
    cp(files[i].path, nm, sizeof files[i].path); files[i].off = blob_n; files[i].len = len; blob_n += (len + 3u) & ~3u; if (i == file_n) file_n++; return 1;
}
EXPORT(scr_boot)   uint32_t scr_boot(uint32_t bin_len)            /* main_player.c main(): the order is the player's */
{
    bin_n = bin_len <= sizeof bin ? bin_len : 0u; host_now = 1000000u;
    caps = (caps_t){ .ring = 1, .gain = 1, .cymo = 1, .halcyon = 1, .poly = 1, .lpc = 1, .wave = 1, .stats = 1, .spec = 1, .dbuf = 1, .under = 1, .font = 1, .core_version = P2_CORE_VERSION };
    font_cur = 255u; font_select(0u); font_changed = 0;               /* the glyph memory holds font 0 when the bitstream powers up */
    sort(by_title, N_TRK, 0); sort(by_album, N(albums), 1);
    halcyon_init(); meters_init(); theme_init(); theme_user_load();
    ul_clear(&lists); { static const char *const n[2] = { "Late train", "Sunday" }; for (uint32_t i = 0; i < 2u; i++) { ul_create(&lists, n[i]); for (uint32_t k = 0; k < 6u; k++) ul_add(&lists, i, library_track_key((k * 11u + i * 5u + 2u) % N_TRK)); } }
    const int ok = meters_packs_load_file(bin_read, (void *)2);
    settings_view_init_choices();
    lp.qn = N_TRK; for (uint32_t i = 0; i < N_TRK; i++) queue[i] = (uint16_t)i;
    mp.playing = 1; track(16u); pos_ms = 28000u; np_sync();
    views_set_diag(&pages); views_init();
    return (uint32_t)ok;
}
/* The user themes, as the player's own section (cores/thememaker_core.h) written at scr_assets(): read as at boot. Returns how many were accepted. */
EXPORT(scr_user)   uint32_t scr_user(uint32_t len) { if (!ustate_themes_save(assets, len)) return 0; theme_user_load(); theme_reapply(); settings_view_init_choices(); return ((tm_set_t *)host_user_themes)->n; }
EXPORT(scr_user_at) uint8_t *scr_user_at(void) { return (uint8_t *)host_user_themes; }
EXPORT(scr_user_first) uint32_t scr_user_first(void) { return theme_user_first(); }
/* The record of a built-in theme, and the one MY THEMES > NEW makes of it (the colours it is drawn with become the picks). */
EXPORT(scr_seed)   const uint8_t *scr_seed(uint32_t i) { return i < TH_BUILTIN_N ? (const uint8_t *)&th_builtin[i] : 0; }
EXPORT(scr_copy)   uint8_t *scr_copy(uint32_t i) { static tm_set_t one; if (i >= TH_BUILTIN_N) return 0; one.n = 0; (void)tm_new(&one, &th_builtin[i]); return (uint8_t *)&one.t[0]; }
/* What the editor on the Pocket offers for a colour of user theme `slot` (its Y button); the colour itself when it reads already. */
EXPORT(scr_suggest) uint32_t scr_suggest(uint32_t slot, uint32_t mode, uint32_t which, uint32_t acc) { const tm_set_t *s = (const tm_set_t *)host_user_themes; return slot < s->n ? tm_suggest(&s->t[slot], mode, which, acc) : 0u; }
EXPORT(scr_grid)   uint32_t scr_grid(uint32_t col, uint32_t row) { return tm_grid(col, row); }
/* The theme file changed: read it again (fw2/ui/theme_file.c checks it whole, as at boot) and select a theme. Returns the loader's code, 0 = accepted. */
EXPORT(scr_themes) uint32_t scr_themes(uint32_t len) { theme_file_load(assets, len); settings_view_init_choices(); return th_file_err; }
EXPORT(scr_theme)  void scr_theme(uint32_t t, uint32_t mode, uint32_t accent) { th_theme = 255u; theme_set(t, mode, accent); }      /* 255: apply even when the numbers are the same (the colours behind them changed) */
EXPORT(scr_theme_count) uint32_t scr_theme_count(void) { return theme_count(); }
EXPORT(scr_get)    uint32_t scr_get(uint32_t what)
{
    extern uint32_t packs_last_fault, packs_last_pc; uint32_t r, e, f, s;
    switch (what) { case 0: return views_cur(); case 1: return th_theme; case 2: return th_pol; case 3: return th_pal; case 4: return meters_cur(); case 5: return meter_count; case 6: return font_cur; case 7: return packs_last_fault;
                    case 8: return packs_last_pc; case 9: return meters_pack_state(meters_cur()); case 10: return halcyon_sel; case 11: return mp3play_paused_now(); case 12: meters_pack_info(&r, &e, &f, &s); return f; case 13: return meter_stats.struck;
                    case 14: return np.volume; case 15: return meters_preset_of(meters_cur()); case 16: return meters_npre(meters_cur()); default: return 0; }
}
EXPORT(scr_name)   const char *scr_name(uint32_t row) { static char b[32]; return meters_row_name(row, b, sizeof b); }
EXPORT(scr_role)   uint32_t scr_role(uint32_t r) { return r < TR_COUNT ? th_role[r] : 0u; }
EXPORT(scr_view)   void scr_view(uint32_t v) { if (v < VIEW_COUNT && v != views_cur()) views_switch((int)v); }
EXPORT(scr_meter)  void scr_meter(uint32_t row) { meters_select(row); }
EXPORT(scr_preset) void scr_preset(uint32_t p) { meters_preset_select(meters_cur(), p); }
EXPORT(scr_lang)   uint32_t scr_lang(uint32_t v) { ui_lang_set(v); return ui_lang(); }
EXPORT(scr_play)   void scr_play(uint32_t id, uint32_t ms) { if (id < N_TRK) { track_id(id); pos_ms = ms; mp.playing = 1; mp.held = 0; np_sync(); } }
EXPORT(scr_font)   void scr_font(uint32_t f) { font_select(f); }
EXPORT(scr_art)    void scr_art(uint32_t on) { np_art_on = (uint8_t)on; views_refresh(); }
/* The sample track's own words, for a comparison with a real screenshot: field 0 title, 1 artist, 2 album, 3 quality, from scr_text() */
EXPORT(scr_track)  void scr_track(uint32_t field) { char *d[4] = { np.title, np.artist, np.album, np.quality }; if (field < 4u) cp(d[field], scr_text(), field == 3u ? 32u : 64u); np.gen++; }
EXPORT(scr_place)  void scr_place(uint32_t ms, uint32_t total_ms, uint32_t index, uint32_t of, uint32_t volume) { pos_ms = ms; len_ms = total_ms; lp.cur_pos = index; lp.qn = of; pref[PREF_VOLUME] = volume; np_sync(); }
EXPORT(scr_window) void scr_window(void) { host_window(); }
/* One pass of the main loop (fw2/app/main_player.c), `ms` later, with these buttons held. */
EXPORT(scr_step)   void scr_step(uint32_t ms, uint32_t keys)
{
    static uint32_t prev, sel_used, st_used; static kr_t kr_pad, kr_vol;
    host_now += ms * (CLK_HZ / 1000u);
    if (!mp3play_paused_now()) { pos_ms += ms; if (len_ms && pos_ms >= len_ms) mp3play_act(MPA_NEXT, 0);      /* 0: the length is not known */ }
    np_sync();
    uint32_t edge = keys & ~prev; const uint32_t rel = prev & ~keys, now = cycles(); prev = keys;
    const uint32_t cur = views_cur(), np_like = (cur == V_NOWPLAYING || cur == V_FULLSCREEN); uint32_t rep = 0;
    if (cur == V_LIBRARY || cur == V_CHAPTERS || cur == V_SETTINGS || cur == V_INFO || cur == V_CONFIGURE || cur == V_CONTROLS || cur == V_HELP || cur == V_ABOUT || cur == V_THEMEEDIT) edge = kr_step(&kr_pad, edge, keys, KEY_UP | KEY_DOWN | KEY_LEFT | KEY_RIGHT, now, CLK_HZ * 2u / 5u, CLK_HZ / 14u, &rep);
    else if (np_like && !(keys & KEY_SELECT)) edge = kr_step(&kr_vol, edge, keys, KEY_UP | KEY_DOWN, now, CLK_HZ * 2u / 5u, CLK_HZ / 14u, &rep);
    if (edge & KEY_SELECT) sel_used = 0;
    if (edge & KEY_START) st_used = 0;
    if ((keys & KEY_SELECT) && (edge & ~KEY_SELECT)) sel_used = 1;
    if ((keys & KEY_START) && (edge & ~KEY_START)) st_used = 1;
    const uint32_t lr = nowplaying_lr(keys, edge, rel, now, np_like);
    if (((edge & KEY_START) && (keys & KEY_SELECT)) || ((edge & KEY_SELECT) && (keys & KEY_START))) { }      /* the Report page is a diagnostic: not in the preview */
    else if ((rel & KEY_START) && !st_used) views_switch(cur == V_SETTINGS || cur == V_LIBRARY || cur == V_CHAPTERS || cur == V_HALCYON || cur == V_CONFIGURE || cur == V_CONTROLS || cur == V_HELP || cur == V_ABOUT || cur == V_THEMEEDIT ? V_NOWPLAYING : V_SETTINGS);
    else if ((rel & KEY_SELECT) && !sel_used) { if (cur == V_LIBRARY) { if (!browser_typing()) views_input(KEY_B); } else if (cur != V_THEMEEDIT) views_switch(np_like ? V_LIBRARY : V_NOWPLAYING); }
    else if ((keys & KEY_SELECT) && (edge & KEY_B)) views_switch(np_like ? V_ABOUT : V_NOWPLAYING);
    else if (np_like) {
        if ((keys & KEY_START) && (edge & KEY_X)) views_switch(V_CONFIGURE);
        else if ((keys & KEY_START) && (edge & KEY_Y)) (void)chapters_view_open_playing();
        else if (keys & KEY_SELECT) {
            if (edge & KEY_UP) mp3play_act(MPA_ALBUM, -1);
            if (edge & KEY_DOWN) mp3play_act(MPA_ALBUM, 1);
            if (edge & KEY_LEFT) mp3play_act(MPA_SEEK, -1);
            if (edge & KEY_RIGHT) mp3play_act(MPA_SEEK, 1);
            if (edge & KEY_L1) mp3play_act(MPA_REPEAT, 0);
            if (edge & KEY_Y) views_switch(cur == V_FULLSCREEN ? V_NOWPLAYING : V_FULLSCREEN);
            if (edge & KEY_X) meters_preset_next();
            if ((edge & KEY_A) && np.valid) (void)ustate_fav_toggle(np.id);
        } else { if (lr) mp3play_act(lr & KEY_RIGHT ? MPA_NEXT : MPA_PREV, 0); if (edge) views_input(edge); }
    }
    else if (edge) views_input(edge);
    (void)counters_uptime_tick(now, CLK_HZ);
    ui_lang_ensure(); lyrics_service();
    if (theme_take_changed() | font_take_changed()) views_refresh();
    views_mark(); views_flush();
}
EXPORT(scr_pixels) uint8_t *scr_pixels(void) { host_screen(out_rgba); return out_rgba; }
EXPORT(scr_raw)    const uint16_t *scr_raw(void) { return host_shown(); }
