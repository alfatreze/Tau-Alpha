// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "meters_internal.h"
#include "../cores/mpreset_host.h"                                   /* the preset files of the meter on screen */
/* PACKS=1 (meters.c includes this part instead of meters_builtin.c): the meter bin, its TOC and previews, the ONE window a pack runs in, the watchdog strikes, Configure of a row that is not the set meter. */
#include "meter_pack.h"
#include "../cores/meterbin_core.h"
static ps_t win_strike;                                             /* the loaded pack's overruns of its cycle limit (cores/pack_strike_core.h); a swap is a new start */
static uint32_t win_row = 0xFFu;                                    /* the row whose pack is in the window and running (0xFF none) */
static mpk_info_t win_info;                                         /* where it runs: entry, .data, .bss, pstate */
static uint8_t fb_row;                                              /* the built-in fallback row: the TOC row flagged as built-in (row 0 with no bin) */
static int dyn_register(uint32_t m);                                /* the loaded row's Configure descriptors, from the descriptor its pack ends with (below) */
static volatile uint8_t *pack_window_data(void);
#include "../cores/meter_desc_core.h"
/* Diagnostics (Info and Report rows MTOC and MWIN: registered features): all in PSRAM, word accesses, cleared by meters_init (the loader does not zero .psram_state). */
MTR_STATE uint32_t mtoc_state, mtoc_count, mtoc_err, mtoc_bad_row, mtoc_src, mtoc_cyc;
MTR_STATE uint32_t mwin_loads, mwin_last_cyc, mwin_max_cyc, mwin_last_hash, mwin_err, mwin_strikes, mwin_refused;
MTR_STATE uint32_t mwin_readfail, mwin_readfail_cyc, mwin_q_last, mwin_q_max, mwin_last_row;       /* card reads that failed (the load stops at the first), the cycles that failed read cost, the quiesce wait (last, worst), the last row refused */
extern void mp3play_io_quiesce(void);                                       /* fw2/transport/mp3play.c: lets the music stream's read in flight finish; EVERY blocking card read while music plays starts with it (cover, preset files): the slot driver and the 4 KB tag zone are shared */
#if defined(P2_HOST) && !defined(MTR_OWN_QUIESCE)
__attribute__((weak)) void mp3play_io_quiesce(void) { }                    /* a host test with no music stream (the window harness has its own) */
#endif
static void quiesce(void)
{
    const uint32_t t0 = cycles(); mp3play_io_quiesce(); const uint32_t d = cycles() - t0;
    mwin_q_last = d; if (d > mwin_q_max) mwin_q_max = d;
}
MTR_STATE static uint32_t toc_pv_off, toc_packs_off, toc_total, toc_coll[2], toc_sel[2], toc_lst[2], toc_una[2], row_code[MTR_ROWS];     /* the TOC copy's regions; the rows whose tuning key another row shares / that X and the list can pick (toc_sel) / that the list shows: visible, runnable or not (toc_lst) / that this firmware cannot run; the last refusal of each row (0 none) */
static uint32_t pack_act = 0xFFu;                                         /* the row whose .data and .bss are in the scratch */
#define DYN_MAX_P 40u                                          /* parameters a pack meter may have (the numeric part of its Configure descriptors is copied to hot RAM while it is loaded; the label and choice strings are read from the window when a row is drawn: meters_param_label / meters_param_choice) */
static meter_def_t act_def, idle_def;                          /* the loaded row's definition; and what any other row answers (its name and parameter count: the rest is not loaded) */
static char idle_name[MTR_NAME_LEN];
static uint16_t act_mv[DYN_MAX_P];                             /* the loaded meter's live parameters (the pack reads them at every tick) */
static mpd_t dyn_pd[DYN_MAX_P];
static int window_load(uint32_t m);
MTR_STATE static uint32_t cfv_on, cfv_set, cfv_pre, cfv_id, cfv_pend, cfv_pendh, cfv_re;      /* the Configure page of a row that is not the set meter (meters_cfg_begin): the set meter, its preset, and a selection that was waiting for its clean run */
static int row_hash_of(uint32_t m, uint32_t *h);
/* The meter bin and the window (docs/specs/features/meters/EXTERNAL_METERS_SPEC.md sections 2 and 3, plan P2.2 and P2.4). At boot the v2 bin (the user's tau-meters.bin, data slot 10, else the core's tau-packs.bin, slot 9) is read ONCE:
 * the header, the TOC and the previews go to PSRAM (cores/meterbin_core.h checks toc_crc and every row from that copy); no pack is read. A row is read from that copy (256 bytes) whenever its name, flags or limits are needed.
 * A pack is read from the bin only when its meter is selected, into the ONE window (slot 7, 64 KiB incl. pstate: the path P0 proved on a Pocket): header against its TOC row, image through the uncached alias with the CRC
 * summed, fence.i, pstate zeroed, run under the watchdog. A refusal or a strike falls back to the built-in Winamp Bars. */
