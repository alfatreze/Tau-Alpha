// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 cover art (spec section 11): the album's pre-converted TIM1 cover (tau-art/cover_128.pal256.timg, written by Tau Omega / tools/sync_media.py) is read through data slot 7,
 * its 256-colour palette goes into the draw engine's palette, its index bytes are streamed into an off-screen plane through the SDRAM mailbox, and one palette blit (OP_CBLIT) draws it.
 * Blocking (about 100 to 200 ms with a 16 KB cover): the caller quiesces the media stream first and calls it only while the governor is NORMAL. A cover is optional; any failure is a code. */
#ifndef P2_ART_H
#define P2_ART_H
#include <stdint.h>
#include "../cores/timg_core.h"
struct ar_s;
void art_tint(const struct ar_s *ramp);           /* the shades the next art_load draws in (cores/artrecolor_core.h); 0 = as the cover was made */
#define ART_SLOT 7u
int  art_load(const char *path);                  /* TIMG_OK or a TIMG_E_* code; nothing is drawn on an error */
void art_draw(uint32_t dx, uint32_t dy);          /* the loaded cover at (dx,dy), centred in a 128 x 128 box */
/* Now Playing cover: rounded corners (radius ART_R, one blended pixel at the edge) and a fade from the old cover to the new one, cover box only (the meter keeps running).
 * s: the box's side, 128, or in the docked layouts 192 (1.5 x) or 256 (2 x), the engine's own nearest scaling; the radius grows with it.
 *   art_stage    the loaded cover, in an s x s box over `fill`, with the corners cut to `bg`, into the stash (rows 400..527, columns 136..263; larger: columns 640..895 of rows 400..655). 1 = staged; 0 = no blend in this bitstream (draw it directly).
 *   art_fade_step  move the cover box on screen toward the staged picture by a/256 (a >= 256: an exact copy, which ends the fade).
 *   art_round    cut the corners of an s x s box already on the screen (a placeholder, or a cover drawn directly). */
#define ART_R 24u
int  art_stage(uint32_t s, uint16_t fill, uint16_t bg);
void art_fade_step(uint32_t dx, uint32_t dy, uint32_t a);
void art_round(uint32_t dx, uint32_t dy, uint32_t s, uint16_t bg);
/* A tiny copy of the loaded cover for the library, made while the cover loads: each pixel the average of 3 x 3. art_key: the caller's name for the cover it holds (0 = none, or a load failed). */
#define ART_TINY 42u
extern uint32_t art_key;
void art_key_set(uint32_t k);
void art_tiny_draw(uint32_t dx, uint32_t dy);
extern uint32_t art_probe_raw;                      /* what the probe read back (diagnostics) */
extern uint32_t art_loaded, art_failed, art_last_err, art_ms, art_probe_state, art_clut_start;
#endif
