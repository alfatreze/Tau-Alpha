# Tau user guide

How to install and use the Tau music player on the Analogue Pocket. This page describes Player 2 (`fw2/`), the
firmware of v0.7.5 and later; every key, menu row and value below was checked against `fw2/` (B-1316). For problems and
test results see [Diagnostics](DIAGNOSTICS.md); for preparing music see [Media and tools](MEDIA_AND_TOOLS.md).

Contents: [Installing](#installing) · [Now Playing](#now-playing) · [Library](#library) · [Chapters and cue sheets](#chapters-and-cue-sheets) · [Settings](#settings) ·
[Meters](#meters) · [Halcyon EQ](#halcyon-eq) · [Speed](#speed) · [What is remembered](#what-is-remembered) ·
[Formats](#formats) · [Known limitations](#known-limitations)

## Installing

A release is two zips: **TAU** (everyday use) and **TAU Diagnostics** (the same player with test pages, see
[Diagnostics](DIAGNOSTICS.md)). Unzip them onto the root of the SD card, merging with what is there.

Your music goes in `Assets/tau/common/`, together with the library index `tau-library.tdb` that the player browses.
Put both there with **Tau Omega** (the companion app) or with `tools/sync_media.py --library` from this repository
([Media and tools](MEDIA_AND_TOOLS.md)). Without an index, TAU shows **NO LIBRARY FOUND** with the steps to make one;
**A** opens the built-in help.

## Now Playing

The screen shows the title, artist and album (long names scroll), the cover, a meter, the elapsed and total time with a
progress bar, and small labels for the format and the Halcyon EQ preset. A track with chapters (an audiobook) also shows
the title of the chapter being heard under the album.

| Key | Action |
|---|---|
| **A** | Play / pause (starts the track when stopped) |
| **B** | Restart the current track |
| **Left / Right** tap | Previous / next track |
| **Left / Right** hold | Seek. Hold about half a second and let go: one jump of the SEEK STEP. Hold longer: the bar keeps moving, faster the longer you hold (any track can be crossed in about 10 s), and the music jumps to where it stopped when you let go. The old sound keeps playing while you hold |
| **Select + Left / Right** | Seek 1 s |
| **Up / Down** | Volume, 3 steps a press; hold repeats |
| **Select + Up / Down** | Previous / next album |
| **Select** tap | Library |
| **Start** tap | Settings (in any page, Start closes back to Now Playing) |
| **Start + X** | Configure the meter on screen |
| **Start + Y** | The chapters of the playing track, when it has any (see [Chapters](#chapters-and-cue-sheets)) |
| **X** | Next meter |
| **Y** | Next Halcyon EQ preset; after the last one, OFF |
| **L / R** | Accent colour, previous / next |
| **Select + L** | Repeat: OFF, ALL, ONE |
| **Select + X** | Next preset of the current meter |
| **Select + A** | Favorite the playing track, or undo it (a star shows beside the format) |
| **Select + Y** | Fullscreen meter (again to leave) |
| **Select + B** | About page (the Info page in TAU Diagnostics) |
| **Select + Start** | The support Report (a pixel grid, see [Diagnostics](DIAGNOSTICS.md)) |

Select and Start act when released, and not at all if another key was pressed while they were held. Settings >
CONTROLS lists all of this on the Pocket.

## Library

**Select** opens it. The home rows are **NOW PLAYING** (while something plays), **FAVORITES**, **PLAYLISTS**, **RECENT**,
**MOST PLAYED**, **ARTISTS**, **ALBUMS**, **ALL TRACKS** and **SHUFFLE ALL**. PLAYLISTS holds the ones synced with the music
(`.m3u` files) and your own.

| Key | Action |
|---|---|
| **Up / Down** | Move (wraps; hold repeats) |
| **Left / Right** | Page up / down |
| **A** | Open, or play the track (the queue is the list it is in) |
| **Y** | On a track marked **CH**: its chapters (see [Chapters](#chapters-and-cue-sheets)) |
| **X** | The menu of the track, album or playlist: PLAY NEXT, ADD TO QUEUE, FAVORITE, ADD TO PLAYLIST; on your own playlist also RENAME and DELETE |
| **Select + X** | Favorite the track, or undo it |
| **L / R** | **UP NEXT**, what plays after this track: **A** play, **X** remove, **Y** save as a playlist, **Select + Up / Down** sort, **Select + X** clear |
| **Select + Up / Down** | In your own playlist: move the track |
| **B** or **Select** | Back one level; at the top, close |
| **Start** | Close |

**Your own playlists.** Press **X** on a track or album, then ADD TO PLAYLIST, and pick a playlist or **+ NEW PLAYLIST**. A
playlist made from the PLAYLISTS page starts empty. Typing a name: **A** types, **B** deletes, **X** space, **Y** case,
**Select** or **L** switches between the full keyboard and the phone pad, **R** is done (with nothing typed it gets an
automatic name). Up to 32 playlists. Favorites, playlists and play counts are kept in
`Saves/tau/alfatreze.TAU/tau-user.bin`, which the Pocket writes when you **Quit**.

Tracks advance by themselves. Repeat OFF stops at the end of the queue, ALL loops it, ONE repeats the track.
SHUFFLE ALL plays the whole library in a random order. Limits: 16,384 tracks, 2,048 albums, 1,024 artists, 64 playlists.

## Chapters and cue sheets

- **Cue sheets** (FLAC only for now): an album ripped as one file with a `.cue` sheet, or a FLAC with an embedded cue sheet,
  appears in the library as separate tracks, one per cue track. They play without a gap when they follow each other in
  the file, the clock and the bar count from the start of each track, and a seek or a scrub stays inside the track.
  Cue sheets on **MP3** files are not supported yet: such a file stays one plain track.
- **Chapters** (MP3 with ID3 chapters, as audiobooks have): the book stays one track, marked **CH** in the library list.
  Press **Y** on it, or **Start + Y** while it plays, to open its **CHAPTERS** page: one row per chapter with its title and
  start time. **Up / Down** move, **Left / Right** page, **A** plays the book from the selected chapter and **B** goes back.
  The list is as quick with thousands of chapters as with a few. The chapter that is playing opens selected.

## Settings

**Start** opens it. Up/Down move, **A** or Right opens a row or changes it, Left/Right change a value, **B** or Left goes
back.

| Page | Rows |
|---|---|
| **APPEARANCE** | COLOUR (19 accent colours, default WHITE), THEME (TAU, OCEAN, plus up to four from `tau-assets.bin`), MODE (DARK, LIGHT), ALBUM ART (on/off), SCREEN BLANK (OFF, 1, 5, 10, 30 MIN), FONT (TAMZEN, TAMZEN BOLD, GROTESK SEMIBOLD, GROTESK BOLD) |
| **METERS** | The meter list, see [Meters](#meters) |
| **AUDIO** | VOLUME, REPLAYGAIN (OFF, TRACK, ALBUM), HALCYON EQ (opens its page) |
| **PLAYBACK** | REPEAT, SHUFFLE, TIME STRETCH (MP3), SPEED (MP3), SEEK STEP, SKIP SILENCE |
| **CONTROLS** | The key list |
| **HELP** | Four pages: adding music, favorites and playlists, where things are on the card, syncing without Tau Omega |
| **ABOUT** | Version, build, what is on the card, the settings file state, credits and licences |

TAU Diagnostics adds **DIAGNOSTICS** and **INFO** ([Diagnostics](DIAGNOSTICS.md)).

- **Volume** has 100 positions; 100 is 0 dB and each step below is 0.6 dB quieter.
- **ReplayGain** reads the ReplayGain tags of MP3 (ID3v2 TXXX) and FLAC files. It only turns a track down, except
  for up to +6 dB when the file also has a peak tag.
- **Screen blank** blacks the picture after that long without a key press; music keeps playing and the first key
  only wakes the screen. It cannot switch the backlight off, so it does not save battery.
- **Docked view** (Appearance, 0.9) is how Now Playing looks on the TV in the Dock, where the picture is 640 x 360:
  SIDE BY SIDE (cover and track on the left, the meter on the right), BIG COVER or FULL WIDTH. It changes nothing on
  the Pocket's own screen.
- **Skip silence** takes effect from the next track.
- **Seek step** (10, 30, 60, 120 s) is the size of the jump of a short Left/Right hold; a longer hold scrubs
  above.

## Meters

**X** on Now Playing steps through the meters; **Settings > METERS** lists them. The shipped meters are Winamp Bars,
Winamp Scope, Chladni, Layered Wave, VU Master, Waterfall and Sound Map. Winamp Bars is built into the firmware; the others
come from `tau-packs.bin`, which ships with the core.

**The METERS list** shows the meter in use with a `*` and the position (`n / N`) at the top. **A** sets the meter,
**X** opens its Configure page. A meter that needs a newer TAU is greyed (`N/A`). A meter marked with a red `!` was
stopped because it ran too long; picking it again tries it again.

**Configure** (Start + X on Now Playing, or X in the list) shows the meter live above its rows: PRESET, its parameters,
then RESET. Up/Down pick a row, Left/Right change it, **A** on a colour row opens a colour picker, **B** or Start leaves.
Leaving does not change which meter plays.

**Extra meters.** An optional `Assets/tau/common/tau-meters.bin` (up to 64 meters, made by Tau Omega or with the meter
SDK) replaces the shipped list when it is valid; otherwise the shipped meters are used. A new meter is saved as the
start-up meter only after it has run cleanly for 5 seconds, so a meter that hangs cannot stop TAU from starting. A meter
that overruns its time budget three times is stopped for the session and Winamp Bars takes its place. Extra meters run
with full access to the player: add only meters you trust.

## Halcyon EQ

**Y** on Now Playing steps the preset. **Settings > AUDIO > HALCYON EQ** opens the page: the preset at the top, then six
controls (WARMTH, BASS, VOCAL, PUNCH, SIBILANCE, AIR). Up/Down pick a row; Left/Right change the preset or the control;
L/R step the preset; **X** compares with EQ off; **Y** resets the controls; **B** goes back. Changing a control makes the
preset CUSTOM.

Built-in presets: FLAT, WARM, CLEAR, BASS, VOCAL, SPEECH, LOW VOLUME, SMOOTH. Presets from a `tau-assets.bin` file
come after them. Design: [CYMO_HALCYON_SPEC.md](../specs/features/audio/CYMO_HALCYON_SPEC.md).

## Speed

**Settings > PLAYBACK > TIME STRETCH** picks the mode, then **SPEED** the speed. **MP3 only**: a FLAC always plays at
1.00x.

| Mode | Speeds | Pitch |
|---|---|---|
| NORMAL | 1.00x | unchanged |
| PITCH | 0.85x to 2.00x | rises with the speed |
| STRETCH | 1.10x, 1.25x, 1.50x, 1.75x, 2.00x | kept (for spoken word) |

Neither is remembered after a restart.

## What is remembered

Saved by the Pocket when you **Quit** the core: volume, repeat, ReplayGain, the Halcyon preset, accent colour, theme,
mode, font, the meter and its preset, and the last track (restored stopped; press A). These live in
`Settings/alfatreze.TAU/`; delete that folder to reset them.

Each meter's Configure settings are kept in `Saves/tau/alfatreze.TAU/tau-meter-settings.bin` (8,192 bytes; TAU
Diagnostics has its own). The Pocket creates and writes it itself. Delete it to put every meter back to its defaults.

Not remembered: screen blank, album art on/off, shuffle, time stretch and speed, seek step, skip silence.

## Formats

- **MP3:** MPEG-1, MPEG-2 and MPEG-2.5 Layer III, mono or stereo; gapless when the file has a LAME tag.
- **FLAC:** up to 48 kHz, up to 24-bit, mono or stereo. Played at 16 bits. A file above these limits is refused.
- **Covers:** the player shows the pre-scaled cover `tau-art/cover_128.pal256.timg` in the album folder, which Tau
  Omega and `tools/sync_media.py` write. It does not decode JPEG itself; a track without that file shows a placeholder.
- **Names:** characters of code page 437 are kept on the card; others are converted by the sync tools.

## Known limitations

- **"Error in framework file id [11] size bad" at start:** `tau-meter-settings.bin` is not 8,192 bytes. Delete it; TAU
  starts with default meter settings and the Pocket makes a new file.
- **A settings file from a newer TAU** is left untouched and not used; About shows SETTINGS FILE: NEWER VERSION: NOT
  USED, and only two meters keep their tuning.
- **No hi-res FLAC** (above 48 kHz) and **no speed change for FLAC**.
- **No letter jump** in the library yet.
- **Cue sheets on MP3 files** are not played yet; FLAC cue sheets and MP3 chapters are.

## Next

[Diagnostics](DIAGNOSTICS.md) · [Media and tools](MEDIA_AND_TOOLS.md) · [How it works](../specs/reference/HOW_IT_WORKS.md)
