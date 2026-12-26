// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* not on a hot path: smaller code is what the 192 KB link needs */
#include "nowplaying.h"
#include "../gfx/gfx.h"
#include "../gfx/icon.h"
#include "../platform/mmio.h"
#include "../transport/mp3play.h"
#include "../cores/nowplaying_core.h"
#include "../cores/marquee_core.h"
#include "meter.h"
#include "../cores/artrecolor_core.h"
#include "../art/art.h"
#include "helios.h"
#include "theme.h"
#include "../aout/halcyon.h"
#include "../aout/aout.h"
#include "regions.h"
#include "ui_consts.h"
#include "views.h"
#include "../cores/controls_core.h"
#include "../cores/help_core.h"
#include "../cores/scrub_core.h"
#include "../transport/browser.h"
#include "../transport/ustate.h"

/* The layout is ui_consts.h's NP_* (Figma "now-playing"); one font for all text (the font chosen in Appearance). */
#define BG   UI_BG_SCREEN
#define FG   UI_WHITE
#define DIM  UI_DIM
#define ACC  UI_ACCENT
#define TRK  UI_TRACK
#define PAN  UI_PANEL
#define BAR  UI_CHROME            /* the bottom bar has its own colours: a theme's footer need not be its panel */
#define BFG  UI_ON_CHROME
#define BOFF UI_ON_CHROME_DIM
#define BON  UI_CHROME_ACTIVE

#if P2_WIDE
#define FIELD_MAX 64u         /* the docked layouts' text boxes are up to 480 px wide */
#else
#define FIELD_MAX 40u
#endif
/* A string wider than its box scrolls (cores/marquee_core.h): the same text, dropping characters from the left, drawn through put() like any other change. Slots 1..3 = title, artist, album. */
static mq_t mq[4];
static void put_scroll(uint32_t slot, uint32_t x, uint32_t y, const char *s, uint16_t fg, uint32_t max_w, uint16_t bg);
uint8_t np_art_on = 1;                       /* Settings > Appearance > Album art (not persisted) */
static uint32_t cache[12];             /* per text row: a hash of the text it shows, 0 = nothing (the text itself was 480 bytes of on-chip RAM, 768 with the docked layouts) */
#if P2_WIDE
/* The layouts, in this order: the handheld one (the values of ui_consts.h and regions.h without P2_WIDE; sim/test_p2_layout.py compares them), then np_dock_view's three. */
static const np_lay_t np_lays[4] = {
    /*  cover          meta      pill title artist album fault   progress       time centre   meter              head      foot */
    {  8u,  8u, 128u, 152u, 240u,  22u,  58u,  84u, 106u, 130u,  18u, 364u, 297u, 307u, 200u,  16u, 368u, 154u, 276u,   0u, 154u, 276u },
    { 20u, 20u, 192u,  20u, 232u, 224u, 250u, 272u, 294u, 312u, 276u, 344u, 286u, 296u, 448u, 276u, 344u,  20u, 274u,  20u, 330u, 276u },      /* SIDE BY SIDE */
    { 20u, 42u, 256u, 300u, 320u,  42u,  70u,  92u, 114u, 134u, 300u, 320u, 276u, 286u, 460u, 300u, 320u, 154u, 264u,  42u, 298u, 266u },      /* BIG COVER */
    {  8u,  8u, 128u, 152u, 480u,  22u,  58u,  84u, 106u, 130u,  18u, 604u, 297u, 307u, 320u,  16u, 608u, 154u, 276u,   0u, 154u, 276u } };    /* FULL WIDTH: the handheld layout, stretched */
