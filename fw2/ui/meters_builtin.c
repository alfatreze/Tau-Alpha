// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "meters_internal.h"

/* PACKS=0 (meters.c includes this part instead of meters_packs.c): no meter bin, no window; the built-in Winamp Bars is the one meter, row 0. */
static void packs_reset(void) { }
uint32_t meters_thumb_len(uint32_t m) { (void)m; return 0u; }
int meters_thumb_rle(uint32_t m, uint32_t i, uint8_t *v) { (void)m; (void)i; (void)v; return 0; }
int meters_thumb_col(uint32_t m, uint32_t c, uint16_t *fixed, uint8_t *a, uint8_t *b, uint8_t *t, uint8_t *n) { (void)m; (void)c; (void)fixed; (void)a; (void)b; (void)t; (void)n; return 0; }
int meters_present(uint32_t m) { return m < METER_N; }
static int row_listed(uint32_t m) { return m < METER_N; }
static const meter_def_t *mdef(uint32_t m) { return &meter_table[m < METER_N ? m : 0u]; }
static uint32_t def_npre(void) { return meter_table[0].npre; }
static void def_set_pre(uint32_t p) { meter_table[0].set_pre(p); }
static const char *def_pre_name(uint32_t p) { return meter_table[0].pre_name(p); }
static void def_apply(void) { meter_table[0].apply(); }
static void act_builtin(void)
{
    act.wide = 1u; act.hash = shipped_meter_hash[0]; act.rev = shipped_meter_rev[0]; act.cmds = meter_cmd_budget[0]; act.cyc = meter_cyc_limit[0]; act.off = act.len = 0u; act.mid = meter_manifest_id[0]; act.np = meter_table[0].np;
    act.slot = 0u; act.pre = act.custom = act.user_n = act.want_id = act.ext = 0u; mb_reset(&act.budget); act.name[0] = 0;
}
static uint32_t row_key(uint32_t m) { (void)m; return tune_key(act.hash, act.rev); }
static int row_tunable(uint32_t m) { (void)m; return 1; }
static void ext_enter_cur(void) { }
void meters_ext_enter(uint32_t m) { (void)m; }                      /* no loadable meters in this build: nothing to switch over */
int meters_is_builtin(uint32_t m) { return m == 0u; }
uint32_t meters_row_flags(uint32_t m) { return m == 0u ? (MROW_VISIBLE | MROW_SELECTABLE) : 0u; }
const char *meters_row_name(uint32_t m, char *buf, uint32_t n) { (void)m; uint32_t i = 0; if (n == 0u) return buf; for (; i + 1u < n && meter_table[0].name[i]; i++) buf[i] = meter_table[0].name[i]; buf[i] = 0; return buf; }
static int ext_on(void) { return 0; }
static uint32_t ext_id1(uint32_t p) { (void)p; return 0u; }
static int ext_get(uint32_t p, uint16_t *vals, char *name) { (void)p; (void)vals; (void)name; return 0; }
static int ext_find(uint32_t id1) { (void)id1; return -1; }
static void apply_id(void) { }
static int metr_owned(uint32_t mid) { return mid == meter_manifest_id[0]; }
static const char *meters_pack_str(uint32_t m, uint32_t id, int32_t choice, char *buf, uint32_t n) { (void)m; (void)id; (void)choice; (void)buf; (void)n; return 0; }
static int meters_pack_run(const mtr_in_t *in) { (void)in; return 0; }
static void select_row(uint32_t r, uint32_t boot)
{
    (void)r; cur = 0; force_next = 1; act_builtin(); metr_attach(); activate_params(); if (!boot) commit_now();
}
int meters_cfg_begin(uint32_t row) { return row == 0u ? 0 : 1; }       /* no loadable meters: Winamp Bars only */
void meters_cfg_end(void) { }
void meters_cfg_remember(void) { }
uint32_t meters_cfg_reopen(void) { return 0xFFFFFFFFu; }
uint32_t meters_cfg_active(void) { return 0u; }
uint32_t meters_cfg_set(void) { return 0u; }
int meters_select_hash(uint32_t h31)                                  /* the boot restore: Winamp Bars is the only meter */
{
    const uint32_t fbh = shipped_meter_hash[0] & 0x7FFFFFFFu;
    msel_saved = h31 ? h31 : fbh;
    select_row(0u, 1u);
    return h31 == 0u || fbh == h31;
}
