
# TAUᵅ — Analogue Pocket Music Player

<p align="center"><img src="docs/images/tau-alpha-0.7.5-banner.png" alt="Tau Alpha Music Player 0.7.5: a music player for the Analogue Pocket" width="100%"></p>

A music player for the Analogue Pocket. It plays MP3 and FLAC straight off the SD card, with a browsable
library, album art, tags, themes, an equalizer and a set of live meters.

Decoding runs in software on a RISC-V CPU built into the Pocket's FPGA. Since v0.5.0 the largest single cost
of MP3 decoding (the synthesis filterbank) runs in FPGA hardware instead, and since v0.6.0 the same is true
for FLAC's LPC/FIXED reconstruction; the screen is drawn by a small 2D drawing engine ("Talos") rather than
pixel by pixel from the CPU.

Current version **v0.8.0-rc.1** (a prerelease, 20 December 2026; the last stable release is v0.7.5). See [CHANGELOG.md](CHANGELOG.md).

<img width="400" height="360" alt="20261017_125518" src="https://github.com/user-attachments/assets/a31940d5-2a70-4af5-9c25-884f2e197ff2" />
<img width="400" height="360" alt="20261017_125559" src="https://github.com/user-attachments/assets/38fba9de-5f2e-4739-947a-53c656a5609f" />
<img width="400" height="360" alt="20261017_125641" src="https://github.com/user-attachments/assets/5e8ca0a3-55b1-47b3-9055-8e440df7b410" />


## Companion app

