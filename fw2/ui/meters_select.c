// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
#include "meters_internal.h"

/* The commit rule and the saved selection (PSRAM state, word accesses): see meters_select_row. */
MTR_STATE uint32_t msel_saved;
MTR_STATE uint32_t msel_commits, msel_aborts, msel_clean_s, msel_pend_hash, msel_skipped, msel_notune, msel_cur_notune, msel_rows;    /* Info rows MSEL: commits, selections cut before they committed (hang, strike, refusal), seconds the selection has run cleanly, the hash waiting, rows skipped as unavailable, rows without tuning (key collision), whether the meter on screen has none, rows X can reach */
static void meters_select_reset(void)
{
    msel_saved = shipped_meter_hash[0] & 0x7FFFFFFFu; keep_pos = keep_id = 0u; pend_on = pend_t0 = 0u;
    msel_commits = msel_aborts = msel_clean_s = msel_pend_hash = msel_skipped = msel_notune = msel_cur_notune = msel_rows = 0u;
}
/* ---- the saved selection and the commit rule (safe boot, spec section 2 item 4) ----
 * The register file word the Pocket saves on Quit holds the id_hash of the COMMITTED meter. A meter the user selects is committed only after it has run cleanly for MTR_COMMIT_SECS (a drawn tick at least that long after the
 * selection, with no strike, refusal or watchdog cut in between); the built-in Winamp Bars cannot hang, so choosing it commits at once. A meter cut by the watchdog, struck out or refused inside the window never reaches
 * the saved word: the next boot starts on the last clean meter. Selecting the meter that is already committed changes nothing. A newly installed meter (a row never selected) is never selected by itself: the saved
 * selection is a hash, not a position. What this does NOT cover: a hang that resets the core (nothing survives a reset, and the Pocket saves persist values on Quit only, so such a hang plus a power cycle never persists). */
static uint32_t hash31_of_row_hash(uint32_t h) { return h & 0x7FFFFFFFu; }
static uint32_t cur_hash31(void) { return hash31_of_row_hash(act.hash); }
static int shown_is_saved(void) { return cur_hash31() == msel_saved; }
static void commit_now(void) { msel_saved = cur_hash31(); if (pend_on) msel_commits++; pend_on = 0u; msel_pend_hash = 0u; }
static void pend_start(void) { pend_on = 1u; pend_t0 = cycles(); msel_pend_hash = cur_hash31(); msel_clean_s = 0u; }
static void pend_clear(void) { pend_on = 0u; msel_pend_hash = 0u; }                  /* the selection waiting for its clean run is replaced by another choice */
static void pend_drop(void) { if (pend_on) msel_aborts++; pend_clear(); }              /* ... or cut: a strike or a hang */
uint32_t meters_saved_hash(void) { return msel_saved; }                       /* what the register file holds: the committed meter, or the saved one that could not be honoured at boot (kept until the user picks another) */
uint32_t meters_hash_is_shown(void) { return !pend_on && shown_is_saved(); }   /* 1 when the saved meter is the one on screen: its preset is live; else the kept snapshot is saved */
uint32_t meters_saved_pos(void) { return meters_hash_is_shown() ? meters_preset_pos_saved(cur) : keep_pos; }
uint32_t meters_saved_id(void) { return meters_hash_is_shown() ? meters_preset_id_saved(cur) : keep_id; }
void meters_keep_preset(uint32_t pos, uint32_t id1) { keep_pos = pos; keep_id = id1; }      /* the boot: the saved preset of a saved meter that is not on screen (removed, refused) is written back unchanged */
static void keep_capture(void) { if (shown_is_saved()) { keep_pos = act.want_id ? 0u : act.pre; keep_id = act.want_id; } }      /* the committed meter is about to leave the screen: its preset stays what is saved until another meter commits */
void meters_select(uint32_t idx) { select_row(idx, 0u); }
void meters_next(int dir)
{
    select_row(meters_ui_step(cur, dir), 0u);                           /* the next row of the one list (the Settings list shows the same rows in the same order) */
}