#ifndef MTR_TAU_MM                                                     /* this firmware as major << 8 | minor, what a row's tau_min is compared with: generated by fw2/build.sh from dist/Cores/alfatreze.TAU/core.json (tools/tau_mm.py), never edited by hand */
#ifdef P2_HOST
#define MTR_TAU_MM 0x0008u
#else
#error "MTR_TAU_MM is passed by fw2/build.sh (tools/tau_mm.py)"
#endif
#endif
#define MTOC_E_NOFALLBACK 20u                                            /* a firmware rule on top of the reader's codes: a sound bin must carry the built-in fallback row */
#ifndef MTR_TOC_BASE
#define MTR_TOC_BASE ((volatile uint32_t *)(uintptr_t)0xA4900000u)        /* the header and the TOC (file offsets 0..pv_off) at 0x24900000 through the data alias ... */
#define MTR_PV_BASE  ((volatile uint32_t *)(uintptr_t)0xA4910000u)        /* ... the previews (pv_off..packs_off) at 0x24910000: up to 16 KiB + 64 KiB before the window at 0x24970000 */
#endif
#ifndef MTR_FLUSH
#define MTR_FLUSH() __asm__ volatile (".word 0x0000100f" ::: "memory")     /* fence.i, as the P0 probe: VexRiscv decodes it as the instruction cache's flush */
#endif
static uint32_t pack_stats[MTR_PACK_STATS];
static mtr_host_api_t pack_api = { MTR_PACK_ABI, gfx_rect, th_role, 0, pack_stats, gfx_text, gfx_rect_stash, gfx_blend_ready, gfx_blend_on, gfx_blend_blit, gfx_blend_off, gfx_mb_write, gfx_mb_read, gfx_fence, gfx_blit, gfx_blit_abs, gfx_sblit, gfx_bar, gfx_scroll_down, gfx_clut_load, gfx_cblit, gfx_scroll_left };
/* The places that touch the Pocket's address space can be replaced by a host test (sim/p2_meter_window_harness.c): the window (written through the data alias, executed at the instruction alias), the scratch and the call. */
#ifndef PACK_WINDOW_DATA
#define PACK_WINDOW_DATA ((volatile uint8_t *)(uintptr_t)(MB_WINDOW | 0x80000000u))
#endif
#ifndef PACK_SCRATCH
#define PACK_SCRATCH ((uint8_t *)(uintptr_t)MTR_PACK_SCRATCH_ORG)
#endif
#ifndef PACK_CALL
#define PACK_CALL(e, in, api) ((mtr_pack_entry_fn)(uintptr_t)(e))(in, api)
#endif
static volatile uint8_t *pack_window_data(void) { return PACK_WINDOW_DATA; }
/* The PSRAM copy of header + TOC + previews as the reader sees it (a file offset below pv_off is in the first region, from there on in the second): word reads only. */
static int toc_rd(void *ctx, uint32_t off, uint8_t *dst, uint32_t n)
{
    (void)ctx;
    if ((uint64_t)off + n > toc_packs_off) return 0;
    for (uint32_t i = 0; i < n; i++) {
        const uint32_t a = off + i, w = a & ~3u;
        const volatile uint32_t *p = a < toc_pv_off ? MTR_TOC_BASE + (w >> 2) : MTR_PV_BASE + ((w - toc_pv_off) >> 2);
        dst[i] = (uint8_t)(*p >> (8u * (a & 3u)));
    }
    return 1;
}
/* A data-slot bin's length: the header names it (`total`); its last byte must exist. 0 when there is no bin or it is cut short. */
static uint32_t bin_len(lib_read_fn rd, void *ctx, uint8_t *win)       /* win already holds the header */
{
    if (bytes_ld32le_v(win) != MB_MAGIC) return 0u;
    const uint32_t total = bytes_ld32le_v(win + 28);
    return total > MB_HDR && total <= MB_MAX_BIN && rd(ctx, total - 1u, win + 64u, 1u) ? total : 0u;
}
static void toc_put(uint32_t off, const uint8_t *src, uint32_t n)        /* n a multiple of 4, off 4-aligned: the bytes become words of the PSRAM copy */
{
    for (uint32_t i = 0; i < n; i += 4u) {
        const uint32_t a = off + i, v = bytes_ld32le_v(src + i);
        if (a < toc_pv_off) MTR_TOC_BASE[a >> 2] = v; else MTR_PV_BASE[(a - toc_pv_off) >> 2] = v;
    }
}
static mb_info_t toc_info;                                                 /* the accepted TOC (hot: 24 bytes) */
static int toc_row(uint32_t m, mb_row_t *r) { return mtoc_state == 1u && mb_row_fast(toc_rd, 0, &toc_info, m, r) == MB_OK; }       /* row m of the accepted TOC (one 256-byte read of the PSRAM copy, no validation: the TOC was checked at boot) */
static int row_hash_of(uint32_t m, uint32_t *h)                            /* the id_hash of row m (four bytes) */
{
    uint8_t b[4];
    if (mtoc_state != 1u || m >= toc_info.count || !toc_rd(0, MB_HDR + MB_TOC * m, b, 4u)) return 0;
    *h = bytes_ld32le(b); return 1;
}
static uint32_t fb_find(const mb_info_t *in)                              /* the row flagged as the built-in fallback, or 0xFF */
{
    mb_row_t r;
    for (uint32_t i = 0; i < in->count; i++) if (mb_row(toc_rd, 0, in, i, &r) == MB_OK && (r.flags & MB_F_FALLBACK)) return i;
    return 0xFFu;
}
/* The boot path for one bin: copy header, TOC and previews into PSRAM, check them there. 0 = accepted and installed as the registry's rows, else the code (reader codes, or MTOC_E_NOFALLBACK). Nothing is installed on a refusal. */
static int toc_open(lib_read_fn rd, void *ctx, mb_info_t *in)          /* < 0: there is no file */
{
    uint8_t *win = (uint8_t *)PACK_SCRATCH;
    if (!rd(ctx, 0u, win, MB_HDR)) return -1;                              /* no file (or under 40 bytes): not an error, MTOC stays "none" */
    const uint32_t len = bin_len(rd, ctx, win);
    if (!len) return bytes_ld32le_v(win) == MB_MAGIC ? MB_E_SIZE : MB_E_MAGIC;
    if (!rd(ctx, 0u, win, MB_HDR)) return MB_E_READ;
    const uint32_t pv_off = bytes_ld32le_v(win + 16), pv_len = bytes_ld32le_v(win + 20), packs_off = bytes_ld32le_v(win + 24);
    if (bytes_ld32le_v(win) != MB_MAGIC) return MB_E_MAGIC;
    if (bytes_ld16le_v(win + 4) != 2u) return MB_E_VERSION;
    if (pv_off < MB_HDR || pv_off > MB_HDR + MB_TOC * MB_MAX_METERS || (pv_off & 3u) || pv_len > MTR_PACK_SLOT_SIZE || (uint64_t)pv_off + pv_len != packs_off || (packs_off & 3u) || packs_off > len) return MB_E_LAYOUT;
    toc_pv_off = pv_off; toc_packs_off = packs_off; toc_total = len;
    for (uint32_t off = 0; off < packs_off; ) {                           /* one pass, 4 KB at a time (the slot driver's landing zone): the pieces never straddle pv_off in a word */
        uint32_t n = packs_off - off; if (n > 4096u) n = 4096u;
        if (off < pv_off && off + n > pv_off) n = pv_off - off;
        if (!rd(ctx, off, win, n)) return MB_E_READ;
        const uint32_t m = (n + 3u) & ~3u; for (uint32_t i = n; i < m; i++) win[i] = 0u;
        toc_put(off, win, m); off += n;
    }
    int e = mb_open_toc(toc_rd, 0, len, in);
    if (e) return e;
    if (fb_find(in) == 0xFFu) { in->bad_row = -1; return MTOC_E_NOFALLBACK; }
    return MB_OK;
}
static lib_read_fn bin_rd; static void *bin_ctx;                           /* the bin the rows came from: a pack is read from it at selection */
/* The registry of the accepted TOC: which rows X and the list can reach (visible and runnable; the fallback row always), which this firmware cannot run (another ABI, a newer TAU: skipped and marked), which share their tuning key with another row. Bits in PSRAM, nothing per row in hot RAM. */
static void toc_index(const mb_info_t *in)
{
    uint32_t h[MTR_ROWS]; uint8_t fl[MTR_ROWS]; mb_row_t r;
    toc_info = *in; mtoc_count = in->count; mtoc_state = 1u; mtoc_err = 0u;
    toc_sel[0] = toc_sel[1] = toc_lst[0] = toc_lst[1] = toc_una[0] = toc_una[1] = 0u; msel_skipped = 0u; fb_row = 0xFFu;
    for (uint32_t i = 0; i < in->count; i++) {
        h[i] = 0u; row_code[i] = 0u;
        if (mb_row_fast(toc_rd, 0, in, i, &r) != MB_OK) continue;
        h[i] = r.id_hash;
        const int av = mb_avail(&r, MTR_PACK_ABI, MTR_TAU_MM) == MB_U_OK, fb = (r.flags & MB_F_FALLBACK) != 0u, vis = (r.flags & MB_F_VISIBLE) != 0u;
        if (fb && fb_row == 0xFFu) fb_row = (uint8_t)i;
        if (fb || (av && vis)) toc_sel[i >> 5] |= 1u << (i & 31u);
        if (fb || vis) toc_lst[i >> 5] |= 1u << (i & 31u);                 /* the list shows every visible row, a row this firmware cannot run greyed; a hidden row is not shown at all */
        if (!av && !fb) { toc_una[i >> 5] |= 1u << (i & 31u); if (vis) msel_skipped++; }
    }
    if (fb_row == 0xFFu) fb_row = 0u;
    mb_tune_collisions(h, in->count, fl);
    toc_coll[0] = toc_coll[1] = 0u; msel_notune = 0u; msel_rows = 0u;
    for (uint32_t i = 0; i < in->count; i++) { if (fl[i]) { toc_coll[i >> 5] |= 1u << (i & 31u); msel_notune++; } if (toc_sel[i >> 5] >> (i & 31u) & 1u) msel_rows++; }
    meter_count = in->count;
}
static void toc_install(const mb_info_t *in, lib_read_fn rd, void *ctx) { bin_rd = rd; bin_ctx = ctx; toc_index(in); }
int meters_packs_load_file(lib_read_fn rd, void *ctx)                   /* a data-slot bin (the caller tries the user's first, ctx 1, then the core's, ctx 2 or 0): 1 when it was sound and is now the registry, 0 when not (the error is in MTOC) */
{
    mb_info_t in; const uint32_t t0 = cycles();
    in.bad_row = -1;
    quiesce();                                                             /* no stream runs at boot, and this is cheap when it is idle; the same rule for every card read */
    const int e = toc_open(rd, ctx, &in);
    if (e < 0) return 0;
    mtoc_cyc = cycles() - t0;
    if (e) { mtoc_err = (uint32_t)e; mtoc_bad_row = (uint32_t)(int32_t)in.bad_row; mtoc_state = 2u; return 0; }
    mtoc_src = ctx ? (uint32_t)(uintptr_t)ctx : 2u;
    toc_install(&in, rd, ctx);
    return 1;
}
uint32_t meters_pack_source(void) { return mtoc_state == 1u ? mtoc_src : 0u; }
uint32_t meters_pack_state(uint32_t m) { return m < meter_count && m != fb_row ? (win_row == m ? 0u : row_code[m] ? row_code[m] : 0xFFu) : 0xFFu; }     /* 0 = meter m is the pack in the window, 0xFF = none (or built-in), else its last refusal code */
void meters_pack_info(uint32_t *running, uint32_t *first_err, uint32_t *file_err, uint32_t *seen)     /* for Info: bit m of `running` = meter m is the pack in the window (rows 0..31); the last load error (0 none); the bin's own result (0xFF: no bin); rows in the TOC */
{
    *running = win_row < 32u ? 1u << win_row : 0u; *first_err = mwin_err; *file_err = mtoc_state == 1u ? 0u : mtoc_state == 2u ? mtoc_err : 0xFFu; *seen = mtoc_count;
}
#define MWIN_E_READ 43u                                                    /* the card read failed (a timeout of the slot driver): the load stopped at the first failed chunk */
static int cnt_rd(void *ctx, uint32_t off, uint8_t *dst, uint32_t n)       /* the bin reader with the failures counted: the first failed read ends the load (mpk_install and mb_check_pack return at once), so timeouts never chain */
{
    (void)ctx; const uint32_t t0 = cycles();
    if (bin_rd(bin_ctx, off, dst, n)) return 1;
    mwin_readfail++; mwin_readfail_cyc = cycles() - t0;
    return 0;
}
/* Loads the pack of row m into the window. 0 = it runs; else the refusal code (and the window holds nothing that may run). The audio stream is untouched; this is called at selection only, never inside a tick. */
#ifndef MTR_TEST_WINDOW_LOAD                                              /* a host test that has no bin of packs provides its own (sim/p2_dyn_register.h) */
static int window_load(uint32_t m)
{
    mb_row_t r; int e = MB_E_COUNT;
    quiesce();                                                             /* BEFORE the first card read: the music stream's command in flight finishes first (the P0 probe did the same; without it a read collides with the stream: corrupt header, dropouts, a freeze) */
    win_row = 0xFFu; pack_act = 0xFFu;
    if (m >= toc_info.count || (e = mb_row_fast(toc_rd, 0, &toc_info, m, &r)) != MB_OK) return e;
    if (mb_avail(&r, MTR_PACK_ABI, MTR_TAU_MM) != MB_U_OK) return MPK_E_ABI;
    const uint32_t t0 = cycles();
    mpkb_rd_t src = { cnt_rd, 0, r.pack_off };
    const uint32_t rf0 = mwin_readfail;
    e = mb_check_pack(cnt_rd, 0, &r);
    if (mwin_readfail != rf0) return MWIN_E_READ;
    if (e) return e;
    e = mpk_install(mpkb_rd, &src, PACK_SCRATCH, pack_window_data(), MB_WINDOW, MTR_PACK_SLOT_SIZE, MTR_PACK_SCRATCH_ORG, MTR_PACK_SCRATCH_SIZE, r.id_hash & 0xFFFFu, &win_info);
    if (mwin_readfail != rf0) return MWIN_E_READ;                          /* a failed card read stopped the install at that chunk: it is a read failure, not a damaged pack */
    if (e) return e;
    MTR_FLUSH();                                                           /* BEFORE anything runs: the instruction cache may hold the previous meter's code at these addresses */
    mpk_activate(&win_info, pack_window_data(), (volatile uint8_t *)PACK_SCRATCH);
    win_row = m; pack_act = m;
    mwin_loads++; mwin_last_hash = r.id_hash; mwin_last_cyc = cycles() - t0; if (mwin_last_cyc > mwin_max_cyc) mwin_max_cyc = mwin_last_cyc;
    return MPK_OK;
}
#endif
void meters_pack_probe_done(void) { pack_act = 0xFFu; force_next = 1; }          /* the P0 probe (if linked) used the scratch: the live pack's state is gone, activate it again */
static uint32_t pv_row = 0xFFFFFFFFu, pv_off_c, pv_len_c;                      /* the preview block of the row the list drew last (its place in the TOC copy) */
static void packs_reset(void)
{
    cfv_on = cfv_set = cfv_pre = cfv_id = cfv_pend = cfv_pendh = 0u; cfv_re = 0xFFFFFFFFu;
    mtoc_state = mtoc_count = mtoc_err = mtoc_bad_row = mtoc_src = mtoc_cyc = 0u; mwin_loads = mwin_last_cyc = mwin_max_cyc = mwin_last_hash = mwin_err = mwin_strikes = mwin_refused = 0u; mwin_readfail = mwin_readfail_cyc = mwin_q_last = mwin_q_max = mwin_last_row = 0u;
    toc_pv_off = toc_packs_off = toc_total = toc_coll[0] = toc_coll[1] = toc_una[0] = toc_una[1] = 0u; toc_sel[0] = 1u; toc_sel[1] = 0u; toc_lst[0] = 1u; toc_lst[1] = 0u;      /* no bin: row 0, Winamp Bars, is the one meter */
    win_row = 0xFFu; pack_act = 0xFFu; fb_row = 0u; ps_reset(&win_strike); toc_info.count = 0u; pv_row = 0xFFFFFFFFu;
    for (uint32_t i = 0; i < MTR_ROWS; i++) row_code[i] = 0u;
}
static int pack_ok(uint32_t m) { return m == win_row; }
static void fallback_builtin(void)                                       /* the meter on screen failed (struck out): the built-in meter takes over on its own first preset; no card read here (this runs inside a tick): its preset files come back at the next selection */
{
    cur = fb_row; act_builtin(); metr_attach(); force_next = 1;
    if (act.user_n) { uint16_t v[40]; if (user_preset(act.pre, v, 0)) { const meter_def_t *d = mdef(cur); for (uint32_t i = 0; i < d->np; i++) d->mv[i] = v[i]; def_apply(); } } else def_set_pre(act.pre);
}
static void pack_struck(uint32_t m)                                      /* the pack in the window hung or kept overrunning: it is out, the built-in meter takes over */
{
    row_code[m] = MPK_E_STRIKE; mwin_strikes++; mwin_err = MPK_E_STRIKE; win_row = 0xFFu; pack_act = 0xFFu; meter_stats.struck++;
    pend_drop();                                                         /* a selection still waiting for its clean run never reaches the saved word */
    fallback_builtin();
}
static void pack_tick(const void *vin)                                                   /* the shape wd_run wants (platform.h) */
{
    const mtr_in_t *in = (const mtr_in_t *)vin;
    if (pack_act != cur) { mpk_activate(&win_info, pack_window_data(), (volatile uint8_t *)PACK_SCRATCH); pack_act = cur; }
    pack_api.params = mdef(cur)->mv;
    PACK_CALL(win_info.entry, in, &pack_api);
}
static void dyn_stub_tick(const mtr_in_t *in) { if (in->force) gfx_text(in->x + 8u, in->y + in->h / 2u - 8u, "PACK NOT RUNNING", UI_RED, in->bg); }
static int desc_rd(void *ctx, uint32_t off, uint8_t *dst, uint32_t n)       /* the loaded pack's descriptor, straight out of the window, a word at a time */
{
    const act_t *d = (const act_t *)ctx;
    if (off > d->len || n > d->len - off) return 0;
    volatile uint8_t *base = pack_window_data();
    for (uint32_t i = 0; i < n; i++) { const uint32_t a = d->off + off + i; dst[i] = (uint8_t)(*(volatile uint32_t *)(base + (a & ~3u)) >> (8u * (a & 3u))); }
    return 1;
}
static void dyn_cache_build(void)                                 /* copy the numeric Configure descriptors of the loaded meter (the strings stay in the window: dyn_str) */
{
    md_hdr_t h;
    if (!md_header(desc_rd, &act, act.len, &h)) return;
    for (uint32_t i = 0; i < h.np && i < DYN_MAX_P; i++) {
        md_param_t p; md_param(desc_rd, &act, &h, i, &p);
        mpd_t *o = &dyn_pd[i];
        o->label = 0; o->type = p.type; o->hidden = p.hidden; o->min = p.min; o->max = p.max; o->step = p.step; o->nval = p.nval; o->when_idx = p.when_idx; o->when_val = p.when_val; o->vals = 0;
    }
}
/* One Configure string of the loaded meter m, read from the descriptor in the window into `buf` (n bytes, always terminated): the label of parameter `id` (choice < 0) or the name of its choice number `choice`. Another row, a
 * parameter or a choice that does not exist gives "". A page is a few thousand cycles of PSRAM reads, once, when a key is pressed. */
