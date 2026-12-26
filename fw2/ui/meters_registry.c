// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "meters_internal.h"

/* The built-in meter table, the rows the METER list and X walk, and a row's Configure strings. */
/* The module list is generated from the manifests (meter_registry.h, tools/player2/gen_meters_p2.py): a meter is its manifest plus one meter_<key>.c that provides these five functions and the live parameters. */
#define DECL(key, nm, id, lc, UC, np, cmp) extern void meter_##key##_tick(const mtr_in_t *in); extern void meter_##key##_preset(uint32_t); \
    extern const char *meter_##key##_preset_name(uint32_t); extern uint16_t meter_##key##_mv[]; extern void meter_##key##_apply(void);
METER_LIST(DECL)
#define ROW(key, nm, id, lc, UC, np, cmp) { nm, meter_##key##_tick, np, meter_##key##_preset, meter_##key##_preset_name, meter_##key##_mv, mpd_##lc, MPD_##UC##_N, meter_##key##_apply, cmp },
const meter_def_t meter_table[] = { METER_LIST(ROW) };              /* the built-in rows: Winamp Bars alone; every other meter is a row of the TOC and a pack */
uint32_t meter_count = METER_N;                                     /* the rows in use: the TOC rows (at most 64), or the built-in one with no bin */
_Static_assert(METER_N == 1u, "the built-in fallback meter is Winamp Bars alone: the window loader treats row fb_row as built-in and every other row as a pack");
static uint32_t slot_of_hash(uint32_t h) { for (uint32_t i = 0; i < SHIPPED_METERS_N; i++) if (shipped_meter_hash[i] == h) return i; return SHIPPED_METERS_N; }  /* _N: not shipped */
static uint32_t mid_of_slot(uint32_t s) { return s < SHIPPED_METERS_N ? shipped_meter_mid[s] : (uint32_t)MTR_NO_MID; }
static uint32_t mid_of(uint32_t m) { (void)m; return act.mid; }
static uint32_t cmd_limit_of(uint32_t m) { (void)m; return act.cmds; }
static uint32_t cyc_limit_of(uint32_t m) { (void)m; return act.cyc; }
uint32_t meters_cur(void) { return cur; }
const char *meters_name(void) { return mdef(cur)->name; }
const meter_def_t *meters_def(uint32_t m) { return mdef(m); }
/* The strings of a Configure row (fw2/ui/configure_view.c): a built-in meter's are static; the loaded pack meter's are read from its descriptor in the window into `buf` (see dyn_str). */
const char *meters_param_label(uint32_t m, uint32_t id, char *buf, uint32_t n)
{
    const char *s = meters_pack_str(m, id, -1, buf, n);
    if (s) return s;
    (void)buf; (void)n; const meter_def_t *d = mdef(m); return id < d->np ? d->pd[id].label : "";
}
const char *meters_param_choice(uint32_t m, uint32_t id, uint32_t val, char *buf, uint32_t n)
{
    const char *s = meters_pack_str(m, id, (int32_t)val, buf, n);
    if (s) return s;
    (void)buf; (void)n; const meter_def_t *d = mdef(m); return id < d->np && d->pd[id].vals && val < d->pd[id].nval ? d->pd[id].vals[val] : "";
}
/* The METER list and X walk ONE list of rows, in TOC order: the rows the TOC flags visible (the built-in fallback always), up to 64. A row this firmware cannot run is in
 * the list but greyed (MROW_UNAVAILABLE) and cannot be picked, X steps over it; a hidden row is not in it at all. */
uint32_t meters_ui_count(void) { uint32_t n = 0; for (uint32_t m = 0; m < meter_count; m++) n += (uint32_t)row_listed(m); return n; }
uint32_t meters_ui_row(uint32_t i) { for (uint32_t m = 0; m < meter_count; m++) if (row_listed(m) && i-- == 0u) return m; return 0u; }       /* list position -> row */
uint32_t meters_ui_index(uint32_t row) { uint32_t n = 0; for (uint32_t m = 0; m < row && m < meter_count; m++) n += (uint32_t)row_listed(m); return n; }       /* row -> list position */
uint32_t meters_ui_step(uint32_t row, int dir)                           /* X: the next (dir > 0) or previous row of the list that can be picked, wrapping; `row` itself when there is no other */
{
    const uint32_t n = meters_ui_count(); uint32_t i = meters_ui_index(row);
    for (uint32_t k = 0; k < n; k++) { i = dir > 0 ? (i + 1u) % n : (i + n - 1u) % n; const uint32_t r = meters_ui_row(i); if (r != row && meters_present(r)) return r; }
    return row;
}
/* The older list of the rows that can be picked (the same rows the list shows, less the greyed ones): kept for the tests; the UI uses meters_ui_*. */
uint32_t meters_list_count(void) { uint32_t n = 0; for (uint32_t m = 0; m < meter_count; m++) n += (uint32_t)meters_present(m); return n; }
uint32_t meters_list_row(uint32_t i) { for (uint32_t m = 0; m < meter_count; m++) if (meters_present(m) && i-- == 0u) return m; return 0u; }       /* the i-th meter that is there -> its row */
uint32_t meters_list_index(uint32_t row) { uint32_t n = 0; for (uint32_t m = 0; m < row && m < meter_count; m++) n += (uint32_t)meters_present(m); return n; }       /* the other way */
uint32_t meters_row_configurable(uint32_t m) { return (meters_row_flags(m) & MROW_SELECTABLE) && mdef(m)->np > 0u; }       /* the row can run here and its TOC row says it has parameters */