const np_lay_t *np_lay = &np_lays[0];
uint8_t np_dock_view;
static void layout_pick(uint32_t fallback)          /* the fallback screens have one layout for the Dock, the stretched one: their text needs the width */
{
    np_lay = &np_lays[GFX_W <= 400u ? 0u : fallback || np_dock_view > 2u ? 3u : 1u + np_dock_view];
    hl_rows(&helios, R_NP_HEAD, NP_HEAD_Y0, NP_HEAD_Y1); hl_rows(&helios, R_NP_METER, NP_METER_Y0, NP_METER_Y1); hl_rows(&helios, R_NP_FOOT, NP_FOOT_Y0, NP_FOOT_Y1);
}
#else
#define layout_pick(f) ((void)0)
#endif
static uint32_t bar_px = UI_NONE32, last_gen = UI_NONE32, art_gen = UI_NONE32, art_state = UI_NONE8, pill_sig = UI_NONE32, bar_sig = UI_NONE32, st_sig = UI_NONE32, bar_scrub = UI_NONE32;
static uint32_t bar_sx = UI_NONE32;                   /* the seek bar's drawn width */

/* Draw `s` on the row at y if it differs from what the row holds (the row is cleared first; cells draw their own background). `max_w` trims a long string to the pixel width. mode: 0 left at x, 1 right-aligned
 * to x, 2 centred on x. */
static void put(uint32_t slot, uint32_t x, uint32_t y, const char *s, uint16_t fg, uint32_t max_w, int mode, uint16_t bg)
{
    char buf[FIELD_MAX]; uint32_t n = 0;
    s = gfx_str(s);
    for (; s[n] && n + 1u < sizeof buf; n++) buf[n] = s[n];
    buf[n] = 0;
    while (n && gfx_text_width(buf) > max_w) buf[--n] = 0;               /* cut to fit; a proportional font, so by measuring */
    uint32_t h = 2166136261u;                                           /* FNV-1a: two texts that differ in one character never have the same hash */
    for (uint32_t i = 0; buf[i]; i++) h = (h ^ (uint8_t)buf[i]) * 16777619u;
    h = !buf[0] ? 0u : h ? h : 1u;
    if (h == cache[slot]) return;                                       /* unchanged */
    cache[slot] = h;
    const uint32_t w = gfx_text_width(buf), rx = mode == 1 ? x - max_w : mode == 2 ? x - max_w / 2u : x;
    gfx_rect(rx, y, max_w, GFX_CELL_H, bg);
    gfx_text(mode == 1 ? x - w : mode == 2 ? x - w / 2u : x, y, buf, fg, bg);
}
static void put_scroll(uint32_t slot, uint32_t x, uint32_t y, const char *s, uint16_t fg, uint32_t max_w, uint16_t bg)
{
    s = gfx_str(s);
    if (gfx_text_width(s) <= max_w) { mq_reset(&mq[slot]); put(slot, x, y, s, fg, max_w, 0, bg); return; }
    const uint32_t sig = mq_sig(s), ms = (uint32_t)(cycles() / (CLK_HZ / 1000u));
    uint32_t k = mq[slot].sig == sig ? mq[slot].k : 0u;
    const char *p = s; for (uint32_t i = 0; i < k && *p; i++) p++;
    k = mq_update(&mq[slot], sig, ms, gfx_text_width(p) <= max_w);
    p = s; for (uint32_t i = 0; i < k && *p; i++) p++;
    put(slot, x, y, p, fg, max_w, 0, bg);
}
static uint32_t pill(uint32_t x, const char *s)             /* a rounded-ish tag: surface background, accent text; returns its width */
{
    const uint32_t w = gfx_text_width(s) + 16u;
    gfx_rect(x, NP_PILL_Y, w, NP_PILL_H, PAN);
    gfx_text(x + 8u, NP_PILL_Y + 1u, s, ACC, PAN);
    return w;
}
/* a 32-bit hash of the cover file now on screen, 0 when the box shows the placeholder or is not known: a next track with the same file keeps it (a hash, not the path: 4
 * bytes of heap instead of 120) */
