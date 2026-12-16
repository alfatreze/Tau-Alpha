// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "meters_internal.h"

/* User presets (the METR section of tau-assets.bin) replace a meter's built-in ones. The section is copied to PSRAM at boot (the tag buffer it arrives in is reused); when a meter is selected (the built-in one or a pack, right after its
 * pack is loaded and its descriptor registered) its entry is looked up by the meter's manifest id and a preset is read back a word at a time (the window takes word accesses only) into a small buffer, through the same metr_core.h
 * that the host test checks against the Python writer. */
#ifndef METR_PSRAM
#define METR_PSRAM PSRAM_DATA_W(PSRAM_METR)
#endif
#define METR_MAX_BYTES (PSRAM_METR_SIZE - 0x1000u)                  /* the METR region less its last 4 KB (the preset files' index, art/mpreset_host.c) */
MTR_STATE static uint32_t metr_n;                                   /* the bytes of the METR section in PSRAM (0 none) */
static metr_e_t ue;                                                 /* the selected meter's entry in it (valid when act.user_n and not act.ext) */
static metr_p_t sh[40];                                            /* the parameter shapes of the selected meter, from its descriptors, rebuilt when needed (all of them at once cost 2,560 B of hot RAM) */
static uint8_t is_wide(const mpd_t *p) { return p->type == 3u || (p->type == 0u && p->max > 255u); }
static const metr_p_t *shapes(uint32_t m)
{
    const meter_def_t *d = mdef(m);
    for (uint32_t i = 0; i < d->np && i < 40u; i++) {
        sh[i].min = d->pd[i].min; sh[i].max = d->pd[i].max; sh[i].kind = d->pd[i].type; sh[i].enum_n = d->pd[i].nval; sh[i].wide = is_wide(&d->pd[i]);
    }
    return sh;
}
#define TUNE_SLOTS 2u                                   /* the tuning pool: two slots of TUNE_WORDS words, one tuned meter each; the one saved least recently is evicted */
static uint32_t tune_cache[TUNE_SLOTS][TUNE_WORDS];
/* the key of the tuning in each slot (tune_key: the low 16 bits of the meter's id hash and the low 4 bits of its params_rev): a tuning follows its meter, not a table
 * position */
static uint32_t tune_k[TUNE_SLOTS] = { TUNE_KEY_NONE, TUNE_KEY_NONE };
static uint8_t tune_newer;
static void tune_clear_slot(uint32_t s) { for (uint32_t k = 0; k < TUNE_WORDS; k++) tune_cache[s][k] = 0; tune_k[s] = TUNE_KEY_NONE; }
static void tune_drop(uint32_t m) { mset_pool_drop(row_key(m)); }       /* any tuning of meter m */
/* The pool of two tunings is the BACKEND of the settings interface (ui/meters_settings.h): these four are all the interface sees of it. */
int mset_pool_find(uint32_t key) { for (uint32_t s = 0; s < TUNE_SLOTS; s++) if (tune_k[s] == key) return (int)s; return -1; }
const uint32_t *mset_pool_words(uint32_t s) { return tune_cache[s < TUNE_SLOTS ? s : 0u]; }
void mset_pool_drop(uint32_t key) { for (uint32_t s = 0; s < TUNE_SLOTS; s++) if (tune_k[s] == key) tune_clear_slot(s); }
void mset_pool_store(uint32_t key, const uint32_t *w)
{
    uint32_t s = TUNE_SLOTS;                                        /* the slot of this meter, else an empty one, else the one saved least recently */
    for (uint32_t i = 0; i < TUNE_SLOTS; i++) if (tune_k[i] == key) s = i;
    for (uint32_t i = 0; i < TUNE_SLOTS && s == TUNE_SLOTS; i++) if (tune_k[i] == TUNE_KEY_NONE) s = i;
    if (s == TUNE_SLOTS) s = tune_newer ? 0u : 1u;
    for (uint32_t k = 0; k < TUNE_WORDS; k++) tune_cache[s][k] = w[k];
    tune_k[s] = key; tune_newer = (uint8_t)s;
}
uint32_t meters_npre(uint32_t m) { return m != cur ? 1u : act.user_n ? act.user_n : def_npre(); }
static uint32_t anchor_of(void) { return act.ext ? (uint32_t)act.want_id : (uint32_t)act.pre; }      /* what a saved tuning is anchored to: the file's id + 1 (0 = the defaults) while the meter runs on files, else the position */
static uint32_t metr_b(uint32_t off) { return (METR_PSRAM[off >> 2] >> (8u * (off & 3u))) & 0xFFu; }
static int user_preset(uint32_t p, uint16_t *vals, char *name)       /* reads preset p of the selected meter from its preset files (or the PSRAM copy of METR); 0 when it cannot be read now */
{
    if (ext_on()) return ext_get(p, vals, name);
    uint8_t buf[96]; metr_e_t e = ue; const uint32_t at = e.off + p * e.psize, w0 = at & ~3u, w1 = (at + e.psize + 3u) & ~3u;
    for (uint32_t w = w0; w < w1; w += 4u) { const uint32_t v = METR_PSRAM[w >> 2]; for (uint32_t k = 0; k < 4u && w - w0 + k < sizeof buf; k++) buf[w - w0 + k] = (uint8_t)(v >> (8u * k)); }
    e.off = at - w0; e.psize = 0u;
    if (name) metr_name(buf, &e, 0u, name);
    if (vals) metr_values(buf, &e, 0u, shapes(cur), mdef(cur)->np, vals);
    return 1;
}
static void metr_attach(void)                                      /* the METR entry of the meter just selected (its descriptors are registered): its presets replace the meter's own, its boot preset is the first one */
{
    act.user_n = 0;
    if (!metr_n || act.mid == MTR_NO_MID) return;
    metr_e_t e;
    if (!metr_find_rd(metr_b, metr_n, act.mid, shapes(cur), mdef(cur)->np, &e)) return;
    ue = e; act.user_n = e.npre; act.pre = e.def;
}
static void meters_presets_reset(void) { tune_clear_slot(0u); tune_clear_slot(1u); tune_newer = 0u; metr_n = 0u; }
/* the METR section of tau-assets.bin: validated, copied to PSRAM (a pack is not loaded at boot: each meter looks its entry up when it is selected); returns how many
 * entries belong to a meter of the TOC (by manifest id) */
