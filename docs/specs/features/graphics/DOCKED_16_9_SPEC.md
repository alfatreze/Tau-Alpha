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

## 6. Bandwidth and clock budget (B-1424, 2026-12-21; analytical, `tools/lab/docked_bandwidth_budget.py`)
Built from the simulation figures already measured (a row write costs about w + 11 controller cycles; refresh about 1 %), not a new measurement. At 100 MHz SDRAM:

| raster | pixel clock, total | scan-out share | left for drawing | worst redraw (clear + full text + one 256 x 256 image) |
|---|---|---|---|---|
| today 400 x 360 | 12 MHz, 500 x 400 | 9.5 % | 79.5 % | 5.5 ms = 42 % of the free cycles of a frame |
| **640 x 360** | **24 MHz, 800 x 500 (exactly 60.000 Hz)** | 14.7 % | 74.3 % | 8.4 ms = 68 % |
| 480 x 270 (fallback) | 12 MHz, 600 x 333 (60.06 Hz) | 8.4 % | 80.6 % | 4.9 ms = 37 % |

Reading: **the SDRAM bandwidth is not the blocker** for 640 x 360 (the scan-out grows from about 10 % to 15 %; a worst redraw fits one frame, with less margin than today). The 450 KB estimate in section 2 becomes 640 x 360 x 2 bytes = 460,800 bytes of picture, but with a stride of 1,024 words (the engine's stride is a power of two) each buffer takes 368,640 words (737 KB); two buffers fit the 64 MB SDRAM easily.
What the budget does NOT cover, and what is now the real risk: (1) the pixel clock. `mf_pllbase` shares one 600 MHz VCO between clk_sys (66.67), clk_sdram (100) and clk_vid (12), so a pixel clock is 600 / N: **24 MHz (N = 25) gives exactly 60.000 Hz at 800 x 500 total**, and the PLL has free output counters (four used of nine), but a second pixel clock and its 90-degree twin plus a glitch-free switch between them at the mode change (00B2) are new, untested clock structure; a reload-only switch would avoid the mux. (2) The line buffer grows from 2 x 512 to 2 x 640 words (11-bit address, about +2 M10K, free is about 24). (3) The scheduler's behaviour under load (the SBLIT scaled blit, whose cost the budget does not model, and the CPU), timing closure of the second raster at 24 MHz, and the engine's constants (`STRIDE`, `V_ACT`) made variable. The 480 x 270 fallback needs no new clock (12 MHz, 600 x 333, 60.06 Hz) but leaves only 20 pixels of horizontal blanking: unproven against the Dock.
Next step (needs the owner's go, it is RTL): the scanout timing generator for the second raster with its bench (frame size, blanking, no tearing at the mode switch), then the 00B2 handler and the clock choice. No Dock is needed for the bench; the docked picture itself needs one.

## 7. Second raster timing block built (B-1425)
`src/fpga/core/tau_scanout_wide.sv`: 640 x 360, 800 x 500 total, active columns hc 8..647 and lines 4..363, hsync 40 clocks starting 660 clocks after the first active pixel, vsync 4 lines, one fill request per line one line ahead (lines 0..359), the late-line counter and the painted gate as in `tau_scanout.sv`, line buffer 2 x 1,024 words (11-bit write address). Bench `sim/tb_tau_scanout_wide.v` (`make test-rtl-scanout-wide`): exactly 400,000 pixel clocks per frame (60.000 Hz at 24 MHz), 360 lines of 640 pixels, every pixel equals the pattern of its line and column, black before the first draw, 360 ordered fill requests per frame, a late engine is counted; eight mutants killed. **Not wired into the core**: still to come are the 24 MHz pixel clock (a PLL output and its 90-degree twin, `600 / 25`), the switch between the two rasters at the docked-state change (00B2), the `video.json` second mode and the engine's variable `STRIDE` / `V_ACT`.

## 8. Hardware trial of the clock options (B-1427)
The owner asked to try all clock options (section 6 risk 1) instead of choosing on paper. Order, cheapest first, each one a DEV core on the owner's Pocket and Dock, none fitted before the owner says so:
1. **Test A (built, not fitted): a fixed 24 MHz pixel clock and the 640 x 360 raster showing a test picture.** `TAU_VID24` moves the two video clock outputs of `mf_pllbase_0002.v` from 12 to 24 MHz (no new counter), `TAU_DOCKPROBE` replaces the video outputs with `tau_scanout_wide` filled by `tau_dock_probe` (border, 40-pixel grid, eight colour bars, grey ramp, 1-pixel columns/rows/checker, 4-pixel checker, colour ramps, both diagonals). Bundle `tools/dockprobe_qsf_append.txt` (the shipped sleep bundle plus the two macros), package flag `package_dev_build.py --dock-probe` (video.json with one 640 x 360 16:9 mode). It answers the question every option shares: does the Dock, the TV and the Pocket accept 640 x 360 at 24 MHz, is it sharp (the 1-pixel patterns), and is it square (the diagonals)? On the Pocket's own screen the picture appears too, scaled.
2. **Option 3 (switch on reload only)** is Test A plus a firmware or JSON choice per start: no further RTL; judged from Test A.
3. **Option 2 (24 MHz for both rasters):** the handheld 400 x 360 picture on a 24 MHz clock with wider blanking (`tau_scanout` made 800 x 500): an unproven change to the Pocket's own screen; built as a second test after Test A shows the Pocket takes 24 MHz.
4. **Option 1 (clock mux):** only if Test A and the mode-switch behaviour justify it (the clock-control primitive, its constraints and a simulation stub).
Bench: `make test-rtl-dock-probe` (the picture through the real wide scanout: 400,000 clocks per frame, no late line, 30 pixels checked at points taken from this description).

## 9. Docked flag (B-1432)
Host command 00B2 sets `R_INPUT` bit 17 (1 = in the Dock); an older bitstream reads 0. To check on the Dock: the value after starting the core already docked, since the documentation only says the command comes "as the user inserts and removes Pocket". If it does not come at start, the firmware cannot rely on this bit alone at boot.

## 10. Result on the Dock and the chosen design (B-1508, 2026-12-25)
**Test A passed on the owner's Dock and TV** (photo of TAU DEV 266): the 640 x 360 raster at 24 MHz fills the 16:9 screen, the border shows on all four sides, the 16 x 9 grid is complete with square cells, and the 1-pixel lines are separate. Undocked, the same picture shows on the Pocket's own screen, and docking again brings the TV picture back, without visible flicker (owner). Not reported: sound, how long it ran.

**Clock: option 2, one raster for both screens; the clock mux (option 1) is dropped.** The pixel clock is always 24 MHz and the frame always 800 x 500; only the number of lit columns changes (400 or 640), with the APF scaler slot. No clock is ever switched, the frame rate stays 60.000 Hz and the line timing the draw engine sees is the same in both modes. `tau_scanout_wide.sv` does it (`wide_req`): at a frame start it asks for the new slot, one frame later the width changes (bus documentation: "to take effect on the next frame"). `video.json`: slot 0 = 400 x 360 10:9, slot 1 = 640 x 360 16:9. KB-239 reports a slot switch on hardware between two other sizes (community-reported, handheld only).

**Order, each step on a Pocket before the next:**
1. **Test B (one fit):** the player as it is through the new raster on the handheld (slot 0), and the test picture at 640 when docked (slot 1), switched by the docked flag. Answers: does the Pocket's own screen take the 400 picture in the 800 x 500 frame; does the slot switch work while running; does 00B2 arrive when the core starts already docked (section 9). No layout work is at risk if one of them fails.
2. **Draw engine (built and simulated, section 12):** stride 512 to 1,024 (one SDRAM row per line), fill length 640 when wide, the sticky blit strides one bit wider, the engine's hidden columns moved past 640.
3. **Firmware:** screen size from the mode, the beam position over 500 lines (Helios paces drawing with it), the layouts of every view, meters and their packs (a pack draws in the rectangle it is given), thumbnails.
4. **Docs, tests, a fit pair, the release bundle.**

## 11. Layout step 1 and the Now Playing mock-ups (B-1509, 2026-12-25)
**One layout that knows the width.** The horizontal positions of the player's screens are written from `GFX_W` (`fw2/gfx/gfx.h`): `ui_consts.h`, `regions.h` and the fullscreen, configure, Halcyon, controls and meter list views. `P2_WIDE=0` (the default and the only build that runs) keeps `GFX_W` a constant 400: the ROM and the cold image are byte for byte what they were, normal and Diagnostic Build. `P2_WIDE=1` makes the width a variable (`gfx_scr_w`, 400 or 640) and the stride 1,024; it is a declaration only, nothing defines the variable or sets it yet, and it needs the draw engine of section 10 step 2. `sim/test_p2_layout.py` fails a new fixed 400-pixel position in `fw2/ui` or `fw2/gfx`.

**C1 is the default; the user can choose A or B in Settings > Appearance (D-M34).** So the `NP_*` positions become one table of three docked layouts plus the handheld one, picked when Now Playing is entered; the setting is saved, changes nothing on the handheld, and comes with its text in every language, Help and the guide in the same change. The cover is drawn at 192 (C1), 256 (A) or 128 (B) pixels from the same file. To build with it: a scaled copy writes at most 127 pixels a row, so the 192-pixel cover is two copies side by side, and it reads finished colours, so the palette copy goes to the stash first; the rounded corners and the fade are written for 128 pixels.

**Mock-ups for the owner's choice** (640 x 360, drawn by the real screen code in a software model of a 1,024-stride engine; only the covers are pasted in, made up):
- **A**: a 256-pixel cover on the left, text, meter, seek bar and times on the right: `img/docked_mock_a.png`. With today's 128-pixel cover files doubled: `img/docked_mock_a_old_covers.png`.
- **B**: today's layout, stretched: `img/docked_mock_b.png`.
- **C** (asked by the owner after A and B): cover and track info on the left, the meter with the seek bar and times on the right. **C1** `img/docked_mock_c1.png`: a 192-pixel cover (128 x 1.5, a scale the engine has), the format tag and three lines under it, meter 344 x 254. **C2** `img/docked_mock_c2.png`: a 256-pixel cover; the text is tight against the bottom bar, the tag moves above the meter, and an audiobook's chapter line has no place of its own. Covers enlarged from today's 128-pixel files.
- The library and the fullscreen meter at 640 with no layout work beyond the width: `img/docked_mock_library.png`, `img/docked_mock_fullscreen.png`.

Known open points: the cover files on the card hold 128 x 128 pixels, so the cover is enlarged; a sharp larger one would need a second file from the library builder (not planned); `layered_wave.inc` holds at most 400 columns; the packs and the grid's tiles were not looked at in 640.

## 12. The 1,024-word draw engine (B-1513, 2026-12-25)
Built behind one macro, `TAU_WIDE_DRAW` (needs `TAU_WIDE_RASTER`, `TAU_VID24`, `TAU_FONT_RAM`, `TAU_DBUF`; excludes the test picture of test B). Without the macro the engine works as before. Fit bundle: `tools/dockdraw_qsf_append.txt` (the crossfeed bundle plus these macros). **Simulated, and fitted with timing met (B-1514); no Pocket run yet.**

What the firmware must know (CORE_VERSION is rev 28, `4D50331C`; rev 27 firmware refuses this bitstream and the other way round):
- **Framebuffer row = 1,024 words**, exactly one SDRAM row, for the handheld picture too. Offset = y * 1024 + x, 20 bits: `R_FB_ADDR` takes 20 bits, and the source offset of COPY and the blits is `{fg[3:0], bg}`. 1,024 rows (picture and stash) end where the second buffer starts (word 1,048,576), so no base moves.
- **Command width stays 9 bits (at most 511).** Anything wider is two commands.
- **Blit strides are 11 bits** and are 1,024 after reset.
- **Picture width**, `R_DBUF_DISP` (0x11C): write bit 1 = set the width, bit 2 = its value (1 = 640 columns), bit 0 = flip as before; they are independent. Read: bit 4 = this engine, bit 3 = the frame on screen is 640 wide, bit 2 = the width asked for; bits 31, 1 and 0 as before. After reset the width is 400. The firmware, not the docked flag, changes it, so it can paint columns 400 to 639 first.
- **Columns 400 to 639 are visible when docked**: the hidden cells at columns 480 to 511 and the stash map must move to column 640 and above.

The scan-out reads 640 words a line while the wide frame is on screen and 400 otherwise; `MAX_LEN` of `tau_sdram_sched_a` rises from 512 to 640 for it (the grants stay cut at the same size, so the longest wait does not change).

Tests: `make test-rtl-gfx-draw640`, `make test-rtl-wide-regs-soc`, the 640-word cases of `sim/sdram_sched_a/run_tests.sh`, and `sim/sdram_sched_a/run_gfx_cost.sh 1 5 1` for the drawing cost and late lines on the real memory path. Results are in B-1513.

## 13. The player for the wide engine (B-1515, 2026-12-26)
`fw2/build.sh WIDE=1` (`P2_WIDE`) builds the player for bitstream rev 28; it is the default since B-1520 (`WIDE=0` still builds the 400-wide player for a rev 27 bitstream). `tools/package_dev_build.py` reads the bitstream's fit manifest and picks the matching firmware and the two scaler modes by itself. **Works on a Pocket and a Dock (TAU DEV 282 and, as the normal build with the wide meters, TAU DEV 283; owner reports, B-1517, B-1521).**
- **Handheld picture:** the same as the plain build's, pixel for pixel, in 114 pictures of a software model (every view, meter and fullscreen meter, a track change, 12 theme and mode pairs); About differs in its hardware number, as it must.
- **Docking:** the main loop reads the docked bit (`R_INPUT` bit 17). On a change the view is repainted for the new width in the idle buffer, flipped, and only then the picture width is written (`views_dock`, `gfx_width_commit`). While the screen is blanked it stays black.
- **Layouts:** `np_lays` in `fw2/ui/nowplaying.c`, one row for the handheld and one for each docked layout; `NP_*` read the row in use. The setting is Settings > Appearance > DOCKED VIEW (`np_dock_view`): SIDE BY SIDE (C1, default), BIG COVER (A), FULL WIDTH (B). Saved in word 1 bits 25-26. The screens without a library use FULL WIDTH.
- **Cover:** the rounded copy in the stash is made at 192 or 256 pixels (columns 640 to 895 of rows 400 to 655) by the scaled blit in pieces, then fades in as before.
- **Meters:** the eight shipped meters fill the docked width (608 in FULL WIDTH, 640 in fullscreen): their packs declare ABI 1.4, a minor that adds no call and only says that the pack takes a box wider than 400. A pack with a lower minor (another author's) gets at most 400 columns, centred (`MTR_BOX_MAX`, `act.wide`): its arrays may be sized for the handheld screen. Layered Wave draws cells of an even width above 400 columns, so its per-column arrays do not grow. A mailbox address of a pack stays row * 512 + column; the host translates it, so existing packs run.
- **Grids:** five columns at 640, three at 400.

- **Layered Wave in fullscreen** (handheld and docked, B-1519): the wave reaches 60% of the height; the rows outside it are only background, so a picture clears and presents the wave's rows alone.

Not done: the cost of the wider meters measured on hardware, the cost of the larger cover's fade on hardware.