**[Tau Omega](https://github.com/alfatreze/Tau-Omega/releases)** is th desktop companion (macOS and Windows) for building and syncing the
Tau media library onto the Pocket's SD card and for managing Tau (and other openFPGA) cores and their media.
It is a separate project and repository, built as the product version of `tools/tau_library.py` and
`tools/sync_media.py`.

> [!IMPORTANT]
> Tau Omega is **REQUIRED** to be able to sync media so it builds the required library.



## What Tau does

- **MP3 and FLAC.** CBR and VBR MPEG-1 and MPEG-2 Layer III at every standard bitrate and sample rate, mono
  or stereo; FLAC up to 48 kHz, 8/16/20/24-bit. Tags and embedded album art are read from the files.
- **Media library.** Artists, Albums, Tracks and Shuffle All, built on the card by a sync tool, plus your own
  `.m3u` playlists imported as Lists. The library is required: it is the only way to play more than one file.
- **Themes.** Two built-in themes (TAU and OCEAN), each in Dark and Light, a 19-colour accent palette, and
  optional extra themes from a `tau-assets.bin` file. Theme and Dark/Light mode are remembered across a
  restart.
- **Seven meters, up to 64.** The seven that ship are Winamp Bars (the fallback), Winamp Scope, Chladni, Layered Wave,
  VU Master, Waterfall and Sound Map; add your own with the public meter SDK. Every meter has a Configure page with
  presets and keeps its own tuned settings. Level and spectrum measurement run in hardware.
- **Fast covers.** A pre-scaled cover file shows an album's art in about 90 ms instead of decoding the
  embedded JPEG (2.6 to 15.8 s).
- **Hardware decode assist.** MP3's synthesis filterbank and FLAC's LPC/FIXED reconstruction both run in the
  FPGA, bit-exact with the software decoder and with automatic fallback to it. More CPU headroom, so
  playback stays clean at speeds that used to stutter.
- **Halcyon EQ.** Eight presets and six sliders (warmth, bass, vocal, punch, sibilance, air) with a live response curve, built as hardware (17 biquad stages per channel, 24-bit coefficients, auto preamp) and loudness-matched.
- **Playback speed** 0.85x to 2.00x for MP3 (FLAC plays at 1.00x), for spoken word; the pitch rises with the speed.
- **Diagnostics.** An Info page in every build, and a separate Diagnostic Build with one-button Check
  profiles, a Meter Sweep and QR-code reports that can be decoded from a screenshot.

<br clear="right">
<img width="400" height="360" alt="20261017_125651" src="https://github.com/user-attachments/assets/a678281c-0b25-4f6f-bee8-0efecf7f0331" />
<img width="400" height="360" alt="20261017_125703" src="https://github.com/user-attachments/assets/f5c1e955-bd98-4bee-9b51-1b996dda2a5a" />


## Performance at a glance

**TBD** means the measurement is planned but no real hardware number has come back yet. The full page, with
sources and the honest limits, is [docs/specs/reference/PERFORMANCE.md](docs/specs/reference/PERFORMANCE.md).

| What we checked | In plain terms | The numbers | Roughly speaking |
|---|---|---|---|
| MP3 decoding cost of the filterbank | Share of decode time spent in the stage that moved into hardware | 22% at 1.0x, was 55-59% (B-309) | **about 2.5x smaller share** |
| Speed headroom | How fast playback can run before audio breaks up | Clean at 1.75x (was stuttering at 1.25x); clean through 2.0x in Diagnostic Build owner tests | **much more headroom** |
| Album cover appearance | Time from track load to cover on screen | about 90 ms with a `.timg` file, vs 2.6-15.8 s decoding the JPEG | **roughly 30x to 175x faster** |
| Room left for new features | Free heap on the chip's own memory (release build) | 49,712 bytes (v0.5.0); 30,528 before menus and library moved to PSRAM | **about 1.6x more than before cold code** |
| Drawing the classic bar meter | Drawing steps per frame | 36, was 72 | **50% less work per frame** |
| Music stability under the heaviest load | Does audio ever stutter with flat-out drawing for 30 s | 0 late underruns in every run so far; blit storm used 15.8% of SDRAM cycles | **no glitches found** |
| Cost of running cold code from PSRAM | Extra time for code kept off-chip | worst case about 28,800 cycles per draw, about 1.7% of one audio frame | **a small, deliberate trade** |
| New Winamp meters vs the classic bars | Draw cost, measured | Estimated 16-32 commands/frame; **measured (Meter Sweep): TBD** | **TBD** |
| Battery life with the new visuals | Whether fancy meters drain faster | **TBD** | **TBD** |
| Menu and library responsiveness | Snappiness after code moved to PSRAM | **TBD** | **TBD** |


## Install

1. Copy the `Cores`, `Platforms` and `Assets` folders onto the root of the Pocket's SD card, merging with what is there.
2. Put your `.mp3` / `.flac` files in `/Assets/tau/common/` (subfolders such as `Artist/Album` are fine). `tau.rom` must stay there.
3. Build a library: `python3 tools/sync_media.py /path/to/music --all-tau --library`. This is required -- there is no other way to browse or queue more than one file.
4. Start the core from the Pocket menu. Press **Select** for the library, **Start** for Settings.

**Updating by hand is safe for your settings.** The release zip contains no `Saves/` folder, so copying `Cores`, `Platforms` and `Assets` over the card never touches `Saves/tau/alfatreze.TAU/tau-meter-settings.bin`, where the Pocket keeps every meter's settings.

**Updating with Pocket Sync.** Its install dialog ticks only the folders that changed (`Assets/tau/` and `Cores/alfatreze.TAU/`) and leaves `Platforms/` unticked when it is the same as the one on your card. That is fine: leave it unticked. Tick `Platforms/` only if the release notes say the platform name or icon changed. Your music, library index and covers in `Assets/tau/common/` are not in the release and are not touched. If "Remove duplicate existing files" worries you, untick it for the first update and check that `Assets/tau/common/` is intact.

Full controls, playlists, settings and known limits: [docs/guide/USER_GUIDE.md](docs/guide/USER_GUIDE.md).

<br clear="right">

## Documentation

| Page | What is in it |
|---|---|
| [User guide](docs/guide/USER_GUIDE.md) | Controls, playlists, library, themes, meters, EQ, speed, FLAC, known limitations |
| [Diagnostics](docs/guide/DIAGNOSTICS.md) | The Info page, the Diagnostic Build, Check profiles, Meter Sweep, QR reports, how to send results |
| [Media and tools](docs/guide/MEDIA_AND_TOOLS.md) | Preparing media: `sync_media.py`, the library index, TIM1 covers, `tau-assets.bin`, the card installer, the Tau Omega companion app |
| [Technical specification](docs/specs/reference/TECHNICAL_SPEC.md) | FPGA design, memory map, audio path, draw engine, firmware architecture, file formats, memory budgets, verification |
| [Talos](docs/specs/reference/TALOS.md) | The 2D draw engine: opcodes, the MMIO register model, what's hardware-confirmed vs shelved, roadmap |
| [Helios](docs/specs/reference/HELIOS.md) | The UI controller built on Talos: dirty-region tracking, beam-aware drawing, double buffering, roadmap |
| [Performance](docs/specs/reference/PERFORMANCE.md) | Every measured number with its source, tradeoffs and honest limits, how we measure |
| [For core developers](docs/guide/DEVELOPERS.md) | Issues faced and fixes, useful techniques, building, testing, Quartus fits, repository map, contributing |
| [Attributions and licences](docs/legal/ATTRIBUTIONS.md) | Everything Tau builds on, what is MIT and what keeps its own licence |
| Roadmap and status (removed) | What is done and what is next |
| [How it works](docs/specs/reference/HOW_IT_WORKS.md) | The interesting parts of the build, told as a story |
| [Documentation map](docs/README.md) | Index of every document in `docs/` (specs, plans, handoffs, test scripts, issues) |

## Provenance

Tau started as a fork of an earlier Analogue Pocket MP3 player. None of that code remains in the tree: the player, the decoder (Mera), the graphics engine (Talos) and the SoC are Tau's own, under Apache-2.0. Third-party components keep their own licences (see [NOTICE.md](NOTICE.md)).
Release history in [CHANGELOG.md](CHANGELOG.md). 

See [NOTICE.md](NOTICE.md) for third-party licensing boundaries, [docs/legal/ATTRIBUTIONS.md](docs/legal/ATTRIBUTIONS.md) for the full credits, and
[PROJECT.md](PROJECT.md) for the current milestone ledger and plan.

## License

Tau is licensed under the [Apache License 2.0](LICENSE); attributions are in [NOTICE.md](NOTICE.md). Everything under
`third_party/` and the files named in NOTICE.md keep their own licences, and the Apache licence here relicenses none of
them ([Space Grotesk](third_party/font/OFL-SpaceGrotesk.txt) is SIL OFL 1.1, Tamzen has its own permissive text).
Releases up to v0.7.5 were published under the MIT licence and stay so. Details, and the rule that GPL RTL may be
studied but never copied in, are in [docs/legal/ATTRIBUTIONS.md](docs/legal/ATTRIBUTIONS.md).

## Donations
Use and abuse Tau, if you want to contribute I'd mostly love to get detailed reports on issues, improvement suggestions and feature ideas.
If you don't want to be bothered but still wan't to show your appreciation, then hit buy me a coffee to fuel my caffeine addition for all the late nights around this project.

☕️ **[Buy Alfatreze a Coffee or help out with my redbulls 😇](https://buymeacoffee.com/alfatreze)**