uint32_t meters_metr_load(const uint8_t *src, uint32_t n)
{
    if (n > METR_MAX_BYTES || metr_check(src, n)) return 0;
    for (uint32_t w = 0; w < (n + 3u) / 4u; w++)
        METR_PSRAM[w] = (uint32_t)src[4u * w] | ((w * 4u + 1u < n ? (uint32_t)src[4u * w + 1u] : 0u) << 8) | ((w * 4u + 2u < n ? (uint32_t)src[4u * w + 2u] : 0u) << 16)
                      | ((w * 4u + 3u < n ? (uint32_t)src[4u * w + 3u] : 0u) << 24);
    metr_n = n;
    uint32_t done = 0, pos = 14u; const uint32_t count = (uint32_t)src[12] | ((uint32_t)src[13] << 8);
    for (uint32_t k = 0; k < count && pos + 2u <= n; k++) {
        const uint32_t len = (uint32_t)src[pos] | ((uint32_t)src[pos + 1u] << 8), at = pos + 2u;
        if (len < 7u || at + len > n) break;
        pos = at + len;
        if (metr_owned(src[at])) done++;
    }
    if (meters_present(cur)) { metr_attach(); if (act.user_n) meters_preset_select(cur, act.pre); }        /* the meter already on screen (a test, or a core that loads METR late) */
    return done;
}
uint32_t meters_preset_of(uint32_t m) { return m == cur ? act.pre : 0u; }
void meters_preset_select(uint32_t m, uint32_t p)
{
    if (m != cur || !meters_present(m)) return;                                       /* only the meter on screen is loaded: another meter starts from its first preset when it is selected */
    if (p >= meters_npre(m)) p = 0u;
    /* a preset file that cannot be read now (busy, damaged): the meter keeps what it has */
    if (act.user_n) { uint16_t v[40]; if (!user_preset(p, v, 0)) return; const meter_def_t *d = mdef(m); for (uint32_t i = 0; i < d->np; i++) d->mv[i] = v[i]; def_apply(); }
    else def_set_pre(p);
    act.pre = (uint8_t)p; act.custom = 0u; tune_drop(m);
    act.want_id = act.ext ? (uint8_t)ext_id1(p) : 0u;                                 /* a preset file is remembered by its id, a pack's own preset by its position */
    force_next = 1;
}
void meters_preset_next(void) { meters_preset_select(cur, (act.pre + 1u) % meters_npre(cur)); }
const char *meters_preset_name(void)
{
    static char nm[METR_NAME];
    if (act.custom) return "CUSTOM";
    if (act.user_n) { user_preset(act.pre, 0, nm); return nm; }
    return def_pre_name(act.pre);
}
/* ---- saving a tuning (cores/tune_core.h): the parameters of ONE meter that differ from its preset, in four persisted words; two slots, keyed by the meter's id hash (low 16 bits) and params_rev (low 4 bits) ---- */
static uint16_t tm_max[40];
static const uint16_t *tune_max_of(uint32_t key, uint32_t *np)         /* the largest value of each parameter of the meter on screen when `key` names it; 0 for any other key: its tuning cannot be read now */
{
    if (!meters_present(cur) || row_key(cur) != key || !row_tunable(cur)) return 0;
    const meter_def_t *d = mdef(cur); *np = d->np;
    for (uint32_t i = 0; i < d->np && i < 40u; i++) tm_max[i] = d->pd[i].type == 3u ? 65535u : d->pd[i].type == 2u ? 1u : d->pd[i].type == 1u ? (uint16_t)(d->pd[i].nval ? d->pd[i].nval - 1u : 0u) : d->pd[i].max;
    return tm_max;
}
/* the parameter maxima of a shipped meter by its layout-1 table index: lets the one-time migration of a layout-1 card keep its tunings (settings_init_t); 0 for any other
 * index */
