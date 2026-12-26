// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
/* Player 2 minimal graphics layer (S2): rectangles and 1x text through the Talos draw engine. Owns the draw engine's command registers (spec P7). */
#ifndef P2_GFX_H
#define P2_GFX_H
#include <stdint.h>
#include "../cores/trstr_core.h"
/* The picture's width. Every horizontal position in fw2/ui is written from GFX_W (the right edge) or from the left edge, never as a number that only fits 400 columns
 * (sim/test_p2_layout.py). P2_WIDE=0: 400, a constant, so it costs nothing. P2_WIDE=1 (fw2/build.sh WIDE=1; docked 16:9, DOCKED_16_9_SPEC.md section 12; needs the
 * 1,024-word draw engine, CORE_VERSION rev 28): 400 on the Pocket, 640 in the Dock. The height is 360 in both. */
#ifndef P2_WIDE
#define P2_WIDE 0
#endif
#if P2_WIDE
extern uint16_t gfx_scr_w;
void gfx_width_set(uint32_t w);                   /* the width the next drawing is made for: 400 or 640; the caller repaints everything ... */
void gfx_width_commit(void);                      /* ... then this shows it (waits for the repaint's flip first, so the new columns are never seen unpainted) */
#define GFX_W ((uint32_t)gfx_scr_w)
#define GFX_STRIDE 1024u
#else
#define GFX_W 400u
#define GFX_STRIDE 512u
#endif
/* a meter pack's mailbox address is row * 512 + column whatever the framebuffer's own row length (the pack ABI's word: a pack built before the wide engine keeps working) */
static inline uint32_t gfx_abi_addr(uint32_t a) { return (a >> 9) * GFX_STRIDE + (a & 511u); }
#define GFX_H 360u
#define GFX_CELL_H 16u
#define RGB565(r, g, b) ((uint16_t)((((r) & 0xF8u) << 8) | (((g) & 0xFCu) << 3) | ((b) >> 3)))
void gfx_rect(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t color);
void gfx_rect_stash(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint16_t color);   /* the same without the clip to the visible frame: for the off-screen stash (rows 360.., columns 400..511) */
/* Draws the string with its full 16 px cells (foreground and background, so nothing underneath needs erasing). Stops before a cell would cross the right edge. Returns the x after the last glyph. */
uint32_t gfx_text(uint32_t x, uint32_t y, const char *s, uint16_t fg, uint16_t bg);
uint32_t gfx_text_width(const char *s);
/* Menu language. ui/lang.c sets gfx_tr (a built-in string -> its translation; anything else, a track title included, comes back as it is) and gfx/cjk.c sets gfx_wide,
 * which draws a run of the two-byte codes of characters beyond Latin-1 (a byte 0x01..0x1F, then a byte 0x80..0xFF; 16 px each) and moves *s past what it drew. Both are
 * 0 until set. gfx_text and gfx_text_width apply both; gfx_str is for code that copies or cuts a built-in string before drawing it. */
extern uint32_t (*gfx_wide)(uint32_t x, uint32_t y, const uint8_t **s, uint16_t fg, uint16_t bg);
/* Mailbox access to the framebuffer's SDRAM (two 16-bit pixels per 32-bit word) and the draw engine's palette blit. All of these are off the hot path.
 * The columns 400..511 of every row are never displayed: the cells there are scratch. */
#define GFX_CELL_X 480u
int  gfx_mb_write(uint32_t pixel_addr, uint32_t two_pixels);       /* 0 ok, -1 timeout */
int  gfx_mb_read(uint32_t pixel_addr, uint32_t *two_pixels);
/* the same, but a visible row (below 360) goes to the buffer being drawn into: a view change draws into the idle buffer and flips, so a mailbox write to buffer 0 is
 * invisible every second time */
