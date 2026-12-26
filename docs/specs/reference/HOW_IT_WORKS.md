# How Tau works

A short map of the shipped core (Player 2) and where the detail lives. Rewritten 2026-12-12 from the current source and the feature documents only (cold-author rewrite, D-T32 break-away); every statement names its source. For numbers and tables see [TECHNICAL_SPEC.md](TECHNICAL_SPEC.md) and the page of each engine: [Mera](MERA.md), [Cymo](CYMO.md), [Halcyon](HALCYON.md), [Talos](TALOS.md), [Helios](HELIOS.md).

## 1. The idea

The Analogue Pocket has no audio decoder chip. Tau puts a small RISC-V computer into the FPGA, decodes music in firmware, and builds the parts that are too slow or too timing-critical for software (sample queue, output, EQ, meter measurement, screen drawing, a few decoder inner loops) as hardware around it. Files come from the SD card through the Analogue framework (APF) bridge.

```text
SD card --APF target commands--> 24 KB stream ring --> CPU (firmware: Mera MP3 / FLAC decode)
                                                         |  stage, commit, timeline
                                  PCM ring in PSRAM <----+      draw commands --> Talos --> SDRAM framebuffer --> scanout --> video
                                        |
            hardware PCM ring reader --> FIFO --> gain stage --> resampler --> Halcyon EQ --> crossfeed --> I2S
```

## 2. The SoC

`src/fpga/core/tau_soc.v` joins a VexRiscv RV32IM CPU (`src/fpga/rtl/VexRiscv_Full.v`) at 66.667 MHz (`CLK_HZ` in `fw2/platform/mmio.h`; Player 2 requires the CLK66 bitstream) with:

- **Main RAM**: 192 KB of on-chip memory for the firmware image, heap, stream ring and stack (`fw2/platform/link.ld`, `src/fpga/core/tau_main_ram.sv`).
- **MMIO** at `0x8000_0000` for every peripheral ([MMIO_ALLOCATION.md](MMIO_ALLOCATION.md)).
- **SDRAM** (CPU window and the draw engine, through the PHY and scheduler in `tau_sdram_phy*.sv`, `tau_sdram_sched_a.sv`; [SDRAM_MEMORY_ARCHITECTURE.md](../../archive/retired-components/SDRAM_MEMORY_ARCHITECTURE.md), `docs/specs/features/memory/SDRAM_CONTROLLER_CONTRACT.md`).
- **PSRAM** (CPU window and a hardware PCM ring reader; also executes the "cold" code image).
- A watchdog, a save RAM, a wall-clock RTC, statistics counters and a JTAG debug port (`tau_wdog.sv`, `tau_save_ram.sv`, `tau_rtc_cdc.sv`, `tau_audio_stats.sv`, `tau_dbg_port.sv`).

Build and fit: FPGA_BUILD.md (removed) and the `apdt` tool (rules in [PROJECT_RULES.md](../../project/PROJECT_RULES.md)).

## 3. Firmware

`fw2/` is organised by module, with the dependency rule enforced by `tools/check_deps.py`: `platform` (start-up, MMIO, linker script), `stream` (card slot driver, library, cold image, packs), `decode` (decoders and the hardware-unit drivers), `aout` (PCM ring, gain, Halcyon), `transport` (the player: queue, track change, decode loop), `ui` (views, Helios, meters), `gfx` (drawing calls, fonts, icons), `settings`, `diagnostics`, and `cores/`, the pure logic headers that are tested on the host. `fw2/app/main_player.c` runs one loop: input, transport (decode into the ring), settings, and the view on screen.

To fit the 192 KB link, only the hot code and data are resident. The UI, diagnostics, art, library and settings code live in a **cold image** (`tau-cold.bin`, data slot 6) that is loaded into PSRAM at boot and executed from there (`fw2/stream/cold.h`, `link.ld`). Diagnostic-only code is a registered build-time feature (`fw2/diag_features.json`, `fw2/build.sh DIAG=0|1`); the heap gap has a ratchet (`tools/check_heap_gap.py`).

## 4. Audio