static uint32_t cov_key;
static uint32_t cov_hash(const char *s) { uint32_t h = 2166136261u; for (; *s; s++) h = (h ^ (uint8_t)*s) * 16777619u; return h | 1u; }
/* a theme may recolour covers: the small copy belongs to both */
static uint32_t tiny_id(uint32_t key) { return (key ^ ((uint32_t)th_theme << 16 | (uint32_t)th_pol << 8 | th_pal) * 0x9E3779B1u) | 1u; }
static int cover_load(const char *path, uint32_t key)       /* blocks for about 150 ms: only with the governor NORMAL */
{
    ar_t shades;
    mp3play_io_quiesce();
    art_tint(theme_art_ramp(&shades) ? &shades : 0);
    if (art_load(path) != TIMG_OK) return 0;
    art_key_set(tiny_id(key));
    return 1;
}
/* the library's small cover: 1 = art_tiny_draw shows the playing track's. Loads it when another cover is held, once per cover; *loaded = a load was tried (the caller redraws) */
int nowplaying_cover_small(int *loaded)
{
    static uint32_t tried;
    const np_info_t *p = mp3play_np();
    *loaded = 0;
    if (!p->valid || !p->cover[0] || !np_art_on) return 0;
    const uint32_t key = cov_hash(p->cover), id = tiny_id(key);
    if (art_key == id) return 1;
    if (tried == id || p->gov >= 1u) return 0;
    tried = id; *loaded = 1;
    return cover_load(p->cover, key);
}
static void cover_placeholder(void)                          /* no cover, or no track: the surface square with the note icon */
{
    cov_key = 0;
    gfx_rect(NP_COV_X, NP_COV_Y, NP_COV_S, NP_COV_S, TRK);
    icon_draw(ICON_NOTE, NP_COV_X + (NP_COV_S - icon_width(ICON_NOTE)) / 2u, NP_COV_Y + (NP_COV_S - ICON_H) / 2u, DIM, TRK);
    art_round(NP_COV_X, NP_COV_Y, NP_COV_S, BG);
}
/* A new cover is staged off screen (rounded) and faded in over the old one, five steps 20 ms apart like the Settings pages; only the cover box is touched, so the meter below keeps running. */
#define CF_N 5u
#define CF_STEP (CLK_HZ / 50u)
static uint8_t cf_step; static uint32_t cf_t;
static void cf_finish(void) { if (cf_step) { art_fade_step(NP_COV_X, NP_COV_Y, 256u); cf_step = 0; } }
static void cf_tick(void)
{
    if (!cf_step) return;
    const uint32_t now = cycles();
    if (cf_step > 1u && (uint32_t)(now - cf_t) < CF_STEP) return;
    cf_t = now;
    const uint32_t s = cf_step - 1u, a = (s + 1u >= CF_N) ? 256u : 256u / (CF_N - s);       /* 51, 64, 85, 128, then the copy */
    art_fade_step(NP_COV_X, NP_COV_Y, a);
    cf_step = (s + 1u >= CF_N) ? 0u : (uint8_t)(cf_step + 1u);
}
static void state_glyph(uint32_t playing)                     /* the 14 px play / pause icon before the elapsed time */
{
    gfx_rect(NP_PB_X, NP_TIME_Y + 1u, NP_ICON_S, NP_ICON_S, BG);
    const uint32_t id = playing ? ICON_PLAY_S : ICON_PAUSE_S;
    icon_draw(id, NP_PB_X + (NP_ICON_S - icon_width(id)) / 2u, NP_TIME_Y + 1u, ACC, BG);
}
static void bottom_bar_static(void)                          /* the icons are 28 px tall, the height of the bar */
{
    gfx_rect(0, NP_BAR_Y0, GFX_W, NP_BAR_H, BAR);
    uint32_t x = NP_BAR_EDGE;
    icon_draw(ICON_SELECT, x, NP_BAR_Y0, BFG, BAR); x += icon_width(ICON_SELECT) + 4u;
    gfx_text(x, NP_BAR_Y0 + NP_BAR_TEXT_DY, "PLAYLIST", BFG, BAR); x += gfx_text_width("PLAYLIST") + 14u;
    icon_draw(ICON_START, x, NP_BAR_Y0, BFG, BAR); x += icon_width(ICON_START) + 4u;
    gfx_text(x, NP_BAR_Y0 + NP_BAR_TEXT_DY, "MENU", BFG, BAR);
}

