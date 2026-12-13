// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Mera (MP3 decoder v2), WP-17: the glue between the back end and the hardware window unit (tau_mp3_poly.sv) through the existing driver API of
 * fw2/decode/poly_hw.c (fw/mp3_poly_hw.h): per granule and channel the 18 slots' DCT32 words, pushed with one-slot pipelining (the next slot's DCT32 runs while
 * the unit computes), mono through the unit (B-1172, D-C06: the channel's words pushed as both channels, the left half read), the contract's failure rule (M-208:
 * a missing, disabled or never-finishing unit gives counted silence) and the unit self-test (M-209, ABI section 9). Own code (Tau Alpha).
 * Pre-gain (D-C04): applied in the requantiser's band scale (WP-12 section 3.3), so nothing here scales; unity is bit-identical to no pre-gain because the
 * spectrum is (tested end to end by sim/test_mp3v2_backend_unit.py). Linked by fw2/build.sh (WP-19). */
#ifndef FW2_DECODE_MP3V2_UNIT_GLUE_H
#define FW2_DECODE_MP3V2_UNIT_GLUE_H
#include <stdint.h>

/* Placement of code that runs once per track or seek (init, reset, the unit self-test, the pre-roll formula) and its constant: the firmware build (fw2/build.sh)
 * defines MP3V2_COLD_SECTION to put it in the cold (PSRAM) image, as front_c.h does for intensity stereo (fw2/platform/mmio.h P2_COLD_TEXT). Host builds: no attribute. */
#ifdef MP3V2_COLD_SECTION
#define MP3V2_COLD __attribute__((section(".cold_text"), noinline))
#define MP3V2_COLD_DATA __attribute__((section(".cold_data")))
#else
#define MP3V2_COLD
#define MP3V2_COLD_DATA
#endif

/* counters of the glue; the granule loop (WP-18) adds them to mp3v2_stats_t (sat_word, unit_silent_slots) */
typedef struct {
    uint32_t sat_word;        /* words clamped to +-(2^31 - 1) (M-802) */
    uint32_t silent_slots;    /* slots output as silence because the unit is missing, disabled or timed out (M-208); tau_poly_stat_silent counts the same */
} mp3v2_unit_cnt_t;

/* One granule through the unit. sub0 / sub1: the 18 x 32 subband samples of channel 0 / 1 (Q5.27, [slot][subband], the IMDCT's output); sub1 is not read
 * when nch == 1. work: 64 int32 (the state's work region: one slot's words, channel 0 then 1). pcm: 576 x nch int16, written in full: stereo interleaved
 * L0 R0 L1 R1 ..., mono one value per sample (M-202). Returns MP3V2_F_UNIT_SILENT and/or MP3V2_F_SATURATED (mp3v2_api.h) for the frame's flags. */
uint32_t mp3v2_unit_granule(const int32_t *sub0, const int32_t *sub1, int nch, int32_t *work, int16_t *pcm, mp3v2_unit_cnt_t *cnt);

/* The unit self-test (M-209; ABI section 9): clear, 16 slots of the fixed LCG stimulus, the last slot's 64 PCM values against the constant table, clear again.
 * Returns 1 when the unit is enabled and passed. A mismatch counts tau_poly_stat_mismatch and disables the unit for the session (then every slot is counted
 * silence); a timeout is handled by poly_hw.c (counted, disabled). Costs 16 slots of unit time (about 1.1 ms) plus two clears. */
int mp3v2_unit_selftest(void);

#endif /* FW2_DECODE_MP3V2_UNIT_GLUE_H */
