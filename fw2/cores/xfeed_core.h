// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* fw2/cores/xfeed_core.h -- the headphone crossfeed's bits in R_AUDIO_CFG (src/fpga/core/tau_soc.v): bit 4 read = built in, bits 3:2 the preset (0 off, 1 light,
 * 2 medium, 3 strong), bit 7 on a write = load the preset, bit 0 = the 16-bit I2S slot (every write sets it). Pure, host-tested (sim/test_p2_xfeed.py). */
#ifndef XFEED_CORE_H
#define XFEED_CORE_H
#include <stdint.h>
#define XF_MODES 4u
static inline int xf_present(uint32_t cfg) { return (cfg >> 4) & 1u; }
static inline uint32_t xf_mode(uint32_t cfg) { return (cfg >> 2) & 3u; }
static inline uint32_t xf_word(uint32_t mode, uint32_t cfg) { return 0x80u | ((mode < XF_MODES ? mode : 0u) << 2) | (cfg & 1u); }   /* the slot bit is kept */
#endif