/* When there is no usable library the player shows a fallback screen instead of an empty one (help_core.h: no library file, unreadable, empty, files not found). Decided on entry and re-checked every pass. */
static void num(char *o, uint32_t *n, uint32_t v);
static uint32_t fb_shown = UI_NONE8;
static uint32_t fb_cur(void)
{
    const np_info_t *p = mp3play_np();
    uint32_t err, n, st = mp3play_library(&err, &n);
    return fb_kind(st, err, n, (lp.open_err && !p->valid) ? 1u : 0u);
}
uint32_t nowplaying_fallback(void) { return fb_cur(); }
static void fb_meta(uint32_t y, const char *s, uint16_t fg)      /* a line beside the cover, cut to the 240 px the widest font allows */
{
    char b[48]; uint32_t n = 0;
    s = gfx_str(s);                                   /* before the copy: only built-in addresses are translated */
    for (; s[n] && n + 1u < sizeof b; n++) b[n] = s[n];
    b[n] = 0;
    while (n && gfx_text_width(b) > NP_META_W) b[--n] = 0;
    gfx_text(NP_META_X, y, b, fg, BG);
}
static void fb_static(uint32_t kind)
{
    const fb_text_t *t = &fb_texts[kind];
    cover_placeholder();
    char pill_txt[48]; uint32_t n = 0;
    for (const char *s = gfx_str(t->pill); *s && n < 36u; s++) pill_txt[n++] = *s;
    if (kind == FB_UNREADABLE) { uint32_t e, c; mp3play_library(&e, &c); pill_txt[n++] = ' '; num(pill_txt, &n, e); }
    pill_txt[n] = 0;
    { const uint32_t w = gfx_text_width(pill_txt) + 16u;
      gfx_rect(NP_META_X, NP_PILL_Y, w, NP_PILL_H, PAN); gfx_text(NP_META_X + 8u, NP_PILL_Y + 1u, pill_txt, t->red ? UI_RED : ACC, PAN); }
    fb_meta(NP_TITLE_Y, t->title, FG); fb_meta(NP_ARTIST_Y, t->l1, ACC); fb_meta(NP_ALBUM_Y, t->l2, DIM);
    gfx_rect(NP_METER_X, NP_METER_Y0, NP_METER_W, NP_METER_Y1 - NP_METER_Y0, PAN);
    for (uint32_t i = 0; i < 3u; i++) if (t->step[i][0]) gfx_text(NP_FB_TEXT_X, NP_METER_Y0 + 14u + i * 24u, t->step[i], FG, PAN);
    for (uint32_t i = 0; i < 2u; i++) if (t->small[i][0]) gfx_text(NP_FB_TEXT_X, NP_METER_Y0 + 92u + i * 16u - (t->small[1][0] ? 0u : 8u), t->small[i], DIM, PAN);
    gfx_rect(NP_METER_X, NP_FB_URL_Y, NP_METER_W, NP_FB_URL_H, PAN);                                     /* the Tau Omega address: on every fallback screen */
    gfx_text(NP_CENTRE_X - gfx_text_width(HP_URL_OMEGA) / 2u, NP_FB_URL_TY, HP_URL_OMEGA, ACC, PAN);
    gfx_rect(0, NP_BAR_Y0, GFX_W, NP_BAR_H, BAR);
    icon_draw(ICON_START, NP_BAR_EDGE, NP_BAR_Y0, BFG, BAR);
    gfx_text(NP_BAR_EDGE + icon_width(ICON_START) + 4u, NP_BAR_Y0 + NP_BAR_TEXT_DY, "MENU", BFG, BAR);
    gfx_text(GFX_W - NP_BAR_EDGE - gfx_text_width("A  HELP"), NP_BAR_Y0 + NP_BAR_TEXT_DY, "A  HELP", BFG, BAR);
}