static const char *dyn_str(uint32_t m, uint32_t id, int32_t choice, char *buf, uint32_t n)
{
    buf[0] = 0;
    md_hdr_t h; md_param_t p; uint32_t so;
    if (m != cur || m != win_row || !md_header(desc_rd, &act, act.len, &h) || id >= h.np) return buf;
    md_param(desc_rd, &act, &h, id, &p);
    so = p.label;
    if (choice >= 0 && !md_val_off(desc_rd, &act, &p, (uint32_t)choice, &so)) return buf;
    if (md_string(desc_rd, &act, &h, so, buf, n) < 0) buf[0] = 0;
    return buf;
}
static void act_from_row(const mb_row_t *r)                       /* the pack meter of this TOC row is about to become the meter on screen: its name, limits, parameter count and identity from the TOC alone (no pack is read) */
{
    act.hash = r->id_hash; act.cmds = r->cmds; act.cyc = r->max_cycles; act.off = act.len = 0u; act.np = r->nparams; act.rev = r->params_rev;
    act.slot = (uint8_t)slot_of_hash(r->id_hash); act.mid = (uint16_t)mid_of_slot(act.slot);
    act.pre = act.custom = act.user_n = act.want_id = act.ext = 0u; mb_reset(&act.budget);
    for (uint32_t i = 0; i < sizeof act.name; i++) act.name[i] = i < sizeof r->name ? r->name[i] : 0;
    act.name[MD_MAX_STR] = 0;
}
/* The pack in the window is the meter of act: its descriptor must be sound and say what the TOC row says. Fills the loaded row's definition. 0 = ok, else MPK_E_DESC / MPK_E_DESC_BIG. */
static int dyn_register(uint32_t m)
{
    (void)m; const uint32_t size = win_info.size;
    if (size < 16u || (size & 3u)) return MPK_E_DESC;
    volatile uint32_t *t = (volatile uint32_t *)(pack_window_data() + size - 8u); const uint32_t len = t[0], mg = t[1];
    if (mg != MD_TRAILER || len < MD_HDR + 8u || len > size || len > MD_MAX_LEN || (len & 3u)) return MPK_E_DESC;
    act.off = size - len; act.len = len;
    md_hdr_t h;
    if (md_check(desc_rd, &act, len, TR_COUNT, &h) || h.np != act.np) return MPK_E_DESC;
    if (h.np > DYN_MAX_P) return MPK_E_DESC_BIG;
    meter_def_t *r = &act_def;
    r->name = act.name; r->tick = dyn_stub_tick; r->npre = 1u; r->set_pre = 0; r->pre_name = 0; r->mv = act_mv; r->pd = dyn_pd; r->np = (uint8_t)h.np; r->apply = 0; r->cmp = h.cmp;
    for (uint32_t i = 0; i < DYN_MAX_P; i++) act_mv[i] = 0;
    dyn_cache_build();
    return 0;
}
static void dyn_set_pre(uint32_t p)                                  /* a pack meter has one preset in itself, DEFAULT: the default of every parameter (the descriptor carries no preset table) */
{
    (void)p; md_hdr_t h; md_param_t q;
    if (!md_header(desc_rd, &act, act.len, &h)) return;
    for (uint32_t i = 0; i < h.np && i < DYN_MAX_P; i++) if (md_param(desc_rd, &act, &h, i, &q)) act_mv[i] = q.def;
}
static const char *dyn_pre_name(uint32_t p) { (void)p; return "DEFAULT"; }
/* ---- the preset files (fw2/art/mpreset_host.c, formats in fw2/cores/mpreset_core.h): the folder is named by the meter's id (first 8 hex digits), the decimal manifest-index folder of older cards is the fallback for the shipped seven ------------------------ */
#ifndef MPH_REAL                                                      /* a host test that does not run the preset files (the real ones are in fw2/art/mpreset_host.c): nothing found */
__attribute__((weak)) uint32_t mph_enter(uint32_t hash, uint32_t mid) { (void)hash; (void)mid; return 0u; }
__attribute__((weak)) void mph_name(uint32_t pos, char *out) { (void)pos; out[0] = 0; }
__attribute__((weak)) void mph_forget(uint32_t hash) { (void)hash; }
__attribute__((weak)) uint32_t mph_id1(uint32_t pos) { (void)pos; return 0u; }
__attribute__((weak)) int mph_find(uint32_t id1) { (void)id1; return -1; }
__attribute__((weak)) int mph_values(uint32_t hash, uint32_t pos, const mp_param_t *ps, uint32_t np, uint16_t *vals) { (void)hash; (void)pos; (void)ps; (void)np; (void)vals; return 0; }
#endif
#define KD_X(key, nm, id, lc, UC, np, cmp) mpk_##lc,
static const mpkd_t *const meter_keydef[METER_N] = { METER_LIST(KD_X) };      /* the key hashes and defaults of the built-in meters, generated with their descriptors */
static uint32_t ext_params(mp_param_t *ps)               /* the meter on screen's parameters as the preset reader needs them (key hash, range, default): from the descriptor of the pack in the window, from the generated tables for the built-in meter */
{
    if (cur == fb_row) { const meter_def_t *d = mdef(cur); uint32_t n = 0; for (; n < d->np && n < 40u; n++) { ps[n].key = meter_keydef[0][n].key; ps[n].min = d->pd[n].min; ps[n].max = d->pd[n].max; ps[n].def = meter_keydef[0][n].def; } return n; }
    md_hdr_t h; uint32_t n = 0;
    if (cur != win_row || !md_header(desc_rd, &act, act.len, &h)) return 0u;
    for (uint32_t i = 0; i < h.np && i < 40u; i++) { md_param_t p; if (!md_param(desc_rd, &act, &h, i, &p)) break; ps[n].key = p.key; ps[n].min = p.min; ps[n].max = p.max; ps[n].def = p.def; n++; }
    return n;
}
static int ext_get(uint32_t p, uint16_t *vals, char *name)
{
    if (name) mph_name(p, name);
    if (!vals) return 1;
    mp_param_t ps[40]; const uint32_t np = ext_params(ps);
    return np && mph_values(act.hash, p, ps, np, vals);
}
static void ext_enter_cur(void)                                     /* the meter on screen has just been selected: its preset files (when it has a folder) become its list: [DEFAULT] + the index */
{
    act.ext = 0u;
    const uint32_t n = mph_enter(act.hash, act.mid);
    if (!n) return;                                                  /* no files, damaged, or the governor is busy: the meter's one preset, DEFAULT (or its METR presets), stays */
    act.ext = 1u; act.user_n = (uint8_t)(n + 1u);
}
void meters_ext_enter(uint32_t m)                                    /* Configure > Preset is opened for the meter on screen: when its preset files are not in use (the first attempt at selection met a busy governor or a card read that failed, TAU DEV 222), try again now; the remembered file choice is applied once they are */
{
    if (m != cur || !meters_present(m) || act.ext) return;
    mph_forget(act.hash); ext_enter_cur();
    if (act.ext && act.want_id) apply_id();
}
int meters_present(uint32_t m) { return m < meter_count && (m == fb_row || (toc_sel[m >> 5] >> (m & 31u) & 1u)); }
static int row_listed(uint32_t m) { return m < meter_count && (m == fb_row || (toc_lst[m >> 5] >> (m & 31u) & 1u)); }      /* shown in the METER list */
static const meter_def_t *mdef(uint32_t m)
{
    if (m == cur) return m == fb_row ? &meter_table[0] : &act_def;
    if (m == fb_row || m >= meter_count) return &meter_table[0];
    mb_row_t r; idle_def.name = idle_name; idle_def.np = 0u;
    for (uint32_t i = 0; i < sizeof idle_name; i++) idle_name[i] = 0;
    if (toc_row(m, &r)) { for (uint32_t i = 0; i < MD_MAX_STR; i++) idle_name[i] = i < sizeof r.name ? r.name[i] : 0; idle_def.np = (uint8_t)r.nparams; }
    idle_def.tick = dyn_stub_tick; idle_def.npre = 1u; idle_def.set_pre = 0; idle_def.pre_name = 0; idle_def.mv = act_mv; idle_def.pd = dyn_pd; idle_def.apply = 0; idle_def.cmp = 0u;
    return &idle_def;                                                /* a row that is not on screen: its name and parameter count (from the TOC); nothing else is loaded */
}
static uint32_t def_npre(void) { return cur == fb_row ? meter_table[0].npre : 1u; }
static void def_set_pre(uint32_t p) { if (cur == fb_row) meter_table[0].set_pre(p); else dyn_set_pre(p); }
static const char *def_pre_name(uint32_t p) { return cur == fb_row ? meter_table[0].pre_name(p) : dyn_pre_name(p); }
static void def_apply(void) { if (cur == fb_row) meter_table[0].apply(); }              /* a pack reads its parameters from the host's table at every tick */
static void act_builtin(void)                                     /* the built-in meter is the one on screen: its identity from the TOC row of the fallback (the generated tables when there is no bin) */
{
    mb_row_t r; act.hash = shipped_meter_hash[0]; act.rev = shipped_meter_rev[0];
    if (toc_row(fb_row, &r)) { act.hash = r.id_hash; act.rev = r.params_rev; }
    act.cmds = meter_cmd_budget[0]; act.cyc = meter_cyc_limit[0]; act.off = act.len = 0u; act.mid = meter_manifest_id[0]; act.np = meter_table[0].np;
    act.slot = (uint8_t)slot_of_hash(act.hash);
    act.pre = act.custom = act.user_n = act.want_id = act.ext = 0u; mb_reset(&act.budget); act.name[0] = 0;
}
static int meter_row_hash31(uint32_t m, uint32_t *h31) { uint32_t h; if (!row_hash_of(m, &h)) return 0; *h31 = hash31_of_row_hash(h); return 1; }
static uint32_t row_key(uint32_t m)                                 /* the tuning key of row m: the low 16 bits of its id_hash and the low 4 bits of its params_rev */
{
    if (m == cur) return tune_key(act.hash, act.rev);
    uint8_t b[2]; uint32_t h;
    if (!row_hash_of(m, &h) || !toc_rd(0, MB_HDR + MB_TOC * m + 80u, b, 2u)) return TUNE_KEY_NONE;
    return tune_key(h, bytes_ld16le(b));
}
static int row_tunable(uint32_t m) { return mtoc_state != 1u || !(toc_coll[m >> 5] >> (m & 31u) & 1u); }       /* two rows sharing the low 16 bits of their hash would share a tuning key: such a meter runs from its defaults and saves no tuning (spec section 3) */
uint32_t meters_thumb_len(uint32_t m)                                /* a pack meter's preview, from the TOC's preview block (palette 64 B, then the run-length stream) */
{
    if (m >= meter_count || m == fb_row || !meters_present(m)) return 0u;
    if (m != pv_row) { mb_row_t r; if (!toc_row(m, &r)) return 0u; pv_row = m; pv_off_c = r.preview_off; pv_len_c = r.preview_len; }
    return pv_len_c > MB_PAL ? pv_len_c - MB_PAL : 0u;
}
int meters_thumb_rle(uint32_t m, uint32_t i, uint8_t *v) { return i < meters_thumb_len(m) && toc_rd(0, pv_off_c + MB_PAL + i, v, 1u); }
int meters_thumb_col(uint32_t m, uint32_t c, uint16_t *fixed, uint8_t *a, uint8_t *b, uint8_t *t, uint8_t *n)       /* ... and palette entry c (the layout of generated/meter_thumbs.h mth_col_t) */
{
    uint8_t e[8]; if (!meters_thumb_len(m) || c >= 8u || !toc_rd(0, pv_off_c + 8u * c, e, 8u)) return 0;
    *fixed = (uint16_t)((uint32_t)e[0] | ((uint32_t)e[1] << 8)); *a = e[2]; *b = e[3]; *t = e[4]; *n = e[5]; return 1;
}
int meters_is_builtin(uint32_t m) { return m == fb_row && m < meter_count; }
uint32_t meters_row_flags(uint32_t m)                                /* what the list needs to know of a row (bits: meters_toc.h) */
{
    uint32_t f = 0u;
    if (m >= meter_count) return 0u;
    mb_row_t r; const int have = toc_row(m, &r);
    if (m == fb_row || (have && (r.flags & MB_F_VISIBLE))) f |= MROW_VISIBLE;
    if (toc_una[m >> 5] >> (m & 31u) & 1u) f |= MROW_UNAVAILABLE;
    if (row_code[m]) f |= MROW_REFUSED;
    if (!row_tunable(m)) f |= MROW_NO_TUNING;
    if (meters_present(m)) f |= MROW_SELECTABLE;
    if (have && (r.flags & MB_F_BINARY_ONLY)) f |= MROW_BINARY_ONLY;
    return f;
}
const char *meters_row_name(uint32_t m, char *buf, uint32_t n)       /* the name of row m into buf (always terminated): the built-in meter's own name, a pack meter's from its TOC row */
{
    uint32_t i = 0; mb_row_t r;
    if (n == 0u) return buf;
    const char *s = m == fb_row || !toc_row(m, &r) ? meter_table[0].name : r.name;
    for (; i + 1u < n && i < MTR_NAME_LEN && s[i]; i++) buf[i] = s[i];
    buf[i] = 0; return buf;
}
/* Selection is the ONLY place a pack is loaded (X, the Settings list, the boot restore): never inside a tick, between pictures, with one forced repaint; the audio stream is untouched. A refusal falls back to the built-in meter. */
static void select_row(uint32_t r, uint32_t boot)
{
    int refused = 0;
    if (r >= meter_count || !meters_present(r)) r = fb_row;
    keep_capture();                                                  /* before anything of the meter that is leaving changes */
    pend_clear();                                                    /* a selection that was still waiting for its clean run is replaced by this one */
    cur = r; force_next = 1;
    if (r != fb_row) {
        mb_row_t row; int e = r < toc_info.count && toc_row(r, &row) ? 0 : (int)MB_E_COUNT;
        if (!e && r != win_row) e = window_load(r);
        if (!e) { act_from_row(&row); e = dyn_register(r); if (e) { win_row = 0xFFu; pack_act = 0xFFu; } }
        if (e) { row_code[r] = (uint32_t)e; mwin_err = (uint32_t)e; mwin_refused++; mwin_last_row = r; cur = fb_row; refused = 1; }          /* refused: the built-in Winamp Bars, the row marked with the reason */
        else { row_code[r] = 0u; ps_reset(&win_strike); }
    }
    if (cur == fb_row) act_builtin();
    metr_attach();
    ext_enter_cur();
    activate_params();
    msel_cur_notune = !row_tunable(cur);
    if (boot) return;                                                /* the boot restore: the saved selection is what was committed */
    if (refused) { msel_aborts++; return; }                          /* a refusal never reaches the saved word */
    if (cur_hash31() == msel_saved || cur == fb_row) commit_now();   /* the committed meter again, or the built-in one (it cannot hang) */
    else pend_start();
}
/* ---- Configure of a meter that is NOT the set one (D-M25) ----
 * The page works on the meter on screen (`cur`), so opening it for another row LOADS that row for the page (the same select_row as everywhere: quiesce, counted card reads, one forced repaint, strikes and refusals as for any
 * pack) and leaving it loads the set meter back. It goes through select_row's boot path (boot = 1): no commit rule, no pending selection, no abort count, nothing reaches the saved word, so a Configure NEVER changes which
 * meter the card remembers; only A in the list (meters_select) does. What is saved of the page's meter is its tuning, through the settings interface, like any other. */
