// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The user playlists end to end on a computer: the real fw2/stream/library.c and fw2/transport/browser.c over a library index file, with a model of the card, PSRAM, the user-state
 * file and the player. argv: LIBRARY.tdb [PLST hex]. Commands: "key NAME SELECT" (up down left right a b x y l r) | "wait MS" (then the view is read). After each:
 * "H head" "R row" lines, "K layout len text" on the keyboard, "Q ids" after a play, "P hex saves" (the playlist section). */
#define P2_HOST 1
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
static uint32_t cyc = 1u, pad;
static uint32_t reg_rd(uint32_t a) { if (a == 0x8000000Cu) return cyc; if (a == 0x8000003Cu) return pad; if (a == 0x80000088u) return 0x50535231u; if (a == 0x800000A0u) return 1u << 16; return 0; }
static void reg_wr(uint32_t a, uint32_t v) { (void)a; (void)v; }
#define REG_RD(a) reg_rd(a)
#define REG_WR(a, v) reg_wr((a), (v))
static uint8_t libmem[0x400000] __attribute__((aligned(16)));
static uint8_t namesmem[0x100000] __attribute__((aligned(16)));
static uint16_t queuemem[16384], origmem[16384];
static uint8_t tagwin[4096] __attribute__((aligned(16)));
static uint64_t ulwant[400]; static uint16_t ulids[400];
#define LIB_IMG ((volatile uint8_t *)libmem)
#define NAMES_IMG ((volatile uint8_t *)namesmem)
#define LIB_Q queuemem
#define LIB_ORIG origmem
#define LIB_TAGWIN tagwin
#define UL_WANT ulwant
#define UL_IDS ulids
#include "../fw2/platform/mmio.h"
#include "../fw2/stream/slot.h"
static uint8_t *file5; static uint32_t fsz5;
int slot_read_blocking(uint32_t slot, uint32_t off, uint32_t dst_off, uint32_t len, uint32_t to)
{
    (void)dst_off; (void)to;
    if (slot != 5u || (uint64_t)off + len > fsz5) return 0;
    memcpy(tagwin, file5 + off, len);
    return 1;
}
int slot_open_path(uint32_t slot, const char *path) { (void)slot; (void)path; return 0; }
uint8_t slot_err;
const char *(*gfx_tr)(const char *s);                    /* cores/trstr_core.h; gfx/gfx.c owns it in the firmware */
#include "../fw2/stream/library.c"
#include "../fw2/transport/browser.c"
static uint8_t plmem[UL_CAP]; static ul_t pl = { plmem, 0 }; static int saves;
ul_t *ustate_lists(void) { return &pl; }
int ustate_lists_save(void) { saves++; return 1; }
int ustate_stale(void) { return 0; }
void mp3play_ulist_deleted(uint32_t i) { (void)i; }
static const ul_t *lists_ro(void) { return &pl; }
int ustate_present(void) { return 1; }
int ustate_fav(uint32_t t) { (void)t; return 0; }
int ustate_fav_toggle(uint32_t t) { (void)t; return 1; }
lp_t lp;
static uint32_t added; static un_t up;
uint32_t mp3play_upnext_add(const uint16_t *v, uint32_t n, int next) { (void)v; (void)next; added += n; return n; }
const un_t *mp3play_upnext(void) { return &up; }
uint32_t mp3play_upnext_edit(int op, uint32_t i) { (void)op; return i; }
void mp3play_upnext_play(uint32_t i) { (void)i; }
uint32_t mp3play_queue_src(uint32_t *p) { *p = 0; return LQ_ALL_NATURAL; }
uint32_t mp3play_upnext_then(void) { return 0xFFFFFFFFu; }
static char played[512];
static uint32_t queued;
const uint16_t *mp3play_queue(uint32_t *n) { *n = queued; return queuemem; }
void mp3play_play_queue(uint32_t n, uint32_t s, uint32_t k, uint32_t p, int sh, uint32_t seed)
{
    (void)sh; (void)seed; queued = n; int m = snprintf(played, sizeof played, "Q %u %u %u %u:", n, s, k, p);
    for (uint32_t i = 0; i < n && i < 40u; i++) m += snprintf(played + m, sizeof played - (size_t)m, " %u", queuemem[i]);
}
const np_info_t *mp3play_np(void) { static np_info_t np; return &np; }
void mp3play_act(uint32_t a, int32_t v) { (void)a; (void)v; }
void mp3play_mark_arm(uint32_t p) { (void)p; }
uint16_t *library_queue_buf_model(void) { return queuemem; }
int main(int argc, char **argv)
{
    if (argc < 2) return 2;
    { FILE *f = fopen(argv[1], "rb"); if (!f) return 3; fseek(f, 0, SEEK_END); fsz5 = (uint32_t)ftell(f); fseek(f, 0, SEEK_SET); file5 = malloc(fsz5); if (fread(file5, 1, fsz5, f) != fsz5) return 3; fclose(f); }
    ul_clear(&pl);
    if (argc > 2) { pl.len = (uint32_t)strlen(argv[2]) / 2u; for (uint32_t i = 0; i < pl.len; i++) { unsigned v; sscanf(argv[2] + 2u * i, "%2x", &v); plmem[i] = (uint8_t)v; } if (!ul_valid(&pl)) return 4; }
    library_load();
    if (lib_state != 1) return 5;
    library_set_ulists(lists_ro);
    browser_enter();
    char c[16], k[16]; unsigned a;
    while (scanf("%15s", c) == 1) {
        played[0] = 0; int ret = 0;
        if (!strcmp(c, "key") && scanf("%15s %u", k, &a) == 2) {
            const uint32_t e = !strcmp(k, "up") ? KEY_UP : !strcmp(k, "down") ? KEY_DOWN : !strcmp(k, "left") ? KEY_LEFT : !strcmp(k, "right") ? KEY_RIGHT : !strcmp(k, "a") ? KEY_A :
                               !strcmp(k, "b") ? KEY_B : !strcmp(k, "x") ? KEY_X : !strcmp(k, "y") ? KEY_Y : !strcmp(k, "l") ? KEY_L1 : !strcmp(k, "r") ? KEY_R1 : !strcmp(k, "select") ? KEY_SELECT : 0u;
            pad = a ? KEY_SELECT : 0u; cyc += CLK_HZ / 20u; ret = browser_key(e);
        } else if (!strcmp(c, "wait") && scanf("%u", &a) == 1) cyc += CLK_HZ / 1000u * a;
        else return 2;
        const browser_view_t *v = browser_view();
        printf("S %u %d\nH %s\n", v->page, ret, v->head);
        for (uint32_t i = 0; i < v->n; i++) printf("R %s\n", v->rows[i]);
        if (v->page == 3u) printf("K %u %u %u %s|%s\n", v->kb->layout, v->kb->len, v->kb->pend, v->kb->text, v->rows[0]);
        if (played[0]) printf("%s\n", played);
        printf("P "); for (uint32_t i = 0; i < pl.len; i++) printf("%02x", plmem[i]); printf(" %d\n", saves);
    }
    return 0;
}