void nowplaying_enter(void)
{
    fb_shown = fb_cur(); layout_pick(fb_shown);
    gfx_rect(0, 0, GFX_W, GFX_H, BG); cf_step = 0; cov_key = 0;
    for (uint32_t i = 0; i < 12u; i++) cache[i] = 0;
    bar_px = UI_NONE32; last_gen = UI_NONE32; art_gen = UI_NONE32; art_state = UI_NONE8; pill_sig = UI_NONE32; bar_sig = UI_NONE32; st_sig = UI_NONE32; bar_scrub = UI_NONE32; bar_sx = UI_NONE32;
    if (fb_shown) { fb_static(fb_shown); return; }
    meters_enter(NP_METER_X, NP_METER_Y0, NP_METER_W, NP_METER_Y1 - NP_METER_Y0);
    bottom_bar_static();
}

static void num(char *o, uint32_t *n, uint32_t v)
{
    char t[10]; uint32_t k = 0; do { t[k++] = (char)('0' + v % 10u); v /= 10u; } while (v && k < 9u);
    while (k && *n < 30u) o[(*n)++] = t[--k]; o[*n] = 0;
}

void nowplaying_draw_head(void)
{
    if (fb_shown) return;
    cf_tick();
    const np_info_t *p = mp3play_np();
    const uint32_t fmt = p->valid ? (p->quality[0] == 'F' ? 2u : 1u) : 0u;
    const uint32_t hal = (halcyon_present && halcyon_sel != 0u) ? 1u + halcyon_sel + 256u * halcyon_cmp : 0u;
    const uint32_t fav = p->valid ? (uint32_t)ustate_fav(p->id) : 0u;
    /* the tags: the Halcyon preset while an EQ is on (its name: SMOOTH is one of the presets), then the format of the track */
    if (fmt + (hal << 2) + (fav << 20) != pill_sig) {
        pill_sig = fmt + (hal << 2) + (fav << 20);
        gfx_rect(NP_META_X, NP_PILL_Y, NP_META_W, NP_PILL_H, BG);
        uint32_t x = NP_META_X;
        if (hal) { const char *nm = halcyon_name(); x += pill(x, x + gfx_text_width(nm) + 16u + 4u + 48u <= NP_META_X + NP_META_W ? nm : "EQ") + 4u; }      /* the name, or EQ when it would crowd the format tag out */
        if (fmt) x += pill(x, fmt == 2u ? "FLAC" : "MP3") + 4u;
        if (fav) pill(x, "\x80");   /* the star: a favorite (Select+A) */
    }
    if (!p->valid) {
        if (art_state != 1u) { art_state = 1u; art_gen = UI_NONE32; cover_placeholder(); for (uint32_t i = 1; i < 4u; i++) cache[i] = 0; }
        put(1, NP_META_X, NP_TITLE_Y, "SELECT A TRACK", FG, NP_META_W, 0, BG);
        put(2, NP_META_X, NP_ARTIST_Y, "PRESS SELECT", ACC, NP_META_W, 0, BG);
        put(3, NP_META_X, NP_ALBUM_Y, "", DIM, NP_META_W, 0, BG);
        return;
    }
    if (p->gen != art_gen && p->gov < 1u) {                        /* a new track: its cover (the governor must be NORMAL: the load blocks for about 150 ms) */
        art_gen = p->gen; art_state = 2u; cf_finish();
        const uint32_t key = p->cover[0] ? cov_hash(p->cover) : 0u;
        if (key && np_art_on && key == cov_key) { /* the next track of the same album: the cover on screen is already this file, so no load and no fade */ }
        else if (p->cover[0] && np_art_on) {
            if (!cover_load(p->cover, key)) cover_placeholder();
            else if (art_stage(NP_COV_S, TRK, BG)) { cf_step = 1u; cf_t = cycles(); cov_key = key; }                 /* the old cover stays until the first step blends the new one over it */
            else {
                gfx_rect(NP_COV_X, NP_COV_Y, NP_COV_S, NP_COV_S, TRK);
                art_draw(NP_COV_X + (NP_COV_S - 128u) / 2u, NP_COV_Y + (NP_COV_S - 128u) / 2u); 
                art_round(NP_COV_X, NP_COV_Y, NP_COV_S, BG); cov_key = key;
            }
        } else cover_placeholder();
    }
    put_scroll(1, NP_META_X, NP_TITLE_Y, p->title, FG, NP_META_W, BG);
    put_scroll(2, NP_META_X, NP_ARTIST_Y, p->artist, ACC, NP_META_W, BG);
    put_scroll(3, NP_META_X, NP_ALBUM_Y, p->album, DIM, NP_META_W, BG);
    if (p->fault) put(9, NP_META_X, NP_FAULT_Y, "MP3 UNIT FAILED", ACC, NP_META_W, 0, BG); else put(9, NP_META_X, NP_FAULT_Y, chapters_now(), ACC, NP_META_W, 0, BG);    /* a book: the chapter heard */
}