const uint16_t *meters_shipped_max_of(uint32_t idx, uint32_t *np)
{
    if (idx >= SHIPPED_TMAX_N) return 0;
    *np = shipped_tmax_np[idx]; return &shipped_tmax[shipped_tmax_off[idx]];
}
void meters_tune_save(uint32_t m)            /* the parameters of the meter on screen were edited (or reset): store what differs from its preset, replacing any tuning of another meter */
{
    if (m != cur || !meters_present(m)) return;
    const meter_def_t *d = mdef(m);
    if (!act.custom || !row_tunable(m)) { tune_drop(m); return; }
    uint16_t keep[40], base[40];
    for (uint32_t i = 0; i < d->np && i < 40u; i++) keep[i] = d->mv[i];
    if (act.user_n) { if (!user_preset(act.pre, base, 0)) { tune_drop(m); return; } } else { def_set_pre(act.pre); for (uint32_t i = 0; i < d->np && i < 40u; i++) base[i] = d->mv[i]; }
    for (uint32_t i = 0; i < d->np && i < 40u; i++) d->mv[i] = keep[i];
    def_apply();
    uint32_t np = 0; const uint16_t *mx = tune_max_of(row_key(m), &np);
    meter_settings_t st; st.preset = (uint8_t)anchor_of(); st.n = 0;                  /* the sparse record: what differs from the preset (ui/meters_settings.h) */
    for (uint32_t i = 0; i < np && i < MS_MAX_ENTRIES; i++) if (keep[i] != base[i]) { st.idx[st.n] = (uint8_t)i; st.val[st.n] = keep[i]; st.n++; }
    if (!mx || !meter_settings_put(act.hash, act.rev, &st, mx, np)) tune_drop(m);
}
uint32_t meters_payload(uint32_t m, uint8_t *out)                  /* the SR_T_METERCFG entry: manifest meter id, schema 1, preset (0xFF = tuned), nparams, then the values (two bytes for a wide one) */
{
    if (m != cur || !meters_present(m)) return 0;
    const meter_def_t *d = mdef(m); uint32_t n = 0;
    out[n++] = (uint8_t)mid_of(m); out[n++] = 1u; out[n++] = act.custom ? 0xFFu : act.pre; out[n++] = d->np;
    for (uint32_t i = 0; i < d->np; i++) { out[n++] = (uint8_t)d->mv[i]; if (is_wide(&d->pd[i])) out[n++] = (uint8_t)(d->mv[i] >> 8); }
    return n;
}
void meters_tune_words(uint32_t *w) { for (uint32_t s = 0; s < TUNE_SLOTS; s++) for (uint32_t k = 0; k < TUNE_WORDS; k++) w[s * TUNE_WORDS + k] = tune_cache[s][k]; }
uint32_t meters_tune_newer(void) { return tune_newer; }
static uint32_t tune_words_key(const uint32_t *w)                    /* the key a persisted record names (check 8 bits, then the 20-bit key), TUNE_KEY_NONE for an empty slot */
{
    uint8_t b[16]; uint32_t pos = 8u, any = 0u;
    for (uint32_t k = 0; k < TUNE_WORDS; k++) any |= w[k];
    if (!any) return TUNE_KEY_NONE;
    tune_from_words(w, b); return tune_get(b, &pos, 20u);
}
static void tune_reapply(void)                                        /* the meter on screen was just loaded (or the saved words changed): apply the settings stored for it, when they were made from the preset now selected */
{
    if (!meters_present(cur) || !row_tunable(cur)) return;
    uint32_t np = 0; const uint16_t *mx = tune_max_of(row_key(cur), &np); meter_settings_t st;
    if (!mx || !meter_settings_get(act.hash, act.rev, mx, np, &st) || st.preset != anchor_of()) return;
    const meter_def_t *d = mdef(cur);
    for (uint32_t k = 0; k < st.n; k++) { uint32_t v = st.val[k]; const mpd_t *p = &d->pd[st.idx[k]]; if (p->type == 0u && v < p->min) v = p->min; d->mv[st.idx[k]] = (uint16_t)v; }
    act.custom = 1u; def_apply(); force_next = 1;
}
/* the persisted words changed (boot): keep them in the pool; the tuning of the meter on screen is applied when it belongs to the preset now selected, the other slot's
 * meter gets its tuning when it is selected */
