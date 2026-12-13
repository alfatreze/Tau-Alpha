// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera (MP3 decoder v2), WP-17: the window-unit glue (unit_glue.h). Own code (Tau Alpha). Protocol facts from docs/specs/features/mera/MP3_WINDOW_UNIT_ABI_2026-11-25.md
 * section 6 and fw/mp3_poly_hw.h: every _start() must be preceded by the previous slot's _finish() (the unit ignores pushes while busy); _start() returns 0 only
 * when the unit is disabled; _finish() returns 0 on a timeout (the unit is then disabled for the session and pcm is untouched). */
#include "unit_glue.h"
#include "dct32.h"
#include "mp3v2_api.h"
#include "spectrum.h"
#include "../../../fw/mp3_poly_hw.h"

/* a slot that cannot come from the unit: silence, counted (M-208); out of line and cold (WP-19: kept out of the DCT32 phase's hot code) */
static __attribute__((noinline, cold)) uint32_t silent_slot(int16_t *pcm, int n, mp3v2_unit_cnt_t *cnt)
{
    for (int i = 0; i < n; i++) pcm[i] = 0;
    cnt->silent_slots++;
    tau_poly_stat_silent++;
    return MP3V2_F_UNIT_SILENT;
}

/* read the slot in flight into its place in pcm: stereo straight into the interleaved output, mono the left half (B-1172: the right half is a copy), read
 * straight into place by poly_hw.c's tau_poly_hw_finish_left (WP-19: no 64-value copy; poly_hw.c, which also unrolls the push and read) */
MP3V2_HOT("d4") static uint32_t finish_slot(int16_t *pcm, int t, int nch, mp3v2_unit_cnt_t *cnt)
{
    if (nch == 2) {
        if (tau_poly_hw_finish(pcm + 64 * t)) return 0;
        return silent_slot(pcm + 64 * t, 64, cnt);
    }
    if (tau_poly_hw_finish_left(pcm + 32 * t)) return 0;
    return silent_slot(pcm + 32 * t, 32, cnt);
}

MP3V2_HOT("d5") uint32_t mp3v2_unit_granule(const int32_t *sub0, const int32_t *sub1, int nch, int32_t *work, int16_t *pcm, mp3v2_unit_cnt_t *cnt)
{
    uint32_t fl = 0, sat = 0;
    int pending = 0;
    int32_t *w1 = nch == 2 ? work + 32 : work;                 /* mono: the same 32 words as both channels */
    for (int t = 0; t < 18; t++) {
        sat += mp3v2_dct32(sub0 + 32 * t, work);              /* runs while the unit still computes slot t - 1 */
        if (nch == 2) sat += mp3v2_dct32(sub1 + 32 * t, work + 32);
        if (pending) fl |= finish_slot(pcm, t - 1, nch, cnt);
        pending = tau_poly_hw_start((const int *)work, (const int *)w1);   /* int32_t is long on rv32 newlib: same 32-bit object */
        if (!pending) fl |= silent_slot(pcm + 32 * nch * t, 32 * nch, cnt);
    }
    if (pending) fl |= finish_slot(pcm, 17, nch, cnt);
    if (sat) { cnt->sat_word += sat; fl |= MP3V2_F_SATURATED; }
    return fl;
}

/* ABI section 9: the PCM of the 16th slot of the LCG stimulus (seed 0x5EED, s = 1664525 s + 1013904223, word = ((s >> 8) mod 2^23) - 2^22, 64 words per slot,
 * channel 0 then channel 1), as printed by `python3 tools/mp3_v2/window_abi_check.py --selftest` (the test compares this table with that output) */
static const int16_t selftest_pcm[2][32] MP3V2_COLD_DATA = {
    { 17707, -20795, -5139, 12130, -4634, -17987, -8860, -12975, -6533, 10762, -18211, 4612, -21220, -3969, -27952, 7443,
      9106, 15020, -3624, 25127, 2156, -21804, -3302, -2792, -8878, -15643, -7218, 6883, 9232, -30964, 19592, 9254 },
    { -10339, -14857, 8240, 23240, -27905, -11761, -22830, 9070, -16404, -1968, -2422, -17833, 18309, -5064, 4567, -10546,
      9814, 10054, -18021, 12395, -17442, -12131, 12928, 14688, -13240, 15086, -6319, -11199, 1085, -4214, -8650, 7470 },
};

MP3V2_COLD int mp3v2_unit_selftest(void)
{
    if (!tau_poly_hw_enable) return 0;
    tau_poly_hw_clear();
    if (!tau_poly_hw_enable) return 0;
    uint32_t s = 0x5EEDu;
    int w[64];
    short pcm[64];
    for (int slot = 0; slot < 16; slot++) {
        for (int i = 0; i < 64; i++) { s = s * 1664525u + 1013904223u; w[i] = (int)((s >> 8) & 0x7FFFFFu) - (1 << 22); }
        if (!tau_poly_hw_start(w, w + 32) || !tau_poly_hw_finish(pcm)) return 0;
    }
    for (int j = 0; j < 32; j++)
        if (pcm[2 * j] != selftest_pcm[0][j] || pcm[2 * j + 1] != selftest_pcm[1][j]) {
            tau_poly_stat_mismatch++;
            tau_poly_hw_enable = 0;
            return 0;
        }
    tau_poly_hw_clear();                                       /* the decoder starts from an empty history, as the standard's V = 0 */
    return tau_poly_hw_enable;
}
