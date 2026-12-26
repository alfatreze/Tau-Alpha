TAU for the Analogue Pocket: what goes on the card
===================================================

TAU plays MP3 and FLAC from the SD card. The core itself is installed;
the music is yours to add. This page says what is needed and what is optional.

WHAT THIS RELEASE INSTALLED (do not edit)
  Cores/alfatreze.TAU/            the core
  Assets/tau/alfatreze.TAU/       the firmware (tau.rom) and its images
  Platforms/tau.json + _images/   the entry in the Pocket menu
  Assets/tau/common/tau-lang-*    the menu languages
  Assets/tau/common/tau-presets/  the presets of the meters


MANDATORY: your music and a library index
-----------------------------------------
1. Put .mp3 and .flac files in  Assets/tau/common/
   Folders such as Artist/Album are fine.
2. Build the library index  Assets/tau/common/tau-library.tdb
   Without it you cannot browse or queue more than one file.
   Rebuild it every time you add or remove music.

Limits: the Pocket opens names with Latin letters and the common accents only
(the tools below convert the rest and keep the original for the screen), and a
full track path must stay under 200 bytes. Other formats
(m4a, ogg, opus, wav, aac, ape) are not played: convert them first.


OPTIONAL: nice to have
----------------------
  Album covers     <album>/tau-art/cover_128.pal256.timg  (made with the
                   library; TAU does not read the picture inside a track)
  Lyrics           tau-lyrics.bin in Assets/tau/common/, made from .lrc or
                   .txt files next to the music, or from the tags
  Playlists        .m3u / .m3u8 files next to the music. You can also make
                   and edit playlists on the Pocket itself (X on a track)
  Name sidecar     tau-names.bin + tau-names.json in Assets/tau/common/
                   (keeps your original names and tags; made with the library)
  Themes and       tau-assets.bin in Assets/tau/common/ (up to four extra
  EQ presets       themes, plus equalizer presets)
  More meters      tau-meters.bin in Assets/tau/common/ (extra meters, up to 64
                   in all; TAU works without it). Never part of an update: delete
                   it to go back to the meters that came with TAU
  ReplayGain       read from the tags in your files; Tau Omega can write them


WHAT TAU SAVES (written by the Pocket when you quit TAU)
--------------------------------------------------------
  Saves/tau/alfatreze.TAU/tau-user.bin            favorites, your playlists,
                                                  play counts, your themes
  Saves/tau/alfatreze.TAU/tau-meter-settings.bin  the settings of each meter
  Settings/alfatreze.TAU/                         everything else

Quit TAU before you take the card out. Keep a copy of Saves/ if you care about
your favorites and playlists. An update never touches these files.


WHO DOES WHAT
-------------
TAU OMEGA (0.6.9 or newer): free app for Mac / Windows / Linux
  https://github.com/alfatreze/Tau-Omega/releases/latest
POCKET SYNC / PUPDATE PLUGIN "TAU Library": small, inside the updater
  https://github.com/alfatreze/tau-alpha-pocket-sync

  - Copy music: puts your music on the card ............ Omega
  - Convert: other formats into MP3 or FLAC ............ Omega
  - Library index: browse and queue your music ......... Omega, plugin
  - Name sidecar: keeps your original names and tags ... Omega, plugin
  - Covers: fast cover files for every album ........... Omega, plugin
  - Lyrics: collects the words you already have ........ Omega, plugin
  - Rename: fixes names the Pocket cannot open ......... Omega, plugin
  - Card check: what is missing or out of date ......... Omega, plugin
  - ReplayGain: even loudness between tracks ........... Omega
  - Playlists: builds .m3u playlists ................... Omega
  - Favorites and your Pocket playlists: edits them .... Omega
  - Themes and EQ presets: makes tau-assets.bin ........ Omega

The plugin changes nothing until it has shown you the plan, and keeps a
backup of every file it renames.

By hand: python3 tools/sync_media.py MUSIC_DIR --core alfatreze.TAU --library
(tools in https://github.com/alfatreze/Tau-Alpha)


Updating TAU later never touches your music, index, covers, lyrics or meters.
It renews only the menu languages and the presets that come with TAU.

Guide and controls: https://github.com/alfatreze/Tau-Alpha
