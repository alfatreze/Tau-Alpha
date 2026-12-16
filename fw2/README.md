# fw2: Player 2 firmware

The firmware of the Tau player: it boots on the Pocket and is what ships. Specification: `docs/specs/reference/PLAYER_V2_SPEC.md` (module layout: its section 4).

## Build

```
bash fw2/build.sh DIAG=0 PACKS=1      # the normal build
bash fw2/build.sh DIAG=1 PACKS=1      # the Diagnostic Build (DIAG=1 is the default)
```

Options are `NAME=value` arguments or environment variables; anything else is an error. `PACKS=1` turns on loadable meters (the meter bin and its packs);
`FLAC=0` and `LPC=0` leave out FLAC or its LPC unit; `TAU_BUILD_OUT=<dir>` writes somewhere other than `work/diagnostics`; `RISCV_TOOLCHAIN_BIN` names the
toolchain (else `tools/toolchain.py` finds it). Output: `<out>/player2/tau.rom` and `tau-cold.bin`.

One link makes two images. `tau.rom` is the hot code in on-chip RAM (decoders, the audio refill, drawing primitives). `tau-cold.bin` is the cold image:
`platform/link.ld` places the cold objects (UI, diagnostics, art, library, settings) by file name in PSRAM, loaded at boot from data slot 6 and run through
the instruction alias. `tools/pack_cold.py` stamps the layout id into the ROM, so an image built for another ROM is refused (`stream/cold.c`).

## Modules

| Folder | What it holds |
|---|---|
| `app/` | `main_player.c`: start-up and the main loop; the only module that may include every other one |
| `platform/` | start-up assembly, the register map (`mmio.h`), timers, the link script, a minimal libc |
| `stream/` | data slots, the cold-image loader, the library, assets, the pack file, the skip list |
| `decode/` | Mera, the MP3 decoder (`decode/mp3v2/`), the FLAC unit, and the drivers of the hardware window and LPC units |
| `transport/` | playback: MP3 play, the browser, the player state |
| `aout/` | the audio output ring, rate handling, the Halcyon equaliser |
| `gfx/` | drawing primitives over the Talos engine, fonts, icons, scrolling |
| `ui/` | the views (Now Playing, library, Settings, meter list, help), the meters and their pack wrappers, themes |
| `art/` | cover art, meter presets read from files |
| `settings/` | the saved settings |
| `diagnostics/` | Info, Check, Report and About pages, the counter table, probes; a leaf that nothing else includes |
| `cores/` | pure logic shared by everything above (see below) |
| `generated/` | written by `tools/gen_*` and `tools/player2/gen_*`; never edited by hand |

**Dependency rule.** `tools/check_deps.py` (tested by `sim/test_check_deps.py`) enforces the allowed-include table of spec section 4: `app` may include
everything and nothing includes `app`; `cores` and `platform` include only `cores`; `diagnostics` is a leaf. A meter (`ui/meter_<key>.c`) may include only
gfx, cores, generated tables, `meter.h`, `meter_grid.h`, `theme.h` and the register map, so the same source builds the firmware, its pack and its WebAssembly
twin (`tools/meters/preview/wasm/build_wasm.py`).

The meter host is one translation unit, `ui/meters.c`, made of parts that `ui/meters_internal.h` describes: `meters_registry.c` (the meter table and
the rows the list walks), `meters_presets.c` (presets, METR, the tuning pool), `meters_select.c` (the saved selection and the commit rule),
`meters_tick.c` (the picture's inputs, the tick and its budget), and the backend: `meters_packs.c` (PACKS=1: the meter bin, the window loader, the
watchdog strikes) or `meters_builtin.c` (PACKS=0: Winamp Bars alone). One unit keeps the compiler's view of the whole module, so the PACKS=0 build
folds to constants and the hot and cold images keep their size.

## Pure cores and host tests

`cores/*_core.h` are header-only, pure C: no registers and no player state of their own; the caller passes the state in. Each has a host test in `sim/` that
compiles it with the host compiler and checks it against an independent model and a set of mutants (for example `cores/timeline_core.h` with
`sim/test_p2_timeline.py`, `cores/about_core.h` with `sim/test_p2_about.py`). `make test-host` runs them all; none needs a Pocket.
The mutants are not in the sources: each lives in `sim/mutants/<source>.mut` as an exact find/replace edit, and `sim/mutate.py` builds a test's
mutant from a scratch copy of the tree; `sim/test_mutants_integrity.py` fails if a find text no longer occurs exactly once in its source.

This is the whole firmware tree: the cores the old player left in `fw/` (assets, cold image, Halcyon, ReplayGain, volume, tempo/WSOLA, the report record and
pixel grid, key repeat, themes) now live in `cores/`, the window unit and LPC drivers in `decode/`, the Halcyon loader in `aout/`, and nothing includes a header
outside `fw2/` (`tools/check_deps.py` fails it). What was left of the old player is in `archive/fw-old-player/` (B-1312).

## Diagnostic-only code

What only the Diagnostic Build carries is registered in `diag_features.json`: the sources left out at `DIAG=0`, the Settings rows hidden, and the counter rows
inside `#if P2_DIAG`. New diagnostic-only code goes there, never behind a bare `#if`; `sim/test_p2_diag_split.py` checks the register against the build
(rule 5 of `docs/project/PROJECT_RULES.md`, details in `docs/specs/features/build-release/DIAG_FEATURES.md`). A second, smaller register,
`diag_macros.json`, generates the `TAU_DX_`/`TAU_FX_` default macros in `generated/diag_features.h` (`tools/gen_diag_features.py`); its one entry is the
Layered Wave experimental group, which Player 2 turns on in `ui/meter_layered_wave.c`.

## Keys (Now Playing)

| Key | Action |
|---|---|
| A | Play / pause (starts the track when stopped) |
| B | Restart the current track |
| Left / Right tap | Previous / next track |
| Left / Right hold | Seek back / forward: 5 s, then 10 s, then 30 s a step |
| Select + Left / Right | Seek 1 s |
| Up / Down | Volume, 3 steps, hold repeats |
| Select tap | Library (back a level inside it) |
| Start tap | Settings (closes Settings or the library) |
| Select + L | Repeat off / all / one |
| X | Next meter (shuffle is in Settings > Playback) |
| Y | Halcyon EQ preset: next, after the last OFF |
| L / R shoulders | Accent colour previous / next (the 19 Pocket colours; tempo is in Settings > Playback) |
| Select + Up / Down | Previous / next album |
| Select + Y | Fullscreen meter (again to leave) |
| Select + X | Next preset of the current meter (saved per meter) |
| Select + B | Info page |
| Select + Start | Pixel-grid report (any of A/B/X/Y/Up/Down returns) |

Select and Start act on release, and not at all if another key was pressed while they were down.