void nowplaying_draw_foot(void)
{
    if (fb_shown) return;
    const np_info_t *p = mp3play_np();
    if (st_sig != (p->playing && !p->held ? 1u : 0u)) { st_sig = p->playing && !p->held ? 1u : 0u; state_glyph(st_sig); }
    char t[16]; uint32_t n;
    np_time(t, p->valid ? p->pos_shown : 0u, p->rate ? p->rate : 44100u);                  /* while scrubbing the clock and the bar show the scrub position, the clock in the text colour */
    put(5, NP_PB_X + 18u, NP_TIME_Y, t, p->scrub ? FG : ACC, NP_TIME_W, 0, BG);
    if (p->valid && p->total) np_time(t, p->total, p->rate); else { t[0] = '-'; t[1] = '-'; t[2] = 0; }
    put(6, NP_PB_X + NP_PB_W, NP_TIME_Y, t, FG, NP_TIME_W, 1, BG);
    n = 0; t[0] = 0; if (p->valid && lp.qn) { num(t, &n, lp.cur_pos + 1u); t[n++] = '/'; t[n] = 0; num(t, &n, lp.qn); }
    put(10, NP_CENTRE_X, NP_TIME_Y, t, FG, NP_TIME_W, 2, BG);
    /* While a seek is pending the bar keeps its full height: the playing position in the accent, and the seek target continues it in the subdued
     * tone (the accent mixed into the panel), from the playing position to the target; a target behind the playing position turns the stretch
     * between the target and the playing position subdued. */
    const uint32_t px = p->valid ? np_bar(p->pos, p->total, NP_PB_W) : 0u;
    const uint32_t sx = p->valid && p->scrub ? np_bar(p->pos_shown, p->total, NP_PB_W) : 0u;
    if (px != bar_px || sx != bar_sx || p->gen != last_gen || p->scrub != bar_scrub) {
        if (p->gen != last_gen || px < bar_px || sx < bar_sx || p->scrub != bar_scrub) gfx_rect(NP_PB_X, NP_PB_Y, NP_PB_W, NP_PB_H, PAN);
        if (p->scrub) {
            const uint32_t lo = sx < px ? sx : px, hi = sx < px ? px : sx;
            gfx_rect(NP_PB_X, NP_PB_Y, lo, NP_PB_H, ACC);
            gfx_rect(NP_PB_X + lo, NP_PB_Y, hi - lo, NP_PB_H, np_blend565(ACC, PAN));
        } else gfx_rect(NP_PB_X, NP_PB_Y, px, NP_PB_H, ACC);
        bar_px = px; bar_sx = sx; last_gen = p->gen; bar_scrub = p->scrub;
    }
    const uint32_t sig = p->repeat * 4u + (p->shuffle ? 1u : 0u) + p->volume * 16u;      /* the bottom bar's right side: repeat, shuffle, volume */
    if (sig != bar_sig) {
        bar_sig = sig;
        const uint32_t ri = p->repeat == 0 ? ICON_PLAY_BOX_S : p->repeat == 1 ? ICON_REPEAT_S : ICON_REPEAT_ONE_S, si = p->shuffle ? ICON_SHUFFLE_S : ICON_SHUFFLE_OFF_S, vi = ctl_vol_icon(p->volume) + 16u;
        gfx_rect(NP_BAR_R_X, NP_BAR_Y0, NP_BAR_R_W, NP_BAR_H, BAR);
        const uint32_t iy = NP_BAR_Y0 + NP_BAR_ICON_DY;                       /* the 14 px icons centred in the bar */
        uint32_t x = NP_BAR_R_X0;
        icon_draw(ri, x, iy, p->repeat ? BON : BOFF, BAR); x += icon_width(ri) + 12u;
        icon_draw(si, x, iy, p->shuffle ? BON : BOFF, BAR); x += icon_width(si) + 12u;
        icon_draw(vi, x, iy, BFG, BAR); x += icon_width(vi) + 8u;
        gfx_rect(x, NP_BAR_Y0 + 13u, 50, 2, BOFF);
        gfx_rect(x, NP_BAR_Y0 + 13u, (p->volume > 100u ? 100u : p->volume) / 2u, 2, BON);
    }
}

