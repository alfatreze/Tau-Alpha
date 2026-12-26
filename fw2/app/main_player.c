// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#pragma GCC optimize ("Os")   /* the loop body is light; smaller code is what the 192 KB link needs */
/* Player 2 (the MP3 + FLAC player build): boots, then runs the one loop of spec section 9: input, transport (decode into the ring), settings, and the view on screen. */
#include "../platform/platform.h"
#include "../stream/cold.h"
#include "../diagnostics/info_counters.h"
#include "../gfx/gfx.h"
#include "../diagnostics/about_page.h"
#if P2_DIAG                                                         /* the Diagnostic Build's pages and probes (not linked in the normal build) */
#include "../diagnostics/info_page.h"
#include "../diagnostics/preset_probe.h"
#include "../diagnostics/name_matrix.h"
#include "../diagnostics/check_page.h"
#include "../diagnostics/sdram_soak.h"
#endif
#include "../diagnostics/report_page.h"
#include "../aout/aout.h"
#include "../settings/settings.h"
#include "../transport/mp3play.h"
#include "../transport/sleep_resume.h"
#include "../transport/browser.h"
#include "../cores/lyrics_row.h"
#include "../ui/lang.h"
#include "../ui/views.h"
#include "../ui/chapters_view.h"
#include "../transport/ustate.h"
#include "../stream/library.h"
#include "../ui/nowplaying.h"
#include "../ui/theme.h"
#include "../ui/meter.h"
#include "../ui/meters_toc.h"
#include "../cores/blank_core.h"
#include "../ui/appearance.h"
#include "../ui/settings_view.h"
#include "../aout/halcyon.h"
#include "../stream/assets.h"
#include "../stream/packfile.h"
#include "../gfx/font.h"
#include "../cores/view_core.h"
#include "../cores/key_repeat.h"

/* Layers that must not include each other meet here (tools/check_deps.py): the app hands each section of tau-assets.bin to its owner, and the diagnostics pages to the views. */
static void hand_out_assets(void)
{
    uint32_t total; const uint8_t *base = assets_file(&total); const uint8_t *p; uint32_t n;
    uint32_t t0 = cycles();
#if P2_PACKS
    /* The meter bin (a v2 TOC) first: the TOC, the previews and nothing else are read here, a pack only when its meter is selected. The user's tau-meters.bin (data slot 10, not
     * core-specific) wins when it is sound, else the core's own tau-packs.bin (data slot 9, shipped with the release); neither = Winamp Bars alone. The TOC copy lives in the PSRAM window: proven first. */
    /* The second result is deliberately not used: 0 means no sound core bin either, and the loader has already recorded why (Info MTOC STATE / MTOC ERR); the player then runs
     * with the built-in Winamp Bars alone, which is the defined fallback, not an error to act on here. */
    if (assets_psram_ok() && !meters_packs_load_file(packfile_rd, (void *)1)) (void)meters_packs_load_file(packfile_rd, (void *)2);
    assets_boot_note(ASSETS_BOOT_PACKS, cycles() - t0); t0 = cycles();
    if (!base) return;
#else
    if (!base) return;
#endif
    theme_file_load(base, total);                       /* THEM: extra themes (a bad section leaves the built-ins and a code for Info) */
    assets_boot_note(ASSETS_BOOT_THEMES, cycles() - t0); t0 = cycles();
    if (assets_section("PRST", &p, &n)) halcyon_prst_load(p, n, assets_in_psram(), assets_psram_ok);
    assets_boot_note(ASSETS_BOOT_PRST, cycles() - t0); t0 = cycles();
    /* user presets replace the built-in ones of the meters the file carries. The count of meters whose presets it replaced is informational (a refused or empty
     * section leaves the built-in presets); a file over 4 KiB sits in the PSRAM staging area: proven first, as for PRST */
    if (assets_section("METR", &p, &n) && (!assets_in_psram() || assets_psram_ok())) (void)meters_metr_load(p, n);
    assets_boot_note(ASSETS_BOOT_PRESETS, cycles() - t0);
}
#if P2_DIAG
static void info_draw_all(void) { counters_refresh(); info_page_draw(); }
static const views_diag_t diag_pages = { info_page_init, info_page_key, info_draw_all, report_page_draw, check_page_enter, check_page_key, check_page_tick, check_page_draw,
                                         check_page_dirty, check_page_exit, check_page_repaint, report_page_set_payload, about_page_init, about_page_key, about_page_draw };
#else
/* The normal build: no Check and no raw Info page (they are not linked); the Report is the support Report (the support set of counters), About is the page for people. */
static void nodiag_void(void) { }
static int  nodiag_key(uint32_t e) { (void)e; return 1; }
static uint32_t nodiag_dirty(void) { return 0; }
static void nodiag_keys(uint32_t k) { (void)k; }
static const views_diag_t diag_pages = { about_page_init, nodiag_keys, about_page_draw, report_page_draw, nodiag_void, nodiag_key, nodiag_void, nodiag_void, nodiag_dirty,
                                         nodiag_void, nodiag_void, report_page_set_payload, about_page_init, about_page_key, about_page_draw };