int meters_cfg_begin(uint32_t row)                                   /* 0 = cur is now `row` (a preview when it is not the set meter); else the refusal code, and the set meter is back */
{
    if (cfv_on) meters_cfg_end();                                    /* never nested */
    if (row == cur) return 0;                                        /* the set meter: nothing to remember, nothing to restore */
    if (!meters_present(row)) return 1;
    cfv_set = cur; cfv_pre = act.pre; cfv_id = act.want_id; cfv_pend = pend_on; cfv_pendh = msel_pend_hash;
    select_row(row, 1u);
    cfv_on = 1u;
    if (cur != row) { const uint32_t code = row < MTR_ROWS && row_code[row] ? row_code[row] : 1u; meters_cfg_end(); return (int)code; }
    return 0;
}
void meters_cfg_end(void)                                            /* the Configure page was left: the set meter comes back with its preset (and its tuning, which activate_params finds in the pool) */
{
    if (!cfv_on) return;
    cfv_on = 0u;
    select_row(cfv_set, 1u);
    if (cur == cfv_set && !act.custom) meters_preset_restore(cur, cfv_id, cfv_pre);
    if (cfv_pend) { if (cur == cfv_set) { pend_on = 1u; pend_t0 = cycles(); msel_pend_hash = cfv_pendh; } else msel_aborts++; }        /* a selection that was waiting for its clean run waits again, from now */
}
void meters_cfg_remember(void) { if (cfv_on) cfv_re = cur; }         /* the page is about to be left for the Report: remember which meter it showed */
uint32_t meters_cfg_reopen(void) { const uint32_t r = cfv_re; cfv_re = 0xFFFFFFFFu; return r; }       /* ... and ask for it when the page comes back (0xFFFFFFFF: none; consumed once) */
uint32_t meters_cfg_active(void) { return cfv_on; }                  /* 1 while a Configure page shows a meter that is not the set one */
uint32_t meters_cfg_set(void) { return cfv_on ? cfv_set : cur; }
int meters_select_hash(uint32_t h31)                                  /* the boot restore: 1 when the meter is there and runs, else Winamp Bars runs and the saved hash is kept to be written back */
{
    uint32_t fbh = shipped_meter_hash[0] & 0x7FFFFFFFu;
    mb_row_t r; if (toc_row(fb_row, &r)) fbh = hash31_of_row_hash(r.id_hash);
    msel_saved = h31 ? h31 : fbh;                                     /* what a card remembers stays until the user picks another meter (a meter that is gone, unavailable or refused is kept) */
    if (h31) for (uint32_t m = 0; m < meter_count; m++) { uint32_t h; if (meters_present(m) && meter_row_hash31(m, &h) && h == h31) { select_row(m, 1u); return cur == m; } }
    select_row(fb_row, 1u);
    return h31 == 0u || fbh == h31;
}
static void apply_id(void)                                          /* the meter runs on files: its remembered id becomes the selected preset; an id that is no longer in the list is forgotten and the meter goes to its defaults */
{
    int pos = act.want_id ? mph_find(act.want_id) : 0;
    if (pos < 0) { act.want_id = 0; pos = 0; }
    meters_preset_select(cur, (uint32_t)pos);
}
static int ext_on(void) { return act.ext; }
static uint32_t ext_id1(uint32_t p) { return mph_id1(p); }
static int ext_find(uint32_t id1) { return mph_find(id1); }
static int metr_owned(uint32_t mid) { for (uint32_t r = 0; r < meter_count; r++) { uint32_t h; if (row_hash_of(r, &h) && mid_of_slot(slot_of_hash(h)) == mid) return 1; } return 0; }
static const char *meters_pack_str(uint32_t m, uint32_t id, int32_t choice, char *buf, uint32_t n) { return m != fb_row ? dyn_str(m, id, choice, buf, n) : 0; }
static int meters_pack_run(const mtr_in_t *in)
{
    if (!pack_ok(cur)) return 0;
    const uint32_t tp = cycles();
    const int cut = wd_run(wd_limit(cyc_limit_of(cur)), pack_tick, in);           /* the hardware watchdog cuts an endless or far too long tick off (a bitstream without it just runs the tick) */
    const uint32_t took = cycles() - tp;
    if (cut) pack_struck(cur);                                                    /* struck out at once: Winamp Bars from the next picture, after a full repaint */
    else if (!in->force) {                                                        /* a forced repaint is the costliest picture by design: not judged */
        if (took > cyc_limit_of(cur)) meter_stats.overruns++;
        if (ps_judge(&win_strike, took, cyc_limit_of(cur))) pack_struck(cur);       /* three strikes: out */
    }
    return 1;
}
