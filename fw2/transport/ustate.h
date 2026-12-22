// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* The user-state file on the Pocket (cores/ustate_file_core.h over the slot's PSRAM): favorites today; statistics and playlists later. On a bitstream without the slot, or with no file loaded,
 * every call says
 * "not available" and nothing is written. The host writes the file back at Quit or power-off. */
#ifndef P2_USTATE_H
#define P2_USTATE_H
#include <stdint.h>
void ustate_boot(void);                          /* once, after the CPU starts (the Pocket has loaded the slot by then) */
int ustate_fav(uint32_t track);                  /* 1 = a favorite; 0 = not, or not available */
int ustate_present(void);                        /* the bitstream has the slot and the file was loaded */
uint32_t ustate_fav_word(uint32_t w);            /* the favorites of tracks 32w .. 32w + 31, one bit each; 0 when not available */
int ustate_fav_toggle(uint32_t track);           /* -> the new flag (0 / 1), or -1: not available (no slot, another library build, a newer file) */
#endif
