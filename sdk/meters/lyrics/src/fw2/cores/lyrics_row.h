// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* What the lyrics meter asks the player for (and the host table's `lyric` entry, ABI 1.3): one screen row of the playing track's words. */
#ifndef P2_LYRICS_ROW_H
#define P2_LYRICS_ROW_H
#include <stdint.h>
#define LYR_F_CURRENT 0x10000u        /* the line being sung (timed words only) */
#define LYR_F_PLAIN   0x20000u        /* words without times: the place in them is an estimate */
/* row 0 is where the current line starts, negative rows are before it; the text is wrapped to maxw pixels. Returns its width in pixels | LYR_F_*; out[0] = 0 when the row is empty.
 * Without words for the track, row 0 is its title and row 1 the artist. */
uint32_t lyrics_row(int32_t row, uint32_t maxw, char *out, uint32_t cap);
void     lyrics_service(void);        /* main loop: reads the words of a new track when the meter has asked for them (never from inside a meter's tick: that is timed) */
#endif
