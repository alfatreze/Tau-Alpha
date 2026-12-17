# Helios: when and where the UI draws

Helios is the firmware layer of Player 2 that decides when a part of the screen is redrawn and into which framebuffer,
so that the picture does not tear. It sits on [Talos](TALOS.md), the draw engine. Checked against `fw2/` in B-1316.

| Part | Where |
|---|---|
| The rules (pure, host-tested) | `fw2/cores/helios_core.h`, `sim/test_p2_helios.py` |
| The hardware side | `fw2/ui/helios.c`, `fw2/ui/helios.h` |
| Regions of each view | `fw2/ui/regions.h`, `fw2/ui/views.c` |
| Double buffering | `fw2/gfx/gfx.c` (`gfx_frame_*`, `gfx_compose_*`, crossfade), RTL test `make test-rtl-helios-dbuf` |
| Composed meters | `fw2/ui/meters_tick.c`, `sim/test_p2_chladni_dbuf.py` |

## The problem

Scanout reads each row from SDRAM one line before it is shown and moves down one row about every 41.7 us. If the CPU
redraws rows while the beam is inside them, one frame shows half the old picture and half the new one. The vertical
blanking interval (about 1.7 ms) is far shorter than a full repaint (tens of ms), so waiting for blanking alone is not
enough.

## Beam-aware drawing

The bitstream publishes the beam's line counter (`R_SCAN`, MMIO `0xE8`: bit 9 present, bits 8:0 the line;
`TAU_BEAM`). `hl_rows_safe()` lets a span of rows be drawn when:

1. the beam is in vertical blanking, or
2. the beam has already passed (or prefetched) the span, so the new picture shows from the next frame, or
3. the span is ahead of the beam by the prefetch line plus a margin of 3 lines (Talos writes about 8x faster than the
   beam moves).

Without a beam counter every span counts as safe. The constants (`HL_VOFF` 4, `HL_VACT` 360) must match the scanout
timing in `tau_scanout.sv` (the fill request runs at line counter minus 4; 360 active rows). The comment in
`helios_core.h` still names the old `mp3_fb.sv`.

## Dirty regions

Each view registers up to 16 regions: a redraw function and the rows it paints (`hl_add`). Anything that changes what a
region shows marks it dirty. One `helios_flush()` per main-loop pass draws the dirty regions:

- If a dirty region is **whole-screen** (no row extent, for example opening a menu), the pass draws every dirty region into
  the **idle buffer** and flips it in at the next vertical blank (`gfx_frame_begin` / `gfx_frame_end`), so a full repaint
  is never seen half done.
- Otherwise each dirty region is drawn straight onto the shown buffer **if its rows are beam-safe**; the rest stay dirty
  for the next pass.
- Without a second buffer (or while a flip is pending) the beam-aware path is used for everything.

Regions in use (`views.c`): Now Playing (head, meter, foot), the library list, the Settings menu, Info, the Halcyon page,
the fullscreen meter (figure and foot), Configure (preview and list), Check, Controls, Help and About.
`hl_wrap()` is also the one wrap rule every list uses.

## Double buffering (H2)

Two framebuffers in SDRAM (`TAU_DBUF`). `R_DBUF_CPU` (`0x118`) picks the buffer that RECT, CHAR and COPY draw into;
`R_DBUF_DISP` (`0x11C`) requests a flip at the next vertical blank and reports the shown buffer and a pending flip. The
stash rows above the picture are shared by both buffers; the BLIT-family opcodes use their own base addresses. The flip
waits at most 100 ms. The firmware adds:

- **Compose:** `gfx_compose_begin(box)` copies a box of the shown picture into the idle buffer, the meter draws there, and
  `gfx_compose_present(box)` copies the finished box onto the shown buffer.
- **Crossfade:** `gfx_hold_next` keeps the next frame in the idle buffer and `gfx_xfade_step` blends the shown buffer
  towards it (alpha blend, `TAU_BLIT_BLEND`).

## Meters

A meter's tick runs from `meters_tick.c`. Its manifest (`meters/<key>/meter.json`, `p2.compose`) says whether it is
composed: **Chladni** always, **Layered Wave** in views 0 and 1, **Waterfall** in mode 0; the others draw straight onto
the shown buffer. For those, the counters `METER DIRECT` and `METER EXPOSED` (Info and the Report) count the ticks drawn
directly and those that began with the beam inside the meter's rows; `METER COMPOSE` is the cost of the last compose copy.

## Not done

- Most regions are redrawn whole when dirty; there is no finer-grained damage tracking, by design (no CPU to spare for a
  diff pass).
- No interrupts or second thread for the UI: the main loop is cooperative, and audio refill keeps priority.

## See also

[TALOS.md](TALOS.md) (the engine) · [TALOS_SCANOUT_CONTRACT.md](TALOS_SCANOUT_CONTRACT.md) ·
[MMIO_ALLOCATION.md](MMIO_ALLOCATION.md) (`SCAN`, `DBUF_CPU`, `DBUF_DISP`) · [PLAYER_V2_SPEC.md](PLAYER_V2_SPEC.md) ·
[TECHNICAL_SPEC.md](TECHNICAL_SPEC.md)
