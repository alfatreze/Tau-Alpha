# Docked mode with a 16:9 layout (0.9 goal 9.9): draft spec

Status: **DRAFT, not built.** 2026-12-20. Scope: `RELEASE_0_9_SCOPE.md` section 3.9. RTL phase (E): shares one fit pair with crossfeed (`../audio/CROSSFEED_SPEC.md`); needs the layout tables from the themes rework (`../settings-ui/THEME_ACCENT_UNIFIED_SPEC.md`). Defaults below are taken without owner input (D-R02 item 5).

## 1. Stages
- **Stage A (one session, cheap):** add `dock_aspect_w: 16, dock_aspect_h: 9` to the existing scaler mode in `video.json` (framework 2.0: used only when docked). Same raster, stretched by the Dock's scaler; pixels are no longer square on the TV. Needs a Dock and a display to judge. Can go in any phase.
- **Stage B (the real 16:9 layout):** a second scaler mode at a true 16:9 raster, default **640 x 360** (exact 3x to 1080p, 6x to 4K; 480 x 270 is the fallback if bandwidth fails), selected when host command 00B2 (OS Notify: Docked State) reports docked. `video.json` allows up to 8 scaler modes the core can switch at run time. The Pocket's own screen stays 400 x 360.

## 2. Design (stage B)
Scanout timing for the second raster (`src/fpga/core/tau_scanout.sv`); framebuffer size and bandwidth (640 x 360 x 16 bit is 450 KB against 281 KB today, with the double buffer: **unknown** until measured; the first step is a bandwidth and M10K/SDRAM budget measurement before any layout work); the graphics engine's screen-size constants made variable (`fw2/ui/gfx.h:7-10`); a layout table per view (`layout[docked]`: positions, sizes, row counts, art size, meter rectangle); a bridge handler for 00B2; live switching when the Pocket is docked or undocked while playing (default: yes, with a one-frame blank; if that proves unstable, switch only at the next view change). Docked adds no new features in 0.9 except what the larger canvas gives for free (bigger art, more rows, two columns in the library where a layout says so).

## 3. Work and test
Stage A: change `video.json`, package, look on a Dock (owner). Stage B: RTL scanout and framebuffer, bench of the timing generator (frame size, blanking, no tearing at the mode switch), firmware layout tables and the 00B2 handler, host tests of every layout (no text or element outside the raster; the row counts), a fit pair. **The docked proof needs a Dock and a display; JTAG cannot see the video and the Pocket's screenshots show only the handheld raster, so the proof is a photo of the TV by the owner.** Evidence label HARDWARE only after that.

## 4. Risks
Bandwidth and M10K for the larger raster; timing slack shared with crossfeed; per-view layout work touches every view (do it after the themes rework); a Dock and display availability for tests (*owner*).

## 5. Defaults taken
640 x 360; live switching; no new docked features beyond bigger art and more rows; stage A first and in any phase.
