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
int ustate_present(void);                        /* the bitstream has the slot and the file was loaded */
uint32_t ustate_fav_word(uint32_t w);            /* the favorites of tracks 32w .. 32w + 31, one bit each; 0 when not available */
/* Play statistics (cores/stats_core.h). Call once per pass of the main loop: it counts listening time and writes the file when a play counts, and at a pause. */
void ustate_tick(void);
int ustate_stale(void);                          /* the tables belong to another build of the library: Tau Omega has to sync them */
uint32_t ustate_top(int recent, uint32_t n_tracks, const volatile uint16_t **ids);        /* MOST PLAYED (recent 0) or RECENT (1): how many, and their ids */
int ustate_totals(uint32_t n_tracks, uint32_t *listened_s, uint32_t *played);           /* 0 = no statistics available */
/* User playlists (cores/uplist_core.h): the copy to edit (0 = not available), and writing it to the file after an edit. */
struct ul_s;
struct ul_s *ustate_lists(void);
int ustate_lists_save(void);
/* The user themes' section, whole (cores/thememaker_core.h): the bytes read (0 = none), and writing them back. */
uint32_t ustate_themes_load(uint8_t *dst, uint32_t cap);
int ustate_themes_save(const uint8_t *src, uint32_t len);
#endif
