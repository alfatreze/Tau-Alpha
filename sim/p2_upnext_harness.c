// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Host build of the Up next list with the queue (cores/upnext_core.h, cores/queue_core.h) and of the library screen over them (fw2/transport/browser.c, the real file) with a model library of
 * 3 albums of 4 tracks. Commands: "start POS REPEAT" (the album queue 0..11 at POS) | "next A" (A = 1: the track ended) | "prev" | "add ID NEXT" | "rm I" | "mv I D" | "playnow I" | "shuffle" |
 * "restore" | "peek K" | "key NAME [sel]" (down up left right a b x y l) | "enter". Each command prints "C cur pos | up ids"; keys also print "H head" and "R row" lines. */
#define P2_HOST 1
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint32_t pad;
#define REG_RD(a) ((a) == R_INPUT ? pad : 0u)
#define REG_WR(a, v) do { (void)(a); (void)(v); } while (0)
#include "../fw2/platform/mmio.h"
#include "../fw2/platform/platform.h"
#define cycles() 1u
const char *(*gfx_tr)(const char *s);                    /* cores/trstr_core.h; gfx/gfx.c owns it in the firmware */
#include "../fw2/transport/browser.c"
static queue_t q; static un_t up; static uint16_t ids[16], orig[16]; static uint32_t favs, played = 0xFFFF;
uint8_t lib_state = 1; lp_t lp;
uint16_t *library_queue_buf(void) { return ids; }
uint16_t *library_orig_buf(void) { return orig; }
uint32_t library_br_count(uint8_t k, uint32_t p) { (void)p; return k == BK_HOME ? 4u : k == BK_ALBUMS ? 3u : k == BK_TRACKS_OF ? 4u : k == BK_TRACKS ? 12u : 0u; }
uint32_t library_br_child(uint8_t k, uint32_t p, uint32_t pos) { return k == BK_HOME ? pos : k == BK_TRACKS_OF ? p * 4u + pos : pos; }
void library_br_text(uint8_t k, uint32_t p, uint32_t pos, char *o, uint32_t cap)
{
    static const char *const home[4] = { "ARTISTS", "ALBUMS", "ALL TRACKS", "SHUFFLE ALL" };
    if (k == BK_HOME) snprintf(o, cap, "%s", home[pos]); else if (k == BK_ALBUMS) snprintf(o, cap, "album %u", pos); else snprintf(o, cap, "track %u", library_br_child(k, p, pos));
}
uint32_t library_build_queue(uint8_t k, uint32_t parent, uint32_t pos, uint16_t *out, uint32_t cap, uint32_t *start, uint32_t seed)
{
    (void)cap; (void)seed; *start = pos; uint32_t n = k == BK_TRACKS_OF ? 4u : 12u;
    for (uint32_t i = 0; i < n; i++) out[i] = (uint16_t)(k == BK_TRACKS_OF ? parent * 4u + i : i);
    return n;
}
void library_meta(uint32_t id, char *t, uint32_t tc, char *a, uint32_t ac, char *b, uint32_t bc) { snprintf(t, tc, "track %u", id); if (ac) a[0] = 0; if (bc) b[0] = 0; }
struct ul_s;                                                    /* user playlists: none here (sim/test_p2_playlists.py) */
struct ul_s *ustate_lists(void) { return 0; }
int ustate_lists_save(void) { return 0; }
int ustate_stale(void) { return 0; }
void mp3play_ulist_deleted(uint32_t i) { (void)i; }
uint64_t library_track_key(uint32_t id) { (void)id; return 0; }
void library_ulist_changed(void) {}
const uint16_t *mp3play_queue(uint32_t *n) { *n = 0; return 0; }
uint32_t library_chapters(uint32_t id, uint32_t *f) { (void)id; *f = 0; return 0; }
uint32_t library_chapter_start(uint32_t k) { (void)k; return 0; }
void library_chapter_title(uint32_t k, char *o, uint32_t c) { (void)k; (void)c; o[0] = 0; }
uint32_t library_rate(uint32_t id) { (void)id; return 44100; }
int ustate_present(void) { return 1; }
int ustate_fav(uint32_t t) { return (favs >> t) & 1u; }
int ustate_fav_toggle(uint32_t t) { favs ^= 1u << t; return ustate_fav(t); }
uint32_t mp3play_upnext_add(const uint16_t *v, uint32_t n, int next) { uint32_t i = 0; while (i < n && un_add(&up, v[i], next)) i++; return i; }
const un_t *mp3play_upnext(void) { return &up; }
uint32_t mp3play_upnext_edit(int op, uint32_t i) { if (op == UNE_REMOVE) un_remove(&up, i); else if (op == UNE_CLEAR) un_clear(&up); else i = un_move(&up, i, op == UNE_UP ? -1 : 1); return i; }
void mp3play_upnext_play(uint32_t i) { un_drop(&up, i); played = queue_next(&q, 0); }
uint32_t mp3play_upnext_then(void) { return q.pos + 1u < q.n ? q.ids[q.pos + 1u] : q.repeat == RPT_ALL ? q.ids[0] : 0xFFFFFFFFu; }
void mp3play_play_queue(uint32_t n, uint32_t s, uint32_t k, uint32_t p, int sh, uint32_t seed) { (void)k; (void)p; (void)sh; (void)seed; queue_set(&q, ids, n); q.pos = s; }
static np_info_t np; static uint32_t src_kind = LQ_ALL_NATURAL, src_parent;
const np_info_t *mp3play_np(void) { return &np; }
uint32_t mp3play_queue_src(uint32_t *p) { *p = src_parent; return src_kind; }
uint32_t library_secs(uint32_t id) { return 60u + id; }
int library_src_name(uint8_t k, uint32_t p, char *o, uint32_t c) { o[0] = 0; if (k != BK_TRACKS_OF) return 0; snprintf(o, c, "album %u", p); return 1; }
void library_album_facts(uint32_t a, char *o, uint32_t c, uint32_t *y, uint32_t *n, uint32_t *s) { (void)a; snprintf(o, c, "band"); *y = 2019; *n = 4; *s = 47u * 60u; }
void mp3play_act(uint32_t a, int32_t v) { (void)a; (void)v; }
void mp3play_mark_arm(uint32_t p) { (void)p; }
static void show(uint32_t ret)
{
    printf("C %d %u |", q.n ? (int)queue_cur(&q) : -1, q.pos);
    for (uint32_t i = 0; i < up.n; i++) printf(" %u", up.id[i]);
    printf(" | %u\n", ret);
}
int main(void)
{
    char c[16], k[16]; unsigned a, b;
    q.up = &up; for (uint32_t i = 0; i < 12; i++) ids[i] = (uint16_t)i; queue_set(&q, ids, 12);
    while (scanf("%15s", c) == 1) {
        uint32_t ret = 0;
        if (!strcmp(c, "start") && scanf("%u %u", &a, &b) == 2) { for (uint32_t i = 0; i < 12; i++) ids[i] = (uint16_t)i; queue_set(&q, ids, 12); q.pos = a; q.repeat = (uint8_t)b; }
        else if (!strcmp(c, "next") && scanf("%u", &a) == 1) ret = queue_next(&q, (int)a);
        else if (!strcmp(c, "prev")) ret = queue_prev(&q);
        else if (!strcmp(c, "add") && scanf("%u %u", &a, &b) == 2) ret = (uint32_t)un_add(&up, (uint16_t)a, (int)b);
        else if (!strcmp(c, "rm") && scanf("%u", &a) == 1) un_remove(&up, a);
        else if (!strcmp(c, "mv") && scanf("%u %u", &a, &b) == 2) ret = un_move(&up, a, b ? 1 : -1);
        else if (!strcmp(c, "peek") && scanf("%u", &a) == 1) ret = queue_peek(&q, a);
        else if (!strcmp(c, "shuffle")) queue_shuffle(&q, 7, 1);
        else if (!strcmp(c, "restore")) { for (uint32_t i = 0; i < 12; i++) orig[i] = (uint16_t)i; queue_restore(&q, orig, 12); }
        else if (!strcmp(c, "enter")) browser_enter();
        else if (!strcmp(c, "now") && scanf("%u %u %u", &np.id, &src_kind, &src_parent) == 3) { np.valid = np.id != 99u; np.playing = np.valid; if (!np.valid) np.id = 0; }      /* id 99: nothing is loaded */
        else if (!strcmp(c, "card")) {                          /* the NOW PLAYING row, the cursor and what the screen puts at the right of each row */
            char t[12], a1[24], f[48]; browser_now_t w; const browser_view_t *v = browser_view(); browser_now(&w);
            printf("H %s|%u/%u|%d|sel %u of %u|level %u\n", w.name, w.pos, w.n, w.running, v->sel, v->count, v->level);
            for (uint32_t i = 0; i < v->n; i++) { const int p = browser_right(i, t); printf("R %s|%s|%d\n", v->rows[i], t, p); }
            if (v->level == BK_TRACKS_OF) { const int p = browser_album(a1, sizeof a1, f); printf("R %s|%s|%d\n", a1, f, p); }
        }
        else if (!strcmp(c, "key") && scanf("%15s %u", k, &a) == 2) {
            const uint32_t e = !strcmp(k, "up") ? KEY_UP : !strcmp(k, "down") ? KEY_DOWN : !strcmp(k, "a") ? KEY_A : !strcmp(k, "b") ? KEY_B : !strcmp(k, "x") ? KEY_X : !strcmp(k, "l") ? KEY_L1 : 0u;
            pad = a ? KEY_SELECT : 0u; ret = (uint32_t)browser_key(e);
            const browser_view_t *v = browser_view();
            printf("H %s\n", v->head);
            for (uint32_t i = 0; i < v->n; i++) printf("R %s%s\n", v->rows[i], v->is_fav[i] ? " *" : "");
        } else return 2;
        show(ret);
    }
    return 0;
}