int  gfx_mb_write_buf(uint32_t pixel_addr, uint32_t two_pixels);
void gfx_fence(void);                                                /* every queued draw command has executed (bounded wait) */
void gfx_clut_begin(uint32_t start_index);                           /* waits for the engine to drain, then points the palette at `start_index` */
void gfx_clut_put(uint16_t rgb565);                                  /* next palette entry (auto-increments) */
/* begin + n puts: the palette entries start.. (every user of the palette loads its own before its blits: icons, previews and art do) */
void gfx_clut_load(uint32_t start, const uint16_t *colors, uint32_t n);
void gfx_cblit(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);   /* indices at (sx,sy) through the palette to (dx,dy); w <= 127 */
void gfx_cblit_stash(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);   /* stash indices through the palette into the drawing buffer */
void gfx_cblit_abs(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);   /* self-tests: stash to stash, buffer 0 addresses */
void gfx_blit(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);    /* copy a block inside the buffer being drawn into; w <= 127, source and destination must not overlap */
void gfx_blit_stash(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);   /* from the shared stash rows (360 and below) into the buffer being drawn into */
void gfx_blit_to_stash(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);   /* from the buffer being drawn into to the shared stash rows (the mirror of gfx_blit_stash) */
void gfx_blit_abs(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);    /* stash to stash (self-tests): buffer 0 addresses, independent of the drawing target */
void gfx_sblit(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h, uint32_t scale);   /* copy w x h SOURCE pixels (from the stash) scaled by 1, 2 or 3 into the drawing target (the engine clamps the output at 127) */
#if P2_WIDE
/* stash to stash, buffer 0 addresses; `field` is the engine's scale: 1 = 1.5 x, 2 = 2 x, 3 = 3 x; the caller keeps the output within 127 x 127 */
void gfx_sblit_abs(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h, uint32_t field);
#endif
/* Helios H2 double buffering: which buffer is drawn into, a full redraw into the idle one flipped in at vblank, and an off-screen compose copied onto the displayed buffer. */
uint32_t gfx_cur_buf(void);
uint32_t gfx_front_buf(void);
void gfx_set_target(uint32_t buf);
int  gfx_frame_begin(void);                    /* 1 = drawing into the idle buffer; 0 = no double buffer here (draw directly) */
void gfx_frame_end(int active);                /* fence, flip, wait for the flip, draw into the displayed buffer again */
int  gfx_compose_begin(uint32_t x, uint32_t y, uint32_t w, uint32_t h);   /* 1 = drawing into the idle buffer for a compose of this box (which starts as a copy of the shown one) */
void gfx_compose_present(uint32_t x, uint32_t y, uint32_t w, uint32_t h);   /* copy the box onto the displayed buffer and draw there again */
/* Crossfade: hold_next() keeps the next frame's picture in the idle buffer (no flip); xfade_step(a) moves the shown buffer toward it by a/256 (>= 256: an exact copy); xfade_end() releases the hold. */
void gfx_hold_next(void);
void gfx_char_stash(uint32_t x, uint32_t y, uint32_t g, uint16_t fg, uint16_t bg);   /* one glyph in the off-screen stash (the font self-test) */
extern uint8_t font_adv_cur[];                  /* the advance of every glyph of the font in the engine's memory (191 entries); fw2/gfx/font.c replaces it with the font it loads */
int  gfx_held(void);
void gfx_xfade_step(uint32_t a);
void gfx_xfade_end(void);
/* Meter drawing methods (Helios level): the efficient way for a meter to do what it needs most. A meter calls these (a pack through the host table) instead of hand-rolling loops of rectangles.
 *   gfx_bar     one column of a bar meter in ONE command: h rows, the bottom `lit` rows in fg, the rest in bg (OP_BAR, lit up to 511); half the commands of two rectangles.
 *   gfx_scroll_down  the box (x, y, w, h) moves down by d rows (the top d rows are left as they were: the caller paints the new row), through the stash, in chunks the engine can take: a waterfall costs
 *               a handful of copies a step instead of a redraw. Uses the stash rows 780..979 and columns 0..399.
 *   gfx_scroll_left  the same sideways: the box moves left by d columns, the right d columns are the caller's to paint (a horizontal spectrogram).
 * The off-screen stash map (rows 360 and below, shared by both buffers): 400..527 album-art plane (columns 0..127; columns 136..263 of the same rows hold the rounded RGB
 * copy of the new cover for the Now Playing fade, 528 a 4-pixel strip of the screen colour for its corner blend), 560..587 icons, 600..721 scope background strip
 * (columns 0..111), 722..734 the Waterfall's entering-row plane (palette indices, columns 0..399), 740..771 meter previews, 780..979 scroll
 * temporary, 984..1023 Chladni plane and the probe words; columns 400..511 of every row hold the engine's own markers. CJK glyph cells (gc_slot_xy, cores/glyphpack_core.h):
 * columns 264..391 of rows 400..527 and columns 112..399 of rows 600..711. A new user of the stash adds its rows here. */
void gfx_touch_reset(void);                    /* start collecting the rows the commands write (cores/gfx_touch_core.h) */
uint32_t gfx_touch_rows(void);                 /* the visible rows written since the reset: first << 16 | one past the last; 0 when none */
extern uint32_t gfx_cmds;       /* draw-engine commands issued since boot (a free-running counter; the meter host takes differences) */
void gfx_bar(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t lit, uint16_t fg, uint16_t bg);
void gfx_scroll_down(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t d);
void gfx_scroll_left(uint32_t x, uint32_t y, uint32_t w, uint32_t h, uint32_t d);   /* the box moves left by d columns (the right d columns are left as they were: the caller paints the new column), the same way through the stash */
/* Alpha blend (OP_BLIT only): on(a), blend_blit(...) any number of times, off() (fences). */
int  gfx_blend_ready(void);
void gfx_blend_on(uint32_t a);
void gfx_blend_blit(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);
void gfx_blend_off(void);
void gfx_blend_blit_stash(uint32_t sx, uint32_t sy, uint32_t dx, uint32_t dy, uint32_t w, uint32_t h);   /* the same with the destination in the shared stash (rows 360 and below, buffer 0 addresses): the caller has turned blend on */
#endif
