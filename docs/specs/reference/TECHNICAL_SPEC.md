# Tau technical specification

The systems inside the Tau core as built on `main` after v0.7.5: the release bitstream (`tools/release_075_qsf_append.txt`)
and Player 2 (`fw2/`). A map with the key numbers; each section names the source it was checked against (B-1316). Design
history and evidence are in [AUDIT_TRAIL.md](../../project/AUDIT_TRAIL.md); the firmware's own specification is
[PLAYER_V2_SPEC.md](PLAYER_V2_SPEC.md).

Contents: [1 Overview](#1-overview) · [2 FPGA design](#2-fpga-design) · [3 Memory map](#3-memory-map) ·
[4 Audio path](#4-audio-path) · [5 Video and Talos](#5-video-and-the-draw-engine-talos) · [6 Firmware](#6-firmware) ·
[7 Files and data slots](#7-files-and-data-slots) · [8 Budgets](#8-budgets) · [9 Verification](#9-verification)

## 1. Overview

The Pocket has no audio decoder chip, so the FPGA hosts a soft CPU that decodes MP3 and FLAC in software, helped by
hardware units for the heavy inner loops, with the audio output, equaliser, meter measurements and a 2D draw engine
built as hardware around it. Files arrive from the SD card through the Analogue framework (APF) bridge.

```text
 SD card --APF bridge--> compressed ring (24 KB, main RAM) --> VexRiscv RV32IM, 66.667 MHz
                                                                 |  MP3 (Mera + window unit), FLAC (+ LPC unit)
                                                                 v
             PCM FIFO / PCM ring --> resampler (to 48 kHz) --> gain --> Halcyon EQ --> I2S --> Pocket audio
                                                                 |
             draw commands --> Talos (tau_talos.sv) --> SDRAM framebuffers --> scanout (tau_scanout.sv) --> video
             PSRAM: cold code and data, library, covers, rings          spectrum bank, wave meter, audio statistics
```

## 2. FPGA design

- **Device:** Cyclone V `5CEBA4F23C8` (`src/fpga/ap_core.qsf`). Top `src/fpga/core/core_top.v`; SoC `tau_soc.v`.
- **CPU:** VexRiscv (`src/fpga/rtl/VexRiscv_Full.v`, SpinalHDL 1.9.4), RV32IM, no FPU; the firmware is built
  `-march=rv32im`. Cached RAM, uncached MMIO (by address bit 31).
- **Clocks** (`src/fpga/core/mf_pllbase/mf_pllbase_0002.v`, `mf_pllbase_mclk.v`):

| Clock | Frequency | Used for |
|---|---|---|
| `clk_sys` | 66.667 MHz (`TAU_CLK66`; 60 MHz without it) | CPU, MMIO, audio units |
| `clk_sdram` | 100 MHz | SDRAM controller, Talos |
| video | 12 MHz, plus a 90-degree copy for the APF pixel clock | 400 x 360 active, 500 x 400 total, exactly 60 Hz |
| I2S MCLK | 12.288 MHz (own PLL) | SCLK 3.072 MHz, LRCK 48 kHz |

- **Release macros** (`tools/release_075_qsf_append.txt`, the bundle every release refit must use):
  `TAU_RAM_192K`, `TAU_CLK66`, `TAU_PSRAM_WINDOW`, `TAU_PSRAM_IFETCH`, `TAU_BLIT`, `TAU_BLIT_BLEND`, `TAU_DBUF`,
  `TAU_VBLANK`, `TAU_BEAM`, `TAU_SPEC`, `TAU_WAVE`, `TAU_POLY`, `TAU_LPC`, `TAU_CYMO_RESAMP`, `TAU_PCM_RING`,
  `TAU_GAIN`, `TAU_GAIN_BOOST`, `TAU_HALCYON`, `TAU_WIDE_EQ`, `TAU_AUDIO16`, `TAU_FONT_RAM`, `TAU_STATS`, `TAU_SAVE`
  and others listed in the file.
- **Version interlock:** `tau_soc.v` publishes `CORE_VERSION` (`0x4D50331B`, "MP3" rev 27, for this macro set) in
  `R_VERSION`; the firmware's `P2_CORE_VERSION` (`fw2/platform/platform.h`) must equal it, and the ROM carries a
  `TAUFWPAIR:` marker that `tools/check_fw_bitstream_pair.py` checks before packaging or installing. Later additions
  (`TAU_STATS`, `TAU_SAVE` and others) do not change the version; the firmware probes them at run time.

## 3. Memory map

CPU addresses (`fw2/platform/link.ld`, `fw2/platform/mmio.h`, `tau_soc.v`; register table:
[MMIO_ALLOCATION.md](MMIO_ALLOCATION.md)):

| Range | What |
|---|---|
| `0x0000_0000`, 192 KB | On-chip RAM: hot code and data, heap, 4 KB tag zone, 24 KB compressed ring, 5 KB stack (top down) |
| `0x8000_0000` | MMIO registers (128 word slots) |
| `0xA400_0000` .. `0xA5FF_FFFF` | PSRAM window, 32 MiB, uncached: library, covers, PCM and tempo rings, meter state |
| `0xA480_0000`, 1 MiB | Cold read-only data, loaded at boot from `tau-cold.bin` |
| `0x2480_0000`, 1 MiB | Cold code, the instruction alias of the same PSRAM (offset = address - `0x2400_0000`) |
| `0x3000_0000`, 8 KB | Save RAM (`tau_save_ram.sv`), the bridge target of data slot 11 |

SDRAM is not mapped for the CPU: it holds the framebuffers and is reached through Talos and a small mailbox (`R_SDR_*`).

## 4. Audio path

- **PCM FIFO** (`pcm_fifo.v`, 2,048 words) and the **PCM ring** reader (`tau_pcm_ring.sv`, PSRAM), drained at the
  track's rate (`R_PCM_RATE`).
- **Cymo resampler** (`tau_cymo_resamp.sv`, `tau_cymo_feed.sv`): carries the track rate (for example 44.1 kHz) to the
  48 kHz output.
- **Gain stage** (`tau_gain_stage.sv`): volume and ReplayGain, Q15.
- **Halcyon EQ** (`tau_halcyon.sv`): 17 biquad stages per channel (10 correction, 6 tone, 1 infrasonic), Q2.22
  coefficients in a shadow bank swapped on commit, one multiplier. Design: [CYMO_HALCYON_SPEC.md](../features/audio/CYMO_HALCYON_SPEC.md).
- **I2S** (`sound_i2s.v`): 48 kHz, 32 clocks per channel; a run-time switch for a 16-bit slot.
- **Measurement units:** `tau_spec_bank.sv` (16 bands, means every 1,024 samples), `tau_wave_meter.sv` (peaks and a
  256-column min/max scope), `tau_audio_stats.sv` (sums of L·L, R·R, L·R).
- **Decode units:** `tau_mp3_poly.sv` (the MP3 synthesis window, bit-exact with the reference; the CPU still runs the
  DCT) and `tau_flac_lpc.sv` (FLAC LPC prediction, order 1 to 32).
- Also: `tau_wdog.sv` (the meter-pack watchdog), `tau_rtc_cdc.sv` (wall clock), `tau_sdr_stat_win.sv` (SDRAM port
  statistics).

## 5. Video and the draw engine (Talos)

- **Picture:** 400 x 360 RGB565 at 60 Hz, a 4x integer scale of the Pocket's 1600 x 1440 panel. Two pixels per 32-bit
  SDRAM word, 512 words per row; columns 400 to 511 and rows from 360 up are off-screen stash shared by both buffers
  (`fw2/gfx/gfx.h`).
- **Talos** (`src/fpga/core/tau_talos.sv`; glue `tau_gfx.sv`, scanout `tau_scanout.sv`): commands are pushed through
  `R_FB_GO` into a 256-entry FIFO (`clk_sys` to `clk_sdram`; a push when full is dropped and counted). Opcodes: 0 RUN,
  1 RECT, 2 CHAR, 3 COPY, 4 BLIT, 5 BAR, 6 SBLIT (scaled), 7 CBLIT (palette, 256-entry CLUT), 8 RRECT, 9 FENCE.
  Reference: [TALOS.md](TALOS.md), [TALOS_SCANOUT_CONTRACT.md](TALOS_SCANOUT_CONTRACT.md).
- **Double buffering** (`TAU_DBUF`): `R_DBUF_CPU` picks the buffer RECT, CHAR and COPY draw into; `R_DBUF_DISP` requests
  a flip at the next vertical blank. BLIT-family opcodes address through their own base fields.
- **Helios**, the firmware layer that decides when and where to draw: [HELIOS.md](HELIOS.md).

## 6. Firmware

Player 2, `fw2/` ([fw2/README.md](../../../fw2/README.md), [PLAYER_V2_SPEC.md](PLAYER_V2_SPEC.md)). Built by
`fw2/build.sh` (`DIAG=0` normal, `DIAG=1` Diagnostic Build, `PACKS=1` loadable meters).

- **Hot and cold.** One link makes `tau.rom` (on-chip RAM: decoders, audio refill, drawing primitives) and
  `tau-cold.bin` (UI, library, art, settings, diagnostics), placed by object name in `link.ld`. The cold image is loaded
  into PSRAM at boot (data slot 6) and executed through the instruction alias; `tools/pack_cold.py` binds it to its ROM
  and a mismatched image is refused.
- **Modules.** `app/` (start-up and main loop), `platform/`, `stream/` (slots, library, assets, packs), `decode/`,
  `transport/` (playback, browser), `aout/` (output ring, rate, Halcyon), `gfx/`, `ui/` (views, meters, themes),
  `art/`, `settings/`, `diagnostics/`, `cores/` (pure logic, host-tested). `tools/check_deps.py` enforces the include rules.
- **Decoders.** MP3: **Mera** (`fw2/decode/mp3v2/`), the only MP3 decoder: MPEG-1, 2 and 2.5 Layer III, with the
  window stage in `tau_mp3_poly.sv`. FLAC: `fw2/decode/flac2_unit.c` and `fw2/cores/flac2_*.h`, up to 48 kHz, 24-bit,
  stereo, with the LPC unit; output rounded to 16 bits. No JPEG decoder: covers are pre-scaled `TIM1` files.
- **Tempo:** PITCH (resampled speed) and STRETCH (fixed-point WSOLA, `cores/wsola_core.h`), MP3 only.
- **Meters.** Winamp Bars is built in; the other meters are packs loaded one at a time into a 64 KiB window from
  `tau-packs.bin` or the user's `tau-meters.bin` (up to 64), each run under a cycle budget and the hardware watchdog
  (`cores/pack_strike_core.h`). Every meter source also builds to a WebAssembly twin. Specs:
  [METER_PACKS_PLAYER2.md](../features/meters/METER_PACKS_PLAYER2.md), [EXTERNAL_METERS_SPEC.md](../features/meters/EXTERNAL_METERS_SPEC.md).
- **Settings.** 16 persist variables in `interact.json` (the Pocket's limit), saved by the Pocket at Quit: volume,
  repeat, ReplayGain, EQ preset, colour, theme, mode, font, meter and preset, two tuning slots, last played. Per-meter
  settings go to `tau-meter-settings.bin` (8 KB save RAM, two CRC-checked generations). Layout:
  [PERSISTENCE_LAYOUT.md](PERSISTENCE_LAYOUT.md), [METER_SAVE_FILE_SPEC.md](../features/meters/METER_SAVE_FILE_SPEC.md).
- **Diagnostics.** Code that only the Diagnostic Build carries is registered in `fw2/diag_features.json`
  ([DIAG_FEATURES.md](../features/build-release/DIAG_FEATURES.md)); what users see is in
  [DIAGNOSTICS.md](../../guide/DIAGNOSTICS.md).

## 7. Files and data slots

| Slot | File | Where | Format |
|---|---|---|---|
| 1 | `tau.rom` | core folder | firmware |
| 2 | the track (`.mp3`, `.flac`) | `common/` | |
| 4 | `tau-loading.bin` | core folder | splash |
| 5 | `tau-library.tdb` | `common/` | [MEDIA_LIBRARY_0.4_SPEC.md](../features/library/MEDIA_LIBRARY_0.4_SPEC.md) |
| 6 | `tau-cold.bin` | core folder | cold image |
| 7 | `tau-art/*.timg` (opened by name) | `common/` | [IMAGE_FORMATS.md](IMAGE_FORMATS.md) |
| 8 | `tau-assets.bin` (optional) | `common/` | [THEME_FILE_FORMAT.md](THEME_FILE_FORMAT.md) |
| 9 | `tau-packs.bin` | core folder | [TAU_PACKS_FORMAT.md](TAU_PACKS_FORMAT.md) |
| 10 | `tau-meters.bin` (optional, the user's) | `common/` | [EXTERNAL_METERS_SPEC.md](../features/meters/EXTERNAL_METERS_SPEC.md) |
| 11 | `tau-meter-settings.bin` (8,192 bytes, nonvolatile) | `Saves/` | [METER_SAVE_FILE_SPEC.md](../features/meters/METER_SAVE_FILE_SPEC.md) |

Source: `tools/tau_data_slots.py`. "Core folder" is `Assets/tau/<core id>/`, `common/` is `Assets/tau/common/`. The
Report is a pixel grid (`tools/tpg.py`) of the counter record, decoded by `tools/decode_tau_suite.py --grid`.

## 8. Budgets

| Resource | Figure | Source |
|---|---|---|
| Main RAM | 192 KB; stack 5 KB, ring 24 KB, tag zone 4 KB | `fw2/platform/link.ld` |
| Free heap | 18,112 B normal build, 15,168 B Diagnostic Build (a ratchet, only raised) | `tools/heap_gap_baseline.json`, `tools/check_heap_gap.py` |
| Heap floor | 1,024 B, asserted by the link | `link.ld` `_min_free` |
| Worst measured stack | 1,672 B | B-230 |
| Cold image | 1 MiB region in PSRAM | `link.ld` |
| Talos FIFO | 255 usable commands | `tau_talos.sv` |

FPGA resource use (M10K, DSP, timing) is in each fit's report (`apdt quartus-report`), not repeated here.

## 9. Verification

- **Host tests:** `make test-host` (Python and C harnesses over the pure cores, the firmware's real sources, golden frames
  and the WebAssembly twins); `make test-host-fast` runs them in parallel. Mutants live in `sim/mutants/` and are applied
  by `sim/mutate.py`; `sim/test_mutants_integrity.py` keeps them valid.
- **RTL tests:** `make test-rtl` (Icarus testbenches for each block, with `-mutation` variants that must fail).
- **Fits:** with `apdt` and the release bundle (`--qsf-append tools/release_075_qsf_append.txt --seed N`); a timing claim
  needs two seeds with every corner positive ([PROJECT_RULES.md](../../project/PROJECT_RULES.md), rule 3).
- **Fail-safes:** every optional hardware unit is probed at start; the firmware falls back when it is missing.
- **Evidence:** every hardware result is logged in [AUDIT_TRAIL.md](../../project/AUDIT_TRAIL.md) with its label.
