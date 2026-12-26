# TAUᵅ — Analogue Pocket Music Player

<p align="center"><img src="docs/images/tau-alpha-0.9.0-banner.png" alt="Tau Alpha Music Player 0.9.0: a music player for the Analogue Pocket" width="100%"></p>

TAU turns the Analogue Pocket into a music player. It plays the MP3 and FLAC files on your SD card, with album covers, favorites,
playlists you can edit on the Pocket, an equalizer, lyrics, themes and live meters. Put the Pocket in its Dock and it fills the TV.

It is an openFPGA core. Its decoders, audio path, equalizer and drawing engine were written for it.

**Website: [alpha.tau-six2eight.com](https://alpha.tau-six2eight.com)**. No app to install:

- **[Install TAU](https://alpha.tau-six2eight.com/#releases):** put it on the card, or update it, from the browser.
- **[Sync your music](https://alpha.tau-six2eight.com/library.html):** add songs to the card and update the library. Nothing is uploaded.
- **[Add meters](https://alpha.tau-six2eight.com/meters.html):** try new ones on a live player and put them on your card.
- **[Make themes](https://alpha.tau-six2eight.com/theme-editor.html):** edit one on the player's real screens, put it on your card, or share it.

Writing to the card needs Chrome or Edge on a computer.

Current version **v0.9.0** (26 December 2026) · [Download](https://github.com/alfatreze/Tau-Alpha/releases/latest) ·
[User guide](docs/guide/USER_GUIDE.md) · [Changelog](CHANGELOG.md)

<p align="center">
<img src="docs/images/player/now-playing.png" alt="Now Playing in the theme INDIGO, with the Layered Wave meter" width="400">
<img src="docs/images/player/library.png" alt="The library: now playing, favorites, playlists, recent, most played, artists, albums" width="400">
</p>

> [!IMPORTANT]
> TAU needs a library file on the card to show your music. The website's **[library page](https://alpha.tau-six2eight.com/library.html)**
> makes it in your browser. So does **[Tau Omega](https://github.com/alfatreze/Tau-Omega/releases)** (0.6.9 or newer), the free companion app
> for macOS, Windows and Linux, which also edits tags, playlists and favorites.

## Your music

- **MP3 and FLAC.** MP3 at every standard bitrate, constant or variable. FLAC up to 48 kHz and 24-bit, played at 16 bits.
- **Gapless.** Albums play without a pause between the tracks (MP3 needs the LAME tag, which most encoders write).
- **A real library.** Artists, albums, all tracks, recent, most played and shuffle, for up to 16,384 tracks.
- **Playlists you can edit on the Pocket.** Make one, name it with the on-screen keyboard, add tracks or whole albums, reorder,
  remove, rename, delete. No computer needed. Playlists from your computer (`.m3u`) sit next to them.
- **Favorites.** Select + A puts a star on the song you hear.
- **Up next.** Queue tracks or albums without losing your place in what is playing.
- **Audiobooks and long mixes.** Chapters in MP3 books, cue sheets in FLAC, and a seek that crosses any track in about ten seconds.
- **Sleep.** Press the power button and carry on later from the same second.

<p align="center">
<img src="docs/images/player/playlist.png" alt="A playlist made on the Pocket" width="270">
<img src="docs/images/player/playlist-name.png" alt="Naming a playlist with the on-screen keyboard" width="270">
<img src="docs/images/player/up-next.png" alt="Up next, the queue" width="270">
</p>

## Your sound

- **Halcyon equalizer.** Six controls with plain names (warmth, bass, vocal, punch, sibilance, air), eight presets, a live curve, and
  one button to compare with it off.
- **Crossfeed.** Headphones sound a little more like speakers, in three strengths.
- **ReplayGain**, by track or by album, so you stop reaching for the volume.
- **Speed** from 0.85x to 2x for MP3. Keep the pitch for spoken word, or let it follow.

## Your look

- **20 themes** after the colours of the Pocket and older handhelds, each in dark and light with its own accents. CLASSIC GB and DMG
  redraw your album covers in four shades.
- **My Themes.** Make up to eight of your own, on the Pocket or in the website's
  [theme editor](https://alpha.tau-six2eight.com/theme-editor.html), which puts them on your card.
- **On the TV.** A true 16:9 picture in the Dock, with three layouts for Now Playing.
- **Lyrics** that follow the song, from the files or tags you already have.
- **13 languages** for the menus: English, Japanese, Chinese, French, German, Spanish, Italian, Portuguese, Dutch, Swedish, Danish,
  Norwegian and Finnish. A computer made the translations; corrections are welcome.

<p align="center">
<img src="docs/images/player/docked-side-by-side.png" alt="In the Dock: cover and track on the left, the meter on the right" width="820">
<br><em>In the Dock, in the theme GRAPE</em>
</p>
<p align="center">
<img src="docs/images/player/theme-classic-gb.png" alt="Now Playing in the theme CLASSIC GB, light, with the cover in its four shades" width="270">
<img src="docs/images/player/themes.png" alt="The theme page" width="270">
<img src="docs/images/player/theme-editor.png" alt="Making a theme on the Pocket" width="270">
</p>
<p align="center">
<img src="docs/images/player/equalizer.png" alt="The Halcyon equalizer with its curve and six controls" width="270">
<img src="docs/images/player/lyrics.png" alt="Lyrics on Now Playing" width="270">
<img src="docs/images/player/favorites.png" alt="The favorites list" width="270">
</p>

## Meters, and how to make one

Eight meters come with TAU. Each has presets and its own settings, and can go fullscreen.

**New meters are published on the website's [meters page](https://alpha.tau-six2eight.com/meters.html).** There you
can try them in the browser, download them or install them on your card, and submit your own for others to use.

| | | | |
|---|---|---|---|
| <img src="docs/images/player/meter-winamp-bars.png" alt="Winamp Bars" width="200"><br>Winamp Bars | <img src="docs/images/player/meter-winamp-scope.png" alt="Winamp Scope" width="200"><br>Winamp Scope | <img src="docs/images/player/meter-chladni.png" alt="Chladni" width="200"><br>Chladni | <img src="docs/images/player/meter-layered-wave.png" alt="Layered Wave" width="200"><br>Layered Wave |
| <img src="docs/images/player/meter-vu-master.png" alt="VU Master" width="200"><br>VU Master | <img src="docs/images/player/meter-waterfall.png" alt="Waterfall" width="200"><br>Waterfall | <img src="docs/images/player/meter-sound-map.png" alt="Sound Map" width="200"><br>Sound Map | <img src="docs/images/player/meter-lyrics.png" alt="Lyrics" width="200"><br>Lyrics |

**You can write your own.** The **[Tau Alpha Meter SDK](https://github.com/alfatreze/tau-alpha-meter-sdk)** is free and open source (MIT).
A meter is a small C program. The SDK builds it, draws a preview on your computer and checks it against the player's rules, without a
Pocket. Then you add it to the card, with no need to rebuild TAU. Start with its
[getting started page](https://github.com/alfatreze/tau-alpha-meter-sdk/blob/main/docs/GETTING_STARTED.md), or read the
[source of TAU's own meters](https://github.com/alfatreze/tau-alpha-meters).

<p align="center"><em>All pictures on this page are drawn by the player's own screen code on a computer, with a made-up library.</em></p>

## Install

**In your browser (easiest):**

1. Put the SD card in your computer, open [the website](https://alpha.tau-six2eight.com/#releases) in Chrome or Edge and choose
   **Install or update on your card**.
2. Open the [library page](https://alpha.tau-six2eight.com/library.html), choose the card and add your music.
3. Start TAU from the Pocket's menu. **Select** opens the library, **Start** the settings. Settings > CONTROLS lists every button.

**With Tau Omega:** put the SD card in your computer, open [Tau Omega](https://github.com/alfatreze/Tau-Omega/releases), install
TAU from it, choose your music folder and sync.

**By hand:** download the **TAU** zip from [Releases](https://github.com/alfatreze/Tau-Alpha/releases/latest) and unzip it onto the root of the SD
card, merging with what is there. Then make the library, from a copy of this repository:
`python3 tools/sync_media.py /path/to/music --core alfatreze.TAU --library` ([details](docs/guide/MEDIA_AND_TOOLS.md)).

**With Pocket Sync:** it can install TAU too, and the [TAU Library](https://github.com/alfatreze/tau-alpha-pocket-sync) plugin makes the
library, covers and lyrics from inside it. If "Remove duplicate existing files" worries you, untick it the first time and check that your
music is still in `Assets/tau/common/`.

**Updates** never touch your music, library, covers or anything TAU saved.

**Quit TAU before you take the card out.** The Pocket writes your favorites, playlists and settings when you quit or switch it off.

There is a second zip, **TAU Diagnostics**: the same player with test pages for finding problems. You don't need it to listen.

## Good to know

- FLAC above 48 kHz is not played, and speed changes work on MP3 only.
- Other formats (m4a, ogg, opus, wav) are not played; Tau Omega converts them.
- Covers are shown from small files that the sync makes. The Pocket does not read the picture inside a track.
- Lyrics can only show Latin letters. Song names in other alphabets are shown in Latin letters.
- The full list is in the [user guide](docs/guide/USER_GUIDE.md#known-limitations).

## Under the hood

The Pocket has no chip for decoding music. TAU builds a small RISC-V computer inside the FPGA, and hardware around it for the work that is
too heavy or too exact for software. Each part has a name and a page:

| Engine | What it does |
|---|---|
| **[Mera](docs/specs/reference/MERA.md)** | Decodes MP3. Its own integer-only decoder, helped by a hardware window unit. Never more than one 16-bit step from a floating-point reference, and it plays on through damaged files |
| **[Cymo](docs/specs/reference/CYMO.md)** | Carries the sound to the output: a one-second buffer that hardware reads by itself, volume and ReplayGain without clicks, a 160-phase resampler from 44.1 to 48 kHz, crossfeed, and speed changes |
| **[Halcyon](docs/specs/reference/HALCYON.md)** | The equalizer: 17 filters per channel in hardware with 24-bit coefficients, and an automatic preamp so that a boost does not clip |
| **[Talos](docs/specs/reference/TALOS.md)** | Draws: rectangles, text, covers, scaling, blending and recolouring, so the processor has its time for the music |
| **[Helios](docs/specs/reference/HELIOS.md)** | Decides when to draw. It follows the line the screen is showing, so the picture does not tear |

FLAC has [its own decoder](docs/specs/features/flac/FLAC.md) with a hardware prediction unit. Meters run as small separate programs, and a
watchdog stops one that hangs, so it cannot take the music down.

## Documentation

| Page | What is in it |
|---|---|
| [Website](https://alpha.tau-six2eight.com) | Install TAU, sync music, add meters and themes, try the player, and a [technical page](https://alpha.tau-six2eight.com/technical.html) |
| [User guide](docs/guide/USER_GUIDE.md) | Every button and page, and the known limitations |
| [Media and tools](docs/guide/MEDIA_AND_TOOLS.md) | What is on the card, and the scripts for music, covers, lyrics, themes and meters |
| [Diagnostics](docs/guide/DIAGNOSTICS.md) | How to report a problem |
| [Meters page](https://alpha.tau-six2eight.com/meters.html) | Every meter, and where new ones are published |
| [Meter SDK](https://github.com/alfatreze/tau-alpha-meter-sdk) | Make your own meter |
| [How it works](docs/specs/reference/HOW_IT_WORKS.md) | A short tour of the whole design |
| [Technical specification](docs/specs/reference/TECHNICAL_SPEC.md) | FPGA design, memory map, audio path, file formats, budgets, verification |
| [For core developers](docs/guide/DEVELOPERS.md) | Building, testing, useful techniques, contributing |
| [Roadmap](docs/project/ROADMAP.md) | What is next |
| [All documents](docs/README.md) | The index of `docs/` |

## Credits and licence

Tau began as a fork of an earlier Analogue Pocket MP3 player. None of that code remains: the player, the decoders, the engines and the
computer around them are Tau's own, under the [Apache License 2.0](LICENSE). Releases up to v0.7.5 were published under the MIT licence
and stay so.

Everything under `third_party/` and the files named in [NOTICE.md](NOTICE.md) keep their own licences; the Apache licence relicenses none
of them ([Space Grotesk](third_party/font/OFL-SpaceGrotesk.txt) is SIL OFL 1.1, Tamzen has its own permissive text). Full credits, and the
rule that GPL code may be studied but never copied in, are in [docs/legal/ATTRIBUTIONS.md](docs/legal/ATTRIBUTIONS.md).

## Donations
Use and abuse Tau. If you want to contribute, I'd mostly love detailed reports on issues, suggestions and feature ideas.
If you don't want to be bothered but still want to show your appreciation, buy me a coffee to fuel my caffeine addiction for all the late nights around this project.

☕️ **[Buy Alfatreze a Coffee or help out with my redbulls 😇](https://buymeacoffee.com/alfatreze)**