void meters_tune_apply(const uint32_t *wp, uint32_t newer)
{
    tune_newer = (uint8_t)(newer & 1u);
    for (uint32_t s = 0; s < TUNE_SLOTS; s++) {
        const uint32_t *w = &wp[s * TUNE_WORDS];
        int same = 1; for (uint32_t k = 0; k < TUNE_WORDS; k++) if (w[k] != tune_cache[s][k]) same = 0;
        if (same) continue;
        for (uint32_t k = 0; k < TUNE_WORDS; k++) tune_cache[s][k] = w[k];
        tune_k[s] = tune_words_key(w);
    }
    tune_reapply();
}
/* ---- what is remembered of a preset: a preset FILE by its id (7 bits, SF_METER_PRE_ID; the list can be reordered or replaced and the choice follows the id), a preset of the pack's own list by its position (SF_METER_PRE_POS) ---- */
uint32_t meters_preset_pos_saved(uint32_t m) { return m == cur && !act.want_id ? act.pre : 0u; }
uint32_t meters_preset_id_saved(uint32_t m) { return m == cur ? act.want_id : 0u; }
void meters_preset_restore(uint32_t m, uint32_t id1, uint32_t pos)
{
    if (m != cur) return;
    if (id1) { act.want_id = (uint8_t)id1; if (act.ext) apply_id(); return; }             /* the files are in use already (they were entered at selection): the id is applied; else the pack's own first preset runs */
    act.want_id = 0;
    if (pos != act.pre) meters_preset_select(m, pos);
}
void meters_params_changed(uint32_t m) { if (m != cur || !meters_present(m)) return; act.custom = 1u; def_apply(); force_next = 1; meters_tune_save(m); }
uint32_t meters_custom(uint32_t m) { return m == cur ? act.custom : 0u; }
static void activate_params(void)                                    /* the meter on screen was just selected: its preset (the one a saved tuning started from, else the first), then its tuning */
{
    uint32_t p = act.pre;                                            /* the boot preset of its METR entry, else the first */
    uint32_t pr = 0;
    if (row_tunable(cur) && meter_settings_preset(act.hash, act.rev, &pr)) {          /* a tuned meter comes back on the preset it was tuned from, so its tuning applies */
        if (ext_on()) { const int pos = pr ? ext_find(pr) : 0; if (pos >= 0) { p = (uint32_t)pos; act.want_id = (uint8_t)pr; } }
        else if (pr < meters_npre(cur)) p = pr;
    }
    if (p >= meters_npre(cur)) p = 0u;
    if (act.user_n) { uint16_t v[40]; if (user_preset(p, v, 0)) { const meter_def_t *d = mdef(cur); for (uint32_t i = 0; i < d->np && i < 40u; i++) d->mv[i] = v[i]; def_apply(); } }
    else { def_set_pre(p); def_apply(); }
    act.custom = 0u; act.pre = (uint8_t)p;
    tune_reapply();
}
