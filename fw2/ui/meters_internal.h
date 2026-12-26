// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The meter host's private interface: the state and the functions its parts share. The meter host is ONE translation unit, meters.c, which includes its parts
 * (meters_*.c, never compiled on their own) so that the compiler sees the whole module: it folds the built-in-only build (PACKS=0) to constants and inlines
 * the small helpers, as when the module was one file. Nothing else includes this header; the public interface is meter.h, meters_toc.h and meters_settings.h.
 *   meters.c           the unit: includes the parts, meters_init (the state they share is declared below)
 *   meters_registry.c  the built-in meter table, the rows the METER list and X walk, a row's Configure strings
 *   meters_presets.c   presets (built-in, METR, preset files) and the tuning pool
 *   meters_select.c    the saved selection and the commit rule
 *   meters_tick.c      the box, the inputs of a picture, the tick and its draw budget
 *   meters_packs.c     PACKS=1: the meter bin's TOC, the window loader, the watchdog strikes, Configure of another row
 *   meters_builtin.c   PACKS=0: the same interface with the built-in Winamp Bars as the only meter */
#ifndef METERS_INTERNAL_H
#define METERS_INTERNAL_H
#include "meter.h"
#include "meters_toc.h"
#include "meters_stats.h"
#include "meters_cost.h"
#include "theme.h"
#include "../gfx/gfx.h"
#include "../gfx/gfx_engine.h"
#include "../transport/mp3play_status.h"
#include "../platform/mmio.h"
#include "../platform/platform.h"
#include "../platform/psram_alias.h"                              /* the PSRAM regions and the instruction-cache flush */
#include "../cores/spectrum_core.h"
#include "../cores/audio_stats_core.h"
#include "../generated/meter_presets.h"
#include "../generated/meter_registry.h"
#include "../cores/metr_core.h"
#include "../cores/tune_core.h"
#include "meters_settings.h"
#include "ui_consts.h"
#include "../cores/meter_budget_core.h"
#include "../cores/pack_strike_core.h"
#include "../cores/helios_core.h"
#include "../cores/shipped_meter_ids.h"
#ifndef MTR_STATE
#ifdef P2_HOST
#define MTR_STATE                                                     /* a host build has no such section */
#else
#define MTR_STATE __attribute__((section(".psram_state")))      /* PSRAM state (word accesses, cleared by meters_init: the loader does not zero it): the loader's counters and the kept selection */
#endif
#endif

#define MTR_NO_MID 0xFFFFu                                          /* a meter that is not one of the shipped seven has no manifest id: no METR section and no decimal preset folder, only the folder named by its id */
#define MTR_ROWS 64u                                                /* TOC rows a bin may carry (meterbin_core.h MB_MAX_METERS) */
/* The saved selection follows a newly chosen meter only after it has run cleanly for this long (the commit rule, safe boot). 5 s: three overruns (the strike limit)
 * or a hang (cut by the watchdog within one tick) show within a second or two of drawing, a meter that fails on its first onset or first forced repaint shows within
 * a few seconds more, and a person who picks a meter and quits at once is still unlikely to be inside the window. */
#define MTR_COMMIT_SECS 5u
#define MTR_BOX_MAX 400u                                            /* the widest box a loadable meter gets: its arrays are sized for the handheld screen (the docked picture is 640 wide) */
#define MTR_NAME_LEN 24u                                            /* a TOC name field (1..23 characters and the NUL) */

/* ---- ONE active-meter record (external meters P2.4): the only per-meter hot state is that of the meter on screen. Everything else about a row is read from the TOC copy in PSRAM when it is needed; what is remembered per row
 * (the last refusal, which rows are selectable) lives in PSRAM, never in hot RAM. ---- */
typedef struct {
    uint32_t hash, cmds, cyc, off, len;                             /* the meter's id_hash, its draw-command ceiling and cycle limit (TOC row), where its descriptor sits in the window (a pack) */
    uint16_t mid, np, rev;                                          /* manifest id (METR, the old decimal preset folder; MTR_NO_MID), parameter count, params_rev (the tuning key) */
    /* the selected preset; edited since it was chosen; presets from METR or files (0: the meter's own); the preset FILE chosen (id + 1); the shipped slot 0..6 (7:
     * another meter: the statistics row); 1 while its preset files are in use */
    uint8_t pre, custom, user_n, want_id, slot, ext;
    uint8_t wide;                                                   /* 1: may get a box wider than MTR_BOX_MAX (the built-in meter); a pack was written for the 400-column screen */
    mb_t budget;                                                    /* the meter's own degrade level, from the draw commands it issues (cores/meter_budget_core.h) */
    char name[MTR_NAME_LEN];                                        /* a pack meter's name (from its TOC row); the built-in one reads meter_table */
} act_t;
static act_t act;                                                   /* the meter on screen */
static uint32_t cur;                                                /* its row */
static uint8_t force_next;                                          /* the next picture is a forced repaint */

/* the saved selection and the commit rule (meters_select.c; msel_* are Info rows) */
MTR_STATE static uint32_t keep_pos, keep_id, pend_on, pend_t0;      /* the 31-bit hash the register file holds; its preset while another meter is shown; a selection waiting for its clean run, and when it started */
static void meters_select_reset(void);
static uint32_t hash31_of_row_hash(uint32_t h);
static uint32_t cur_hash31(void);
static void commit_now(void);
static void pend_start(void);
static void pend_clear(void);
static void pend_drop(void);
static void keep_capture(void);

/* the registry (meters_registry.c) */
static uint32_t slot_of_hash(uint32_t h);
static uint32_t mid_of_slot(uint32_t s);
static uint32_t mid_of(uint32_t m);                                 /* the meter's manifest id (tau-assets.bin METR, the reports) */
static uint32_t cmd_limit_of(uint32_t m), cyc_limit_of(uint32_t m);

/* presets and tunings (meters_presets.c) */
static void meters_presets_reset(void);
static int user_preset(uint32_t p, uint16_t *vals, char *name);
static void metr_attach(void);
static void activate_params(void);

/* the backend: the meter bin and its packs (meters_packs.c, PACKS=1) or the built-in meter alone (meters_builtin.c, PACKS=0) */
static void packs_reset(void);
static const meter_def_t *mdef(uint32_t m);                                /* the meter of row m: the one on screen is complete; another row answers its name and parameter count only */
static uint32_t def_npre(void);
static void def_set_pre(uint32_t p);
static const char *def_pre_name(uint32_t p);
static void def_apply(void);
static uint32_t row_key(uint32_t m);
static int row_tunable(uint32_t m);
static int row_listed(uint32_t m);                                         /* shown in the METER list */
static void act_builtin(void);
static void ext_enter_cur(void);
static int ext_on(void);                                            /* the meter on screen runs on its preset files (act.ext; never without packs) */
static uint32_t ext_id1(uint32_t p);                                       /* the id + 1 of preset file p (0: not a file) */
static int ext_get(uint32_t p, uint16_t *vals, char *name);                /* preset p from the meter's preset files */
static int ext_find(uint32_t id1);                                         /* the position of the preset file with this id + 1, < 0 none */
static void apply_id(void);
static int metr_owned(uint32_t mid);                                       /* a row of the registry has this manifest id */
static const char *meters_pack_str(uint32_t m, uint32_t id, int32_t choice, char *buf, uint32_t n);      /* a pack row's Configure string, 0 for the built-in row */
static void select_row(uint32_t r, uint32_t boot);
static int meters_pack_run(const mtr_in_t *in);                            /* 1 when the meter on screen is a pack and this tick ran it */
#endif
