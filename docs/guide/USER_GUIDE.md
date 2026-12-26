# Tau user guide

How to install and use the Tau music player on the Analogue Pocket. This page describes
**TAU 0.9**; every key, menu row and value below was checked against the player's source (`fw2/`, B-1522). For problems and
test results see [Diagnostics](DIAGNOSTICS.md); for preparing music see [Media and tools](MEDIA_AND_TOOLS.md). The pictures are drawn by the player's own screen code on a
computer, with a made-up library.

Contents: [Installing](#installing) · [Now Playing](#now-playing) · [Library](#library) · [Favorites, playlists and play counts](#favorites-playlists-and-play-counts) · [Chapters and cue sheets](#chapters-and-cue-sheets) · [Settings](#settings) ·
[Themes](#themes) · [On the TV](#on-the-tv) · [Meters](#meters) · [Lyrics](#lyrics) · [Halcyon EQ](#halcyon-eq) · [Speed](#speed) · [What is remembered](#what-is-remembered) ·
[Formats](#formats) · [Known limitations](#known-limitations)

## Installing

A release is two zips: **TAU** (everyday use) and **TAU Diagnostics** (the same player with test pages, see
[Diagnostics](DIAGNOSTICS.md)). Unzip them onto the root of the SD card, merging with what is there, or let
**Tau Omega** (0.6.9 or newer) install them.

Your music goes in `Assets/tau/common/`, together with the library index `tau-library.tdb` that the player browses.
Put both there with **Tau Omega** (the companion app) or with `tools/sync_media.py --library` from this repository
([Media and tools](MEDIA_AND_TOOLS.md)). Without an index, TAU shows **NO LIBRARY FOUND** with the steps to make one;
**A** opens the built-in help.

**Coming from 0.8:** your music, library, meter settings and most settings carry over. The accent colour and the theme do
not: 0.9 has a new set of themes, so TAU starts with the theme TAU until you pick one. OCEAN and the list of 19 colours are
gone. After adding or removing music, use Tau Omega 0.6.9 or newer: an older one makes a library that your favorites and
play counts do not follow.

## Now Playing

![Now Playing with the Layered Wave meter](../images/player/now-playing.png)

The screen shows the title, artist and album (long names scroll), the cover, a meter, the elapsed and total time with a
progress bar, and small labels for the format and the Halcyon EQ preset, and a star when the track is a favorite. A track with chapters (an audiobook) also shows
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
| **L / R** | Previous / next accent colour of the theme |
| **Select + L** | Repeat: OFF, ALL, ONE |
| **Select + X** | Next preset of the current meter |
| **Select + A** | Favorite the playing track, or undo it (a star shows beside the format) |
| **Select + Y** | Fullscreen meter (again to leave) |
| **Select + B** | About page (the Info page in TAU Diagnostics) |
| **Select + Start** | The support Report (a pixel grid, see [Diagnostics](DIAGNOSTICS.md)) |

Select and Start act when released, and not at all if another key was pressed while they were held. Settings >
CONTROLS lists all of this on the Pocket.

## Library

![The library's first page](../images/player/library.png)

**Select** opens it. On top is the track that plays (or is paused) with its cover; **A** on it opens the album or list it plays
from. Below are **FAVORITES**, **PLAYLISTS**, **RECENT** and **MOST PLAYED**, then **ARTISTS**, **ALBUMS** and **ALL TRACKS**,
then **SHUFFLE ALL**. An open album shows its artist, year, number of tracks and length.

| Key | Action |
|---|---|
| **Up / Down** | Move (wraps; hold repeats) |
| **Left / Right** | Page up / down |
| **A** | Open, or play the track (the queue is the list it is in) |
| **X** | The menu of the track, album or playlist: PLAY NEXT, ADD TO QUEUE, FAVORITE (a track), ADD TO PLAYLIST |
| **Select + X** | Favorite the track, or undo it |
| **Y** | On a track marked **CH**: its chapters (see [Chapters](#chapters-and-cue-sheets)) |
| **L / R** | The **UP NEXT** page |
| **B** or **Select** | Back one level; at the top, close |
| **Start** | Close |

Tracks advance by themselves. Repeat OFF stops at the end of the queue, ALL loops it, ONE repeats the track.
SHUFFLE ALL plays the whole library in a random order. Limits: 16,384 tracks, 2,048 albums, 1,024 artists, 64 synced playlists.

**Up next** holds the tracks you queued with PLAY NEXT or ADD TO QUEUE, up to 256. They play before the album or playlist goes
on where it was. On its page: **A** plays the track now, **X** removes it, **Select + Up / Down** moves it, **Select + X** clears
the page, **Y** saves it as a playlist (with nothing queued, Y saves what is playing). Up next is lost when TAU closes; save it
as a playlist to keep it.

![The UP NEXT page](../images/player/up-next.png)

## Favorites, playlists and play counts

![A playlist made on the Pocket](../images/player/playlist.png) ![Typing the name of a new playlist](../images/player/playlist-name.png)

**Favorites.** **Select + A** on Now Playing or **Select + X** in the library marks a track with a star. FAVORITES in the library
plays them like any other list.

**Playlists you can edit on the Pocket.** You can make playlists on the Pocket and change them there at any time: add, reorder and
remove tracks, rename and delete. PLAYLISTS shows the ones synced with your music (`.m3u` files) first, then your own. To add music
to your own, press **X** on a track or album, choose ADD TO PLAYLIST, and pick a playlist or **+ NEW PLAYLIST**. A playlist made from the
PLAYLISTS page starts empty. In your own playlist **Select + Up / Down** moves a track, and **X** has REMOVE FROM PLAYLIST; on the
playlist itself **X** has RENAME and DELETE. Up to 32 playlists with up to 300 tracks each, and about 1,500 tracks in all of
them together. The synced ones can be played on the Pocket but are changed
on the computer; to edit a copy, press **X** on one and ADD TO PLAYLIST puts its tracks in one of yours.

**Typing a name.** **A** types, **B** deletes, **X** is space, **Y** changes the case, **Select** or **L** switches between the full
keyboard and the phone pad, **R** is done. With nothing typed, the playlist gets an automatic name.

**Play counts.** A track counts as played after 30 seconds, or half of it when it is shorter than a minute; seeking does not add
to it. MOST PLAYED and RECENT list up to 50 tracks each, and About shows how many tracks you played and for how long.

**Where they are kept.** In `Saves/tau/alfatreze.TAU/tau-user.bin`, together with your own themes. The Pocket writes the file when
you **Quit** TAU or switch the Pocket off, so quit TAU before you take the card out. Nothing leaves the card. Tau Omega can
show and edit all of it, and moves it along when it rebuilds the library. **SYNC WITH TAU OMEGA** in these lists means that the
library was rebuilt by something that did not do that.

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
| **APPEARANCE** | THEME, ACCENT and MY THEMES (see [Themes](#themes)), MODE (DARK, LIGHT), ALBUM ART (on/off), SCREEN BLANK (OFF, 1, 5, 10, 30 MIN), FONT (TAMZEN, TAMZEN BOLD, GROTESK SEMIBOLD, GROTESK BOLD), DOCKED VIEW (see [On the TV](#on-the-tv)), LANGUAGE |
| **METERS** | The meters, see [Meters](#meters) |
| **AUDIO** | VOLUME, REPLAYGAIN (OFF, TRACK, ALBUM), HALCYON EQ (opens its page), CROSSFEED (OFF, MILD, MEDIUM, STRONG) |
| **PLAYBACK** | REPEAT, SHUFFLE, TIME STRETCH (MP3), SPEED (MP3), SEEK STEP, SKIP SILENCE |
| **CONTROLS** | The key list |
| **HELP** | Four pages: adding music, favorites and playlists, where things are on the card, syncing without Tau Omega |
| **ABOUT** | Version, build, what is on the card, play totals, the settings file state, credits and licences |

TAU Diagnostics adds **DIAGNOSTICS** and **INFO** ([Diagnostics](DIAGNOSTICS.md)).

- **Volume** has 100 positions; 100 is 0 dB and each step below is 0.6 dB quieter.
- **ReplayGain** reads the ReplayGain tags of MP3 (ID3v2 TXXX) and FLAC files. It only turns a track down, except
  for up to +6 dB when the file also has a peak tag.
- **Crossfeed** is for headphones: it mixes a little of each side into the other, as you would hear from speakers. It helps
  most with old recordings that have an instrument on one side only. It changes nothing in a mono track. Leave it OFF for
  speakers and the TV.
- **Language:** English, Japanese, Chinese (simplified), French, German, Spanish, Italian, Portuguese, Dutch, Swedish, Danish,
  Norwegian and Finnish. The texts come from `tau-lang-*.bin` in `Assets/tau/common/`, which are part of the release; without
  them the menus stay English. Song names, theme names and the test pages are not translated. In Japanese and Chinese the
  menus use their own font. **The translations were made by a computer and no native speaker has checked them yet:**
  corrections are welcome.
- **Screen blank** blacks the picture after that long without a key press; music keeps playing and the first key
  only wakes the screen. It cannot switch the backlight off, so it does not save battery.
- **Skip silence** takes effect from the next track.
- **Seek step** (10, 30, 60, 120 s) is the size of the jump of a short Left/Right hold; a longer hold scrubs
  above.

## Themes

![The THEME page](../images/player/themes.png) ![Now Playing in the theme CLASSIC GB, light](../images/player/theme-classic-gb.png)

**Settings > APPEARANCE > THEME** shows the themes as pictures: **A** picks one, **X** picks it and opens its accent colours, **Y**
switches between pictures and a list. There are 20, modelled on the colours of the Pocket and older handhelds: TAU, GREY, RED,
ORANGE, YELLOW, KIWI, GREEN, TEAL, BLUE, INDIGO, GRAPE, PINK, BERRY, GLOW, DMG, CLASSIC GB, CLEAR, SILVER, GOLD and SUPREME. Each has
a dark and a light version (MODE) and its own accents (ACCENT, or **L / R** on Now Playing). DMG and CLASSIC GB also redraw album
covers in their four shades.

**MY THEMES** is where you make your own, up to eight. NEW FROM THE CURRENT THEME copies the theme in use; then change its name,
background, text, footer, accents (up to 11) and the three meter colours, for dark and light separately.

![Editing a theme on the Pocket](../images/player/theme-editor.png)

- In the colour picker **A** uses the colour, **X** (REFINE) shows finer steps of it, with **L / R** to turn the hue, and **B**
  goes back. When a colour is hard to read, TAU says so and **Y** takes a readable one close to it.
- On the accents, **A** edits, **X** twice removes, **L / R** moves one; **+** adds one.
- RECOLOR COVERS draws album covers in the theme's shades.

Up to four more themes can come from a `tau-assets.bin` on the card ([Media and tools](MEDIA_AND_TOOLS.md#tau-assetsbin)).

## On the TV

![Docked view SIDE BY SIDE](../images/player/docked-side-by-side.png)

In the Dock the picture is 16:9 and TAU uses all of it: the picture grids show more at once, and
meters fill the width in fullscreen. Dock or undock at any time, also while music plays. **Settings > APPEARANCE > DOCKED VIEW** sets how Now Playing looks
there; the Pocket's own screen does not change.

| Docked view | What it looks like |
|---|---|
| SIDE BY SIDE | Cover and track on the left, the meter on the right (the default) |
| BIG COVER | A larger cover |
| FULL WIDTH | The same order as on the Pocket, with the meter across the whole picture |

![Docked view BIG COVER](../images/player/docked-big-cover.png)

![Docked view FULL WIDTH](../images/player/docked-full-width.png)

![Waterfall in fullscreen on the TV](../images/player/docked-fullscreen.png)

A meter made by someone else may stay narrower, in the middle of the picture, until its author updates it.

## Meters

![The METERS page](../images/player/meters.png) ![Configure for Winamp Bars](../images/player/configure.png)

**X** on Now Playing steps through the meters; **Settings > METERS** lists them. The shipped meters are Winamp Bars,
Winamp Scope, Chladni, Layered Wave, VU Master, Waterfall, Sound Map and Lyrics. Winamp Bars is built into the firmware; the others
come from `tau-packs.bin`, which ships with the core.

**The METERS page** shows them as pictures, the one in use with a `*`; **Y** switches to a list. **A** sets the meter,
**X** opens its Configure page. A meter that needs a newer TAU is greyed (`N/A`). A meter marked with a red `!` was
stopped because it ran too long; picking it again tries it again.

**Configure** (Start + X on Now Playing, or X on the METERS page) shows the meter live above its rows: PRESET, its parameters,
then RESET. Up/Down pick a row, Left/Right change it, **A** on a colour row opens a colour picker, **B** or Start leaves.
Leaving does not change which meter plays.

**Extra meters.** An optional `Assets/tau/common/tau-meters.bin` (up to 64 meters, made by Tau Omega or with the
[meter SDK](https://github.com/alfatreze/tau-alpha-meter-sdk)) replaces the shipped list when it is valid; otherwise the shipped meters are used. A new meter is saved as the
start-up meter only after it has run cleanly for 5 seconds, so a meter that hangs cannot stop TAU from starting. A meter
that overruns its time budget three times is stopped for the session and Winamp Bars takes its place. Extra meters run
with full access to the player: add only meters you trust.

## Lyrics

![The Lyrics meter on Now Playing](../images/player/lyrics.png)

The **Lyrics** meter shows the words of the playing track with the line being sung in the accent colour. Fullscreen
(**Select + Y**) shows the most lines. Words with times (`.lrc`) follow the music; words without times move evenly through the
track, so they can run ahead or behind. With no words it shows the title and artist.

TAU downloads nothing: the words must already be with your music, as an `.lrc` or `.txt` file with the track's name next to it,
or in the track's own tag. Tau Omega 0.6.9 or newer, the newest TAU Library plugin for Pocket Sync, or `tools/tau_lyrics.py`
collects them into `tau-lyrics.bin` when you sync. Only Latin letters can be shown, so songs in Japanese, Cyrillic and
similar are left out. A cue track has no lyrics.

## Halcyon EQ

![The Halcyon EQ page with the preset WARM](../images/player/equalizer.png)

**Y** on Now Playing steps the preset. **Settings > AUDIO > HALCYON EQ** opens the page: the preset at the top, then six
controls (WARMTH, BASS, VOCAL, PUNCH, SIBILANCE, AIR). Up/Down pick a row; Left/Right change the preset or the control;
L/R step the preset; **X** compares with EQ off; **Y** resets the controls; **B** goes back. Changing a control makes the
preset CUSTOM.

Built-in presets: FLAT, WARM, CLEAR, BASS, VOCAL, SPEECH, LOW VOLUME, SMOOTH. Presets from a `tau-assets.bin` file
come after them. How it works, and what each control moves: [Halcyon](../specs/reference/HALCYON.md).

## Speed

**Settings > PLAYBACK > TIME STRETCH** picks the mode, then **SPEED** the speed. **MP3 only**: a FLAC always plays at
1.00x.

| Mode | Speeds | Pitch |
|---|---|---|
| NORMAL | 1.00x | unchanged |
| PITCH | 0.85x to 2.00x | rises with the speed |
| STRETCH | 1.10x, 1.25x, 1.50x, 1.75x, 2.00x | kept (for spoken word) |

Neither is remembered after a restart. How it works: [Cymo](../specs/reference/CYMO.md#speed).

## What is remembered

**When you quit TAU**, the Pocket saves the volume, repeat, ReplayGain, crossfeed, the Halcyon preset, theme, accent, mode, font,
language, docked view, the meter and its preset, and the last track (restored stopped; press A). These live in
`Settings/alfatreze.TAU/`; delete that folder to reset them.

**Each meter's Configure settings** are in `Saves/tau/alfatreze.TAU/tau-meter-settings.bin` (8,192 bytes), and **favorites,
playlists, play counts and your own themes** in `tau-user.bin` beside it (131,072 bytes). The Pocket creates and writes both
itself, and TAU Diagnostics has its own. Deleting `tau-meter-settings.bin` puts every meter back to its defaults. Deleting
`tau-user.bin` loses everything in it, so copy it somewhere first.

**When the Pocket sleeps**, TAU keeps the track, the position, the queue, the volume and the speed, and goes on from there when
it wakes. Up next is not kept.

Not remembered after quitting: Up next, screen blank, album art on/off, shuffle, time stretch and speed, seek step, skip silence.

## Formats

- **MP3:** MPEG-1, MPEG-2 and MPEG-2.5 Layer III, mono or stereo; gapless when the file has a LAME tag.
- **FLAC:** up to 48 kHz, up to 24-bit, mono or stereo. Played at 16 bits. A file above these limits is refused.
- **Covers:** the player shows the pre-scaled cover `tau-art/cover_128.pal256.timg` in the album folder, which Tau
  Omega and `tools/sync_media.py` write. It does not decode JPEG itself; a track without that file shows a placeholder.
- **Names:** characters of code page 437 are kept on the card; others are converted by the sync tools.

## Known limitations

- **"Error in framework file id [11] size bad" at start:** `tau-meter-settings.bin` is not 8,192 bytes. Delete it; TAU
  starts with default meter settings and the Pocket makes a new file. **The same with id [12]:** `tau-user.bin` is not 131,072
  bytes. Put a copy back if you have one (Tau Omega keeps one from before each change it makes); otherwise delete it and start
  without favorites, playlists, play counts and your own themes.
- **A settings file from a newer TAU** is left untouched and not used; About shows SETTINGS FILE: NEWER VERSION: NOT
  USED, and only two meters keep their tuning.
- **A track whose file you move or rename** loses its star and play count, and shows as FILE MISSING in your playlists.
- **No hi-res FLAC** (above 48 kHz) and **no speed change for FLAC**.
- **No letter jump** in the library yet.
- **Cue sheets on MP3 files** are not played yet; FLAC cue sheets and MP3 chapters are.

## Next

[Diagnostics](DIAGNOSTICS.md) · [Media and tools](MEDIA_AND_TOOLS.md) · [How it works](../specs/reference/HOW_IT_WORKS.md)