#endif

P2_COLD_TEXT static const struct ul_s *ulists_ro(void) { return ustate_lists(); }
int main(void)
{
    if (!platform_version_ok()) platform_halt_pattern();
    gfx_rect(0, 0, GFX_W, GFX_H, 0);
    platform_probe();
    { int ce = cold_boot();                                    /* the UI, library and settings run from the cold image: without it nothing can be shown, so say why and stop */
      if (ce) {
          char m[24] = "COLD IMAGE FAILED E00"; m[19] = (char)('0' + (ce / 10) % 10); m[20] = (char)('0' + ce % 10);
          gfx_text(10, 10, m, RGB565(255, 160, 40), 0); gfx_text(10, 40, "TAU-COLD.BIN MISSING OR WRONG BUILD", RGB565(160, 160, 160), 0);
          for (;;) { }
      } }
    counters_init();
    counters_publish_aout_init((uint32_t)aout_init());
    halcyon_init();
    halcyon_set_dip(mp3play_dip_begin, mp3play_dip_end);
    meters_init();                                                                          /* before the assets and the saved settings: both set meter presets */
    /* BEFORE the saved settings are applied: it resets theme, mode and colour to the defaults, so after them it threw the restored colour away and the next settings
     * service published the default over the saved one */
    theme_init();
    ustate_boot();                                                   /* before the last-played track is restored: it may come from the favorites list */
    theme_user_load();                                               /* before the saved theme is applied: it may be one of the user's */
    if (ustate_present()) { library_set_favs(ustate_fav_word); library_set_stats(ustate_top); library_set_ulists(ulists_ro); }
    if (!counters_aout_init) {                                       /* the assets (user Halcyon presets) are read before the saved preset is applied */
        mp3play_init(caps.cymo); assets_load(); hand_out_assets();
        uint32_t sv[SF_COUNT]; settings_init_t(sv, meters_shipped_max_of); mp3play_settings_set(sv); appearance_set(sv); mp3play_last_restore(&sv[SF_LAST0]); settings_view_init_choices();
    }
    views_set_diag(&diag_pages);
    views_init();
    kr_t kr_pad = { 0 }, kr_vol = { 0 };
    uint32_t sel_used = 0, st_used = 0;
    bl_t blank = { 0 };
    uint32_t prev = 0, t_prev = cycles(), loops = 0, loop_max = 0;
    for (;;) {
        uint32_t t0 = cycles();
        const uint32_t inp = REG(R_INPUT);
        uint32_t keys = inp & 0xFFFFu, edge = keys & ~prev, rel = prev & ~keys; prev = keys;
        uint32_t now = cycles();
        blank.sel = blank_sel;
        { const int bs = bl_step(&blank, now, CLK_HZ, edge | rel);
          if (bs == BL_SLEEP) gfx_rect(0, 0, GFX_W, GFX_H, 0);                              /* black: playback goes on, nothing is drawn */
          if (bs == BL_WAKE) views_refresh();                                               /* the first press wakes the screen and is swallowed */
          if (bs == BL_WAKE || blank.blanked) { edge = 0; rel = 0; keys = 0; } }
#if P2_WIDE
        views_dock((inp >> 17) & 1u, !blank.blanked);
#endif
        const uint32_t cur = views_cur(), np_like = (cur == V_NOWPLAYING || cur == V_FULLSCREEN);
        { uint32_t rep = 0;
          if (cur == V_LIBRARY || cur == V_CHAPTERS || cur == V_SETTINGS || cur == V_INFO ||
                  cur == V_CONFIGURE || cur == V_CONTROLS || cur == V_HELP || cur == V_ABOUT)      /* hold a direction to repeat */
              edge = kr_step(&kr_pad, edge, keys, KEY_UP | KEY_DOWN | KEY_LEFT | KEY_RIGHT, now, CLK_HZ * 2u / 5u, CLK_HZ / 14u, &rep);
          else if (np_like && !(keys & KEY_SELECT)) edge = kr_step(&kr_vol, edge, keys, KEY_UP | KEY_DOWN, now, CLK_HZ * 2u / 5u, CLK_HZ / 14u, &rep);                                  /* hold Up/Down for volume */
        }
        /* Select and Start are taps (acted on at release, and not at all if another key was pressed while they were down) or modifiers. */
        if (edge & KEY_SELECT) sel_used = 0;
        if (edge & KEY_START) st_used = 0;
        if ((keys & KEY_SELECT) && (edge & ~KEY_SELECT)) sel_used = 1;
        if ((keys & KEY_START) && (edge & ~KEY_START)) st_used = 1;
        const uint32_t lr_dir = nowplaying_lr(keys, edge, rel, now, np_like);      /* a tap changes track; a hold steps or scrubs (ui/nowplaying.c) */
        if (((edge & KEY_START) && (keys & KEY_SELECT)) || ((edge & KEY_SELECT) && (keys & KEY_START))) {
#if P2_DIAG
            name_matrix_auto(); if (!pp_runs) preset_probe_run();                      /* the name matrix and the preset probe run once per boot, here, so the Report below carries their results (no Check run needed; not at
                                                                                        * every track start, where the probe would cost a failed card open at each track change) */
#endif
            if (cur == V_REPORT) views_report_refresh(); else views_switch(V_REPORT); }      /* Select+Start: one screenshot decodes every counter; again refreshes */
        else if (cur == V_REPORT) { if (edge) views_input(edge); }
        else if ((rel & KEY_START) && !st_used)                                               /* Start: Settings (closes Settings or the library) */
            views_switch(cur == V_SETTINGS || cur == V_LIBRARY || cur == V_CHAPTERS || cur == V_HALCYON ||
                           cur == V_CONFIGURE || cur == V_CONTROLS || cur == V_HELP || cur == V_ABOUT || cur == V_THEMEEDIT ? V_NOWPLAYING : V_SETTINGS);
        else if ((rel & KEY_SELECT) && !sel_used) {                                           /* Select: the library (back a level inside it) */
            if (cur == V_LIBRARY) { if (!browser_typing()) views_input(KEY_B); }
            else if (cur != V_THEMEEDIT) views_switch(np_like ? (nowplaying_fallback() ? V_HELP : V_LIBRARY) : V_NOWPLAYING);
        }
        else if ((keys & KEY_SELECT) && (edge & KEY_B)) views_switch(np_like ? (P2_DIAG ? V_INFO : V_ABOUT) : V_NOWPLAYING);
        else if (np_like) {
            if ((keys & KEY_START) && (edge & KEY_X)) views_switch(V_CONFIGURE);                  /* Start+X: the Configure page of the current meter */
            else if ((keys & KEY_START) && (edge & KEY_Y)) (void)chapters_view_open_playing();            /* Start+Y: the chapters of the playing track (nothing when it has none) */
            else if (keys & KEY_SELECT) {                                                     /* Select + ... */
                if (edge & KEY_UP) mp3play_act(MPA_ALBUM, -1);
                if (edge & KEY_DOWN) mp3play_act(MPA_ALBUM, 1);
                if (edge & KEY_LEFT) mp3play_act(MPA_SEEK, -1);
                if (edge & KEY_RIGHT) mp3play_act(MPA_SEEK, 1);
                if (edge & KEY_L1) mp3play_act(MPA_REPEAT, 0);
                if (edge & KEY_Y) views_switch(cur == V_FULLSCREEN ? V_NOWPLAYING : V_FULLSCREEN);       /* Select+Y: the fullscreen meter */
                if (edge & KEY_X) meters_preset_next();                                                    /* Select+X: the next preset of this meter */
                if ((edge & KEY_A) && mp3play_np()->valid) (void)ustate_fav_toggle(mp3play_np()->id);      /* Select+A: favorite, shown by the FAV tag */
            } else {
                if (lr_dir) mp3play_act(lr_dir & KEY_RIGHT ? MPA_NEXT : MPA_PREV, 0);
                if (edge) views_input(edge);
            }
        }
        else if (edge) views_input(edge);
        if (!counters_aout_init) {
            mp3play_pump(); mp3play_heard();
            uint32_t sv[SF_COUNT]; settings_seed(sv); mp3play_settings_get(sv); appearance_get(sv); mp3play_last_get(&sv[SF_LAST0]); if (settings_service(sv, mp.playing && !mp.held)) { mp3play_settings_set(sv); appearance_set(sv); }
            aout_poll((int)mp.playing);
            sleep_service(now);                                                            /* Pocket sleep (transport/sleep_resume.c; returns at once when not due) */
        }
#if P2_DIAG
        if (soak_run) soak_step();                                                         /* the SDRAM soak (Check page, X): a slice of pattern write / verify beside playback */
#endif
        loops++; counters_publish_pass(loops, keys);
        (void)counters_uptime_tick(now, CLK_HZ);                                             /* every pass: mc_update needs a call at least every 64 s, which the Info and Report pages alone do not give */
        ui_lang_ensure();
        if (theme_take_changed() | font_take_changed()) views_refresh();                                                 /* a colour, theme or mode change repaints the view in place */
        ustate_tick();                                                                      /* play statistics, screen on or off */
        lyrics_service();                                                                   /* the lyrics meter's words, when it asked */
        if (!blank.blanked) { views_mark(); views_flush(); }                                                       /* the view marks what changed; the dirty regions the beam is not in are drawn */
        uint32_t d = cycles() - t_prev; t_prev = cycles();
        if (d > loop_max) { loop_max = d; counters_publish_loop_max(d); }
    }
}
