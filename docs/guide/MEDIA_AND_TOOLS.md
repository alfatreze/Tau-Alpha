# Media and tools

How music, covers, themes, meters and cores get onto the Pocket's SD card. The tools are Python 3 scripts in `tools/`
(Pillow and numpy for the image tools); the companion app [Tau Omega](#tau-omega) does the same jobs with a window.
Describes TAU 0.9; checked against the tools and `fw2/` in B-1522.

Contents: [Card layout](#card-layout) · [sync_media.py](#sync_mediapy) · [Library index](#library-index-tau-librarytdb) ·
[Covers](#covers-tim1) · [Lyrics](#lyrics-tau-lyricsbin) · [Favorites and playlists](#favorites-and-playlists-tau-userbin) · [Meter bins](#meter-bins) · [tau-assets.bin](#tau-assetsbin) ·
[install_dev_core.py](#install_dev_corepy) · [Other tools](#other-tools) · [Tau Omega](#tau-omega)

## Card layout

| Path on the card | What it holds |
|---|---|
| `Cores/alfatreze.TAU/` | The core: `core.json`, `data.json`, `interact.json`, the bitstream (TAU Diagnostics has its own folder) |
| `Platforms/tau.json`, `Platforms/_images/tau.bin` | The core's entry in the Pocket menu |
| `Assets/tau/alfatreze.TAU/` | Files bound to this build: `tau.rom` (firmware), `tau-cold.bin` (cold image), `tau-loading.bin`, `tau-packs.bin` (shipped meters) |
| `Assets/tau/common/` | Shared by every TAU core: your music and playlists, `tau-library.tdb`, `tau-names.bin`, `<album>/tau-art/*.timg`, `tau-lyrics.bin`, the menu languages `tau-lang-*.bin` (from the release), optional `tau-assets.bin` and `tau-meters.bin` |
| `Settings/alfatreze.TAU/` | Settings the Pocket saves at Quit (delete to reset) |
| `Saves/tau/alfatreze.TAU/tau-meter-settings.bin` | Each meter's Configure settings (8,192 bytes, written by the Pocket) |
| `Saves/tau/alfatreze.TAU/tau-user.bin` | Favorites, your playlists, play counts, your own themes (131,072 bytes, written by the Pocket) |
| `Memories/Screenshots/` | Screenshots (Menu + Start) |

Data slots (`tools/tau_data_slots.py`): 1 `tau.rom`, 2 the track, 4 `tau-loading.bin`, 5 `tau-library.tdb`, 6 the cold
image, 7 covers (opened by name), 8 `tau-assets.bin`, 9 `tau-packs.bin`, 10 `tau-meters.bin`, 11 `tau-meter-settings.bin`,
12 `tau-user.bin`.

## sync_media.py

Copies music and playlists to the card for one or more TAU cores, makes them player-safe and verifies every file by
SHA-256 (exit status 1 if any check fails). `python3 tools/sync_media.py --help` lists every option.

```bash
python3 tools/sync_media.py MUSIC_DIR --core alfatreze.TAU --library     # copy, covers, index
python3 tools/sync_media.py MUSIC_DIR --core alfatreze.TAU --library --dry-run
```

Every TAU core of a release, Preview and Dev builds included, reads `Assets/tau/common/`, so one sync serves them all.

- Folders keep their names; audio (`.mp3`, `.flac`) and playlists (`.m3u`, `.m3u8`) are copied unchanged, and tags are
  never rewritten. A folder without a playlist gets a `playlist.m3u` (`--no-playlist` turns that off).
- **Names:** the Pocket opens paths as code page 437, so those characters are kept; any other character is
  transliterated, and playlists are rewritten to match. `--ascii-only` folds all non-ASCII; `--keep-names` changes nothing.
- **Covers:** written by default as `.timg` files (below); `--no-art-variants` turns that off.
- `--library` builds and verifies the index and the name sidecar `tau-names.bin` (the original names and tags where the
  index cannot show them; `--no-names` skips it).
- `--mirror` deletes files on the card that are not in the source; `--card PATH` picks the card (default `/Volumes/Pock`).

## Library index (tau-library.tdb)

Built by `tools/tau_library.py` from the folder as it is **on the card** (`--library` does this). It holds the artists,
albums, tracks, sort orders and playlists, with CRCs; the player never sorts strings itself. Limits: 16,384 tracks,
2,048 albums, 1,024 artists, 64 playlists. Format: [MEDIA_LIBRARY_0.4_SPEC.md](../specs/features/library/MEDIA_LIBRARY_0.4_SPEC.md).

```bash
python3 tools/tau_library.py build COMMON_DIR [--playlists] [--out FILE]
python3 tools/tau_library.py verify INDEX [--root COMMON_DIR]
python3 tools/tau_library.py report INDEX
```

Rebuild it whenever the music changes; an index from another card or folder is wrong. **These scripts do not move favorites
and play counts to the new index** (see [below](#favorites-and-playlists-tau-userbin)); Tau Omega 0.6.9 or newer does.

## Covers (TIM1)

The player shows only a pre-scaled cover, `<album>/tau-art/cover_128.pal256.timg` (`TIM1`, 256-colour palette, up to
128 px on the long side), drawn by the engine's palette blit. It has no JPEG decoder. `sync_media.py` makes the file from
`--cover FILE`, else a cover image in the folder (`cover.jpg`, `folder.jpg`, `front.jpg`, `cover-*`), else the art
embedded in the first track that has any, else the largest image nearby. A track whose album has no `.timg` shows a
placeholder. Format: [IMAGE_FORMATS.md](../specs/reference/IMAGE_FORMATS.md); encoder and decoder: `tools/tau_image.py`.

## Lyrics (tau-lyrics.bin)

`tools/tau_lyrics.py` collects the words that are already with your music into one file, for the Lyrics meter. For each track it
takes `<track name>.lrc`, else `<track name>.txt`, else the track's own tag (MP3 `USLT`, FLAC `LYRICS` or `UNSYNCEDLYRICS`). It
downloads nothing. Run it after the index is built, and again when music or words change:

```bash
python3 tools/tau_lyrics.py build COMMON_DIR [--dry-run]
python3 tools/tau_lyrics.py dump tau-lyrics.bin
```

At most 400 lines and 16 KiB a track; words that are mostly outside the Latin alphabet are left out and listed. Format:
[LYRICS_FILE.md](../specs/reference/LYRICS_FILE.md).

## Favorites and playlists (tau-user.bin)

The Pocket keeps one `tau-user.bin` for each TAU core. Favorites and play counts are stored by position in the library index,
so they have to be moved when the index is rebuilt. Tau Omega does that by itself. By hand, keep a copy of the old index and of
the file, then:

```bash
python3 tools/user_state.py tau-user.bin                                            # what it holds
python3 tools/user_state.py rebase tau-user.bin OLD.tdb NEW.tdb tau-user-new.bin    # move it to the new index
```

Playlists are stored by track and need no move. Format and the rules for editing it:
[USER_STATE_FILE_SPEC.md](../specs/features/build-release/USER_STATE_FILE_SPEC.md).

## Meter bins

- **`tau-packs.bin`** (slot 9) holds the meters that ship with the core. It is part of the release and lives in the
  core's own folder. Format: [TAU_PACKS_FORMAT.md](../specs/reference/TAU_PACKS_FORMAT.md).
- **`tau-meters.bin`** (slot 10, `Assets/tau/common/`) is **your** optional file of up to 64 meters. No release contains
  it and `tools/install_dev_core.py` never replaces it. When it is valid it replaces the shipped list; otherwise the shipped
  meters are used. Delete it to go back to them. Make it with Tau Omega or with
  `tools/meter_package.py compose OUT.bin PACKAGE.tmeter...` (`verify FILE` checks a package; Winamp Bars must be
  included). Format: [EXTERNAL_METERS_SPEC.md](../specs/features/meters/EXTERNAL_METERS_SPEC.md).
- **Writing a meter:** the SDK in `sdk/` builds a `.tmeter` from a few lines of C and tests it on your computer; start
  with [sdk/docs/GETTING_STARTED.md](../../sdk/docs/GETTING_STARTED.md). A meter runs with full access to the player
  ([sdk/docs/TRUST.md](../../sdk/docs/TRUST.md)).

## tau-assets.bin

An optional `Assets/tau/common/tau-assets.bin` (slot 8, container `TAUA`) adds up to four themes to the 20 built in and those made on the Pocket (`THEM` section),
meter presets (`METR`) and Halcyon EQ presets (`PRST`, written by Tau Omega). Every CRC is checked; a bad file leaves the
built-ins.

```bash
python3 tools/tau_assets.py pack themes/user_examples/sunset.json -o tau-assets.bin [--meters meters.json]
python3 tools/tau_assets.py dump tau-assets.bin
```

A theme from the card has one accent colour in 0.9, taken from the file. Format:
[THEME_FILE_FORMAT.md](../specs/reference/THEME_FILE_FORMAT.md). The built-in themes come from `themes/set/builtin.json` through
`tools/theme_set.py`.

## install_dev_core.py

Installs a packaged core following [CARD_INSTALL_PROCEDURE.md](../project/CARD_INSTALL_PROCEDURE.md): verified backup,
copy with SHA-256 check, optional media carry-over and library rebuild, removal of superseded cores, clearing the Pocket's
catalog caches, eject. **It is a dry run unless `--yes` is given.**

```bash
python3 tools/install_dev_core.py PACKAGE_DIR --card /Volumes/Pock --remove "alfatreze.TAU DEV 252"        # dry run
```

Other options: `--carry-from`, `--assets`, `--replace`, `--allow-release`, `--compat`, `--backup-dir`, `--backup-media`,
`--stage`, `--no-eject`. Release cores are never touched without `--allow-release`. Packages are made by
`tools/package_dev_build.py` (test cores) and `tools/make_release.py --player2` (releases).

## Other tools

| Tool | Use |
|---|---|
| `tools/decode_tau_suite.py` | Decode a Report screenshot (`--grid`) or other report forms |
| `tools/tau_image.py` | The TIM1 encoder and decoder |
| `tools/name_matrix.py` | The accented-name test set for the Check's NAME MATRIX row |
| `tools/meter_package.py` | `.tmeter` packages: `pack`, `verify`, `compose` |
| `tools/theme_set.py`, `tools/tau_assets.py` | Built-in themes and the `tau-assets.bin` container |
| `tools/build_lang.py` | The menu language files `tau-lang-*.bin` |

## Tau Omega

Tau Omega is a separate desktop app (its own repository) that syncs music and the library to the card, writes covers,
lyrics, meter bins and EQ presets, shows and edits favorites and playlists, manages cores and decodes reports. TAU 0.9 needs
**0.6.9 or newer**. The **TAU Library** plugin for Pocket Sync does a smaller part of it: library, names, covers and lyrics. The two projects share only documented formats
([CROSS_PROJECT_INTERFACE.md](../project/CROSS_PROJECT_INTERFACE.md)).