void nowplaying_draw_meter(void)
{
    if (fb_shown) return;
    const np_info_t *p = mp3play_np();
    meters_tick(p->gov < 1u);                                   /* the governor sheds the UI first: no bars while the ring is below half */
}

/* The keys of Now Playing that are plain edges (the timed ones -- Left/Right tap and hold, the Select combinations -- are in main_player.c and nowplaying_lr). */
int nowplaying_input(uint32_t edge)
{
    if ((edge & KEY_A) && fb_shown) return V_HELP;                 /* no usable library: A opens Help */
    if (edge & KEY_A) mp3play_act(MPA_PLAYPAUSE, 0);
    if (edge & KEY_B) mp3play_act(MPA_RESTART, 0);
    if (edge & KEY_UP) mp3play_act(MPA_VOL, 3);
    if (edge & KEY_DOWN) mp3play_act(MPA_VOL, -3);
    if (edge & KEY_X) meters_next(1);                           /* the next meter (shuffle is in Settings > Playback) */
    if (edge & KEY_Y) halcyon_cycle();                          /* the Halcyon EQ preset, as before */
    if (edge & KEY_L1) theme_pick_step(-1);                     /* the accent colour, as before (the tempo is in Settings > Playback) */
    if (edge & KEY_R1) theme_pick_step(1);
    return -1;                                                   /* VW_STAY */
}
/* Left/Right on Now Playing (spec docs/specs/features/playback/SCRUB_SEEK_SPEC.md). A tap changes track. A hold of SCRUB_HOLD_MS begins a scrub: the position steps by SEEK STEP at once and, after
 * SCRUB_DELAY_MS, moves faster the longer the key is held; the clock and the bar show it (mp3play_scrub_set) and nothing is sought until the release, when ONE absolute seek goes out. A scrub is
 * cancelled, with no seek and no track change, by another key, another view, the screen waking or a track change under it. */
uint32_t nowplaying_lr(uint32_t keys, uint32_t edge, uint32_t rel, uint32_t now, uint32_t active)
{
    static scrub_keys_t g;
    const np_info_t *p = mp3play_np();
    const scrub_np_t n = { p->valid, p->pos, p->total, p->rate, p->gen };
    const scrub_out_t o = scrub_keys(&g, keys, edge, rel, now, CLK_HZ / 1000u, active && !(keys & (KEY_SELECT | KEY_START)), KEY_LEFT | KEY_RIGHT, KEY_RIGHT, &n,
                                        scrub_step_s[mp3play_pref_get(PREF_SEEKSTEP) & 3u] * 1000u);
    mp3play_scrub_set(o.show, o.show ? o.pairs : 0u);
    if (o.commit) mp3play_act(MPA_SEEK_ABS, (int32_t)o.pairs);                                 /* the one seek */
    return o.tap;
}
/* Marks the three regions for this pass: each redraw is a cheap compare against what the screen holds, and the flush waits for the beam to leave the rows. */
void nowplaying_mark(void) { if (fb_cur() != fb_shown) nowplaying_enter(); helios_dirty_mask(NP_REGIONS); }
