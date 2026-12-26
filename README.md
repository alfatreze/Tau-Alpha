
# TAUᵅ — Analogue Pocket Music Player

<p align="center"><img src="docs/images/tau-alpha-0.9.0-banner.png" alt="Tau Alpha Music Player 0.9.0: a music player for the Analogue Pocket" width="100%"></p>

A music player for the Analogue Pocket. It plays MP3 and FLAC from the SD card, with a real library, album covers, favorites,
playlists you can edit on the Pocket, an equalizer, themes and live meters, on the Pocket's own screen and in 16:9 on the TV.

It is an openFPGA core: the player, its MP3 decoder and its drawing engine were written for this project, and the heavy audio and
graphics work runs in the FPGA.

Current version **v0.9.0** (26 December 2026). See [what is new](CHANGELOG.md).

<p align="center">
<img src="docs/images/player/now-playing.png" alt="Now Playing in the theme INDIGO, with the Layered Wave meter" width="400">
<img src="docs/images/player/library.png" alt="The library: now playing, favorites, playlists, recent, most played, artists, albums" width="400">
</p>

> [!IMPORTANT]
> TAU needs a library file on the card to show your music. **[Tau Omega](https://github.com/alfatreze/Tau-Omega/releases)**, the free
> companion app for macOS, Windows and Linux, copies your music and makes it. TAU 0.9 needs Tau Omega **0.6.9 or newer**.

## What it does

**Your music**
- **MP3 and FLAC.** MP3 at every standard bitrate, constant or variable, with gapless playback; FLAC up to 48 kHz and 24-bit (played
  at 16 bits).
- **Library.** Artists, albums, all tracks, shuffle all, recent and most played, for up to 16,384 tracks.
- **Playlists you can edit on the Pocket.** Make one, name it with an on-screen keyboard, add tracks or whole albums, reorder,
  remove, rename, delete. No computer needed. Playlists synced from your computer (`.m3u`) play next to them and are changed there.
- **Favorites.** Star a track with two buttons; they have their own list.
- **Up next.** Queue tracks or whole albums without losing your place in what is playing.
- **Audiobooks and mixes.** Chapters in MP3 books, FLAC cue sheets as separate tracks, and a hold-to-scrub seek that crosses any
  track in about ten seconds.
- **Sleep.** The Pocket's sleep keeps the track, the position and the queue.

**Sound**
- **Halcyon EQ.** Eight presets and six simple controls (warmth, bass, vocal, punch, sibilance, air) with a live curve.
- **Crossfeed** for headphones, in three strengths.
- **ReplayGain** by track or album, and **speed** from 0.85x to 2x for MP3, with or without a change of pitch.

**Looks**
- **On the TV.** In the Dock, TAU draws a true 16:9 picture, with three layouts for Now Playing.
- **20 themes** after the colours of the Pocket and older handhelds, each in dark and light, and an editor on the Pocket to make
  your own.
- **Eight meters:** Winamp Bars, Winamp Scope, Chladni, Layered Wave, VU Master, Waterfall, Sound Map and Lyrics. Each has presets and
  its own settings, and goes fullscreen. You can add more, or [write one](sdk/README.md) with the public SDK.
- **Lyrics** that follow the song, from the files or tags you already have.
- **13 languages** for the menus: English, Japanese, Chinese, French, German, Spanish, Italian, Portuguese, Dutch, Swedish, Danish,
  Norwegian and Finnish. The translations were made by a computer; corrections are welcome.

<p align="center">
<img src="docs/images/player/docked-side-by-side.png" alt="Docked: cover and track on the left, the meter on the right" width="640">
<br><em>In the Dock: SIDE BY SIDE, in the theme GRAPE</em>
</p>
<p align="center">
<img src="docs/images/player/themes.png" alt="The theme page" width="400">
<img src="docs/images/player/theme-classic-gb.png" alt="Now Playing in the theme CLASSIC GB, light, with the cover in its four shades" width="400">
</p>
<p align="center">
<img src="docs/images/player/meters.png" alt="The meters page" width="400">
<img src="docs/images/player/equalizer.png" alt="The Halcyon equalizer" width="400">
</p>
<p align="center"><em>These pictures are drawn by the player's own screen code on a computer, with a made-up library.</em></p>

## Install

**With Tau Omega (easiest):** put the SD card in your computer, open Tau Omega, install TAU from it, choose your music folder and sync.

**By hand:**

1. Download the **TAU** zip from [Releases](https://github.com/alfatreze/Tau-Alpha/releases) and unzip it onto the root of the SD card,
   merging with what is there.
2. Put your music on the card and make the library:
   `python3 tools/sync_media.py /path/to/music --core alfatreze.TAU --library` (from a copy of this repository;
   [details](docs/guide/MEDIA_AND_TOOLS.md)).
3. Start TAU from the Pocket's menu. **Select** opens the library, **Start** the settings. Settings > CONTROLS lists every button.

The second zip, **TAU Diagnostics**, is the same player with test pages for finding problems. You don't need it to listen.

**Updating** never touches your music, library, covers or anything TAU saved: a release has no `Saves/` or `Settings/` folder. It adds the
menu languages (`tau-lang-*.bin`), meter presets and a font licence to `Assets/tau/common/`. Coming from 0.8, pick your theme again: the
themes are new, so the old choice does not carry over.

**With Pocket Sync:** its install window may leave `Platforms/` unticked when nothing changed there; that is fine. If "Remove duplicate
existing files" worries you, untick it the first time and check that your music is still in `Assets/tau/common/`. The
[TAU Library](https://github.com/alfatreze/tau-alpha-pocket-sync) plugin can rebuild the library, covers and lyrics from inside Pocket Sync.

**Quit TAU before you take the card out:** the Pocket writes your favorites, playlists and settings when you quit or switch it off.

## Good to know

- FLAC above 48 kHz is not played, and speed changes work on MP3 only.
- Other formats (m4a, ogg, opus, wav) are not played; Tau Omega converts them.
- Covers are shown from small files that the sync makes. The Pocket does not read the picture inside a track.
- Lyrics can only show Latin letters. Song names in other alphabets are shown in Latin letters.
- The full list is in the [user guide](docs/guide/USER_GUIDE.md#known-limitations).

## Documentation

| Page | What is in it |
|---|---|
| [User guide](docs/guide/USER_GUIDE.md) | Every button, the library, favorites and playlists, themes, the TV, meters, lyrics, EQ, speed, known limitations |
| [Diagnostics](docs/guide/DIAGNOSTICS.md) | The Report, the Info page, the Check, and how to report a problem |
| [Media and tools](docs/guide/MEDIA_AND_TOOLS.md) | What is on the card, and the scripts for music, covers, lyrics, themes and meters |
| [Technical specification](docs/specs/reference/TECHNICAL_SPEC.md) | FPGA design, memory map, audio path, draw engine, firmware architecture, file formats, memory budgets, verification |
| [Talos](docs/specs/reference/TALOS.md) | The 2D draw engine: opcodes, the MMIO register model, what's hardware-confirmed vs shelved, roadmap |
| [Helios](docs/specs/reference/HELIOS.md) | The UI controller built on Talos: dirty-region tracking, beam-aware drawing, double buffering, roadmap |
| [Performance](docs/specs/reference/PERFORMANCE.md) | Measured numbers with their sources, mostly from versions 0.4 to 0.6 |
| [For core developers](docs/guide/DEVELOPERS.md) | Issues faced and fixes, useful techniques, building, testing, Quartus fits, repository map, contributing |
| [Attributions and licences](docs/legal/ATTRIBUTIONS.md) | Everything Tau builds on and the licence of each part |
| [Roadmap](docs/project/ROADMAP.md) | What is next |
| [How it works](docs/specs/reference/HOW_IT_WORKS.md) | The interesting parts of the build, told as a story |
| [Documentation map](docs/README.md) | Index of every document in `docs/` (specs, plans, handoffs, test scripts, issues) |

## Provenance

Tau started as a fork of an earlier Analogue Pocket MP3 player. None of that code remains in the tree: the player, the decoder (Mera), the graphics engine (Talos) and the SoC are Tau's own, under Apache-2.0. Third-party components keep their own licences (see [NOTICE.md](NOTICE.md)).
Release history in [CHANGELOG.md](CHANGELOG.md). 

See [NOTICE.md](NOTICE.md) for third-party licensing boundaries, [docs/legal/ATTRIBUTIONS.md](docs/legal/ATTRIBUTIONS.md) for the full credits.

## License

Tau is licensed under the [Apache License 2.0](LICENSE); attributions are in [NOTICE.md](NOTICE.md). Everything under
`third_party/` and the files named in NOTICE.md keep their own licences, and the Apache licence here relicenses none of
them ([Space Grotesk](third_party/font/OFL-SpaceGrotesk.txt) is SIL OFL 1.1, Tamzen has its own permissive text).
Releases up to v0.7.5 were published under the MIT licence and stay so. Details, and the rule that GPL RTL may be
studied but never copied in, are in [docs/legal/ATTRIBUTIONS.md](docs/legal/ATTRIBUTIONS.md).

## Donations
Use and abuse Tau. If you want to contribute, I'd mostly love detailed reports on issues, suggestions and feature ideas.
If you don't want to be bothered but still want to show your appreciation, buy me a coffee to fuel my caffeine addiction for all the late nights around this project.

☕️ **[Buy Alfatreze a Coffee or help out with my redbulls 😇](https://buymeacoffee.com/alfatreze)**