- **Reading.** One request in flight on the APF target channel fills a 24 KB byte ring (`fw2/cores/stream_core.h`, `fw2/stream/slot.c`); stale completions are dropped by generation number.
- **Decoding.** MP3 is decoded by Mera, Tau's own decoder (`fw2/decode/mp3v2/`), with the polyphase synthesis window done by a hardware unit (`tau_mp3_poly.sv`, driver `fw2/decode/poly_hw.c`). FLAC is Tau's own resumable decoder with an optional hardware LPC unit (`tau_flac_lpc.sv`): see [FLAC.md](../features/flac/FLAC.md). Only one codec is live at a time and they share one arena (`fw2/transport/mp3play.c`). Step sizes are bounded so the UI keeps running.
- **Timeline and gapless.** Decoded pairs are staged, committed only when a frame is valid, and recorded in a timeline of segments, from which the heard position is derived (`fw2/cores/timeline_core.h`; [features/GAPLESS_SPEC.md](../features/audio/GAPLESS_SPEC.md)).
- **Output.** The CPU writes 16-bit pairs into a ring in PSRAM; `tau_pcm_ring.sv` reads them into the audio FIFO on its own, so a firmware stall cannot underrun until the ring is empty. After the FIFO: a hardware gain stage (volume, fades, ReplayGain, `tau_gain_stage.sv`), the Cymo resampler for 44.1 to 48 kHz (`tau_cymo_resamp.sv`, `tau_cymo_feed.sv`), the Halcyon EQ (`tau_halcyon.sv`, [HALCYON.md](HALCYON.md)), the crossfeed for headphones (`tau_crossfeed.sv`), then I2S. The firmware side is `fw2/aout/`. Design background: [features/CYMO_AUDIO_ENGINE.md](../features/audio/CYMO_AUDIO_ENGINE.md).
- **Tempo** (MP3 only) uses a time-stretch stage in firmware (`fw2/cores/tempo_core.h`; [features/CYMO_TEMPO_INTEGRATION.md](../features/audio/CYMO_TEMPO_INTEGRATION.md)).

## 5. Drawing

The picture is 400 x 360 on the Pocket and 640 x 360 in the Dock (`tau_scanout_wide.sv`; 24 MHz pixel clock, 60 Hz). The CPU pushes small commands (fill, blit, text, colour-mapped blit and others) to **Talos** (`tau_talos.sv`, joined with the scanout by `tau_gfx.sv`), which executes them against a framebuffer in SDRAM through one memory port, and also holds the colour table and glyph memory. The firmware's drawing calls are `fw2/gfx/gfx.c`; redraws are double-buffered. **Helios** (`fw2/ui/helios.c`, `fw2/cores/helios_core.h`) tracks dirty regions and flushes them when the beam has passed, to avoid tearing. Detail: [TALOS.md](TALOS.md), [HELIOS.md](HELIOS.md), `docs/specs/features/talos/TALOS_ENGINE_V2_CONTRACT.md` (the engine's reimplementation contract).

## 6. Card, library, settings

- **Library.** Tau Omega or the Pocket Sync plugin builds an index; the core loads it into PSRAM at start (data slot 5) and answers path and size queries (`fw2/stream/library.c`; [features/MEDIA_LIBRARY_0.4_SPEC.md](../features/MEDIA_LIBRARY_0.4_SPEC.md)). Tracks are opened by path through the card slot driver.
- **Settings.** Persistent values are a register file that APF reads back and saves itself (`fw2/settings/settings.c`; SETTINGS_ARCHITECTURE.md (removed)). The core never writes settings as files for that purpose; per-meter settings use a file the Pocket creates (see the audit trail around B-1154). Settings are per core folder.
- **Themes and assets.** [THEME_FILE_FORMAT.md](../features/settings-ui/THEME_FILE_FORMAT.md), `fw2/stream/assets.c`.

## 7. Meters

Meters are drawing code the firmware runs for the Now Playing and fullscreen views, fed by hardware measurement blocks (`tau_spec_bank.sv` spectrum, `tau_wave_meter.sv` level and scope, `tau_audio_stats.sv`). The shipped meters are loadable **packs** (`.tmpk`), bundled in `tau-packs.bin` (data slot 9), checked for ABI and installed into PSRAM slots at start; a pack that hangs is cut off by a watchdog (`fw2/stream/packfile.c`, `fw2/cores/meter_pack_core.h`, `fw2/cores/pack_strike_core.h`). Each meter also has a WebAssembly build of its source for the lab and Tau Omega. Sources: [features/meters/METER_PACKS_PLAYER2.md](../features/meters/METER_PACKS_PLAYER2.md), [features/meters/METER_MODULE_SPEC.md](../features/meters/METER_MODULE_SPEC.md), [../sdk/README.md](../../../sdk/README.md), `meters/`.

## 8. Where to go next

[DOC_MAP.md](../../DOC_MAP.md) says what to read by topic; [CURRENT_STATUS.md](../../project/CURRENT_STATUS.md) says what is true now; [tests/QA_PLAN.md](../../guide/QA_PLAN.md) says how it is tested.

Not re-checked while writing this page (**unverified**): exact current MMIO map, the RAM split between ring, arena and heap, and whether `fw2/cores/tempo_core.h` is still the only tempo code.
