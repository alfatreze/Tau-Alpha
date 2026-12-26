# Changelog

What changed in each release, newest first. Lines starting `- Omega:` are copied into the release's `tau-compat.json` notes for Tau Omega.

## v0.9.0 — 26 December 2026

Your music, your way: favorites, playlists you can edit on the Pocket, a queue, a real 16:9 picture on the TV, new themes, lyrics and 13 languages. It has a new bitstream and needs **Tau Omega 0.6.9 or newer**. Two zips again: **TAU** and **TAU Diagnostics**.

### New
- **On the TV.** In the Dock, TAU now draws a true 16:9 picture. Now Playing has three layouts there (Settings > APPEARANCE > DOCKED VIEW): SIDE BY SIDE, BIG COVER and FULL WIDTH. Meters fill the screen. The Pocket's own screen looks as before.
- **Favorites.** Select + A stars the playing track, Select + X a track in the library. They have their own list.
- **Playlists you can edit on the Pocket.** Make them, name them, add, reorder and remove tracks, rename and delete, all without a computer: up to 32, next to the ones you sync (those are changed on the computer). Names are typed on a full keyboard or a phone pad.
- **Up next.** Press X on a track, album or playlist to play it next or add it to the queue. L or R in the library shows what is coming; you can sort it, or save it as a playlist.
- **Recent and Most played.** Two new lists in the library; About shows how much you listened.
- **A new library page.** It shows what is playing at the top, with its cover, and counts and icons for everything below.
- **20 new themes** after the colours of the Pocket and older handhelds, each in dark and light with its own accents. DMG and CLASSIC GB redraw album covers in their shades. **MY THEMES** lets you make up to eight of your own on the Pocket.
- **Lyrics,** a new meter: the words of the song, with the line being sung lit up. They come from `.lrc` or `.txt` files next to your music or from the tags; nothing is downloaded.
- **Crossfeed** for headphones (Settings > AUDIO), in three strengths.
- **13 languages** for the menus: English, Japanese, Chinese, French, German, Spanish, Italian, Portuguese, Dutch, Swedish, Danish, Norwegian and Finnish. The translations were made by a computer and not yet checked by native speakers; corrections are welcome.

### Improved
- **Themes and meters are picked from pictures.** Y switches to a list.
- **Layered Wave** is lower in fullscreen, so it is easier to look at.
- **Seeking in fullscreen** shows where you started, where you will land, and the times.
- **Playlist names** can have 63 characters (31 before).
- **CONTROLS, Help and the Pocket's own button list** are complete and correct again.

### Good to know
- **Pick your theme again.** The themes are new, so the theme and accent of 0.8 do not carry over; OCEAN is gone. Your other settings, your music and your library do.
- **Quit TAU before you take the card out.** The Pocket saves favorites, playlists and play counts when you quit or switch it off.
- **Sync with Tau Omega 0.6.9 or newer.** An older version makes a library that favorites and play counts do not follow.
- Omega: `min_omega` is 0.6.9. The bitstream is `CORE_VERSION` 4D50331C (revision 28) and `video.json` has two scaler modes, 400x360 for the Pocket and 640x360 for the Dock.
- Omega: new user file `Saves/<platform>/<core folder>/tau-user.bin` (data slot 12, exactly 131,072 bytes: favorites, play counts, playlists, the user's themes). The Pocket creates and writes it; a package must never replace it.
- Omega: new files in `Assets/tau/common/`: `tau-lang-*.bin` and `tau-lang-OFL.txt` (in the release) and the optional `tau-lyrics.bin` (user data).
- Omega: meter packs now declare ABI 1.4. It adds no call: a pack that declares it takes a box wider than 400 pixels. Packs that declare 1.3 or lower keep working and stay 400 wide in the Dock. TAU 0.8.0 and older refuse a pack that declares 1.4.

## v0.8.0 — 20 December 2026

### New
- **A new, faster MP3 decoder, Mera.** Written for TAU; it is the only MP3 decoder in this build.
- **Scrub seek.** Hold Left or Right to move through the track; the speed climbs with the length of the track and the player seeks once when you let go. A short hold jumps by SEEK STEP (10, 30, 60 or 120 s), capped at one eighth of the track so a short track does not jump most of its length.
- **Cue sheets and chapters.** FLAC and MP3 files with an external `.cue`, a FLAC cue sheet or ID3 chapters play as separate tracks or chapters. The library shows a CHAPTERS page (Y on a chapter track, Start+Y in Now Playing).
- **Exact seeks in variable-bitrate MP3 files.** The library builder writes a seek table into the library index (about 7 KB per hour of audio); the MP3 files are not changed. Rebuild the index (`tools/tau_library.py build` or `tools/sync_media.py --library`) to get it; without it seeks work as before.
- **Sleep and exact resume.** The Pocket's sleep now keeps the track, the position, the queue, the volume and the tempo, and the player continues where it was after waking.
- **A rewritten graphics engine (Talos v2) and system core.** Licensed under Apache-2.0 from this release (earlier releases stay MIT).

### Improved
- Omega: the library index may now carry an optional `TSEK` section after the marks section (index version 1 or 2 readers ignore it). Tau Omega 0.6.8 and later write and validate it; an index rebuilt by an older Omega or by Pocket Sync 0.4.0 has none, and VBR seeks then use the old estimate.
- Omega: `min_omega` is 0.6.8 (Omega 0.6.1 to 0.6.7 refuse the zips because of `NOTICE.md` at the zip root).

## v0.7.5 — 23 November 2026

### New
- **Every meter keeps its own settings.** Change a parameter in any meter's Configure page and it is still there after you quit, power off or restart: not just two meters any more, every meter you tune, up to 64. The settings live in one small file, `Saves/tau/alfatreze.TAU/tau-meter-settings.bin`, that the Pocket creates and writes by itself; never edit it (deleting it only puts the meters back to their defaults; a file of the wrong size makes the Pocket stop with "Error in framework file id [11] size bad": delete it). TAU Diagnostics keeps its own file.
- **A METERS menu.** The list of meters has moved out of Settings > Appearance to its own entry in the main menu, directly below APPEARANCE. It opens on the meter that is on screen, scrolls (with a position like "12 / 64") and shows a small gear on every meter you can configure. **A** picks a meter, **X** opens its Configure page, even for a meter that is not the one playing (it shows live in the preview, and leaving brings back the one you chose). A meter that needs a newer TAU is shown greyed and cannot be picked.
- **More than seven meters.** TAU can read one optional file of extra meters, `Assets/tau/common/tau-meters.bin` (up to 64 meters), that you put on the card; it is never part of an update, and without it TAU uses the seven meters it ships with. Which app builds that file is up to Tau Omega's own release notes.
- **Safe start.** If the player resets or hangs while a meter is on screen, the next start begins on Winamp Bars instead of the same meter, and the meter you chose is only remembered after it has run cleanly for a few seconds. A meter you add is never chosen by itself.
- **Settings file status on the About page.** A new row, SETTINGS FILE, says whether the file is in use ("ON: SAVED WHEN YOU QUIT") or why not ("NEWER VERSION: NOT USED", "NOT LOADED: 2 METERS ONLY", "NOT AVAILABLE: 2 METERS ONLY"; the last two mean only two meters keep their tuning, as before).
- **Anyone can build a meter.** The meter SDK and its template are public (https://github.com/alfatreze/tau-alpha-meter-sdk), with the seven shipped meters as examples in https://github.com/alfatreze/tau-alpha-meters. A meter is one `.tmeter` file.

### Improved
- **Meter presets are listed reliably.** Configure > Preset could show only DEFAULT even though the preset files were on the card (one busy moment or one failed read at the time you picked the meter was never retried); they are looked up again when you open Configure.
- **Meters load when you pick them.** TAU reads the meter list at start and loads only the meter on screen (about 20 ms typically on a Pocket), instead of keeping every meter's code ready.
- **The meter you chose is remembered by its identity**, so adding, removing or reordering meters never changes which one is selected.
- **The platform category is `Media`** (it was `Media Players`), so TAU sits with the other media apps in the Pocket's core list. The old group disappears when you update.
- Omega: new optional user file `Assets/tau/common/tau-meters.bin` (data slot 10, a `TPKB` version 2 bin of up to 64 meters, never in a release zip). A core reads it if and only if its `tau-compat.json` `layout` has the `role` user, `slot` 10 entry for it (its `format` says what it reads); no entry means the core ignores the file. `tau-packs.bin` is a v2 bin now, and `persist_layout` is 2.
- Omega: new user file `Saves/<platform>/<core folder>/tau-meter-settings.bin` (data slot 11: exactly 8,192 bytes, `TMSF` version 1, two generations with a CRC; each core keeps its own). The Pocket writes it at Quit and at power-off, so it is the user's state: **never overwrite, edit or delete it, and keep it across updates and reinstalls of the same core folder**. **No seed is needed and none is shipped**: the slot has parameters `0x22` and the firmware sets the slot's size entry, so the Pocket creates the file at the first edit (hardware-confirmed, `docs/project/DECISIONS.md` D-M27). `tau-compat.json` lists it as role `user`, slot 11, `seed: false`, format `TMSF` v1 with `bytes` 8192, and `requires_omega.meter_settings_version` (1) is stated only for a release that has it. A reader that knows version 1 may read it; a file of a newer version must be left alone. Reader reference and golden vectors: `tools/meter_settings.py`, `docs/research/meter_settings/`.
- Omega: the platform category of Tau's `Platforms/<platform>.json` changes from `Media Players` to `Media` (the owner groups his media apps there). A tool that matches the category by text must accept both.

## v0.7.1 — 11 November 2026

The same player as v0.7.0 with one addition: a link for Pocket Sync users. Same bitstream, no new Tau Omega needed.

### New
- **Pocket Sync suggests the TAU Library plugin.** In Pocket Sync (7.1 or newer), TAU's info window now offers a plugin that rebuilds your library, name list and album covers from the music on the card, and can rename names the Pocket can't open. It is a separate download from its own page.
- Omega: only `updaters.json` is new, in each core's folder (`Cores/alfatreze.TAU/` and `Cores/alfatreze.TAU Diagnostics/`; a `plugins` link for Pocket Sync, owned by the core, optional); no change to the bitstream, firmware, persist ids (`persist_layout` 1), packs or data slots since v0.7.0; `min_omega` stays 0.6.0.

## v0.7.0 — 8 November 2026

The meters release: new meters, presets you can edit, and music with accents and other alphabets. Needs the matching new bitstream and **Tau Omega 0.6.0 or newer**. Two zips again: **TAU** and **TAU Diagnostics**.

### New
- **Accents and other alphabets.** Songs, albums and folders with accents (Café, Straße, Björk) now work and show properly. Names the Pocket's font can't draw (Cyrillic, Greek, Japanese...) show in Latin letters instead of "?", and the original name is kept next to them. Tau Omega and the repository tools follow the same rules.
- **Meter presets live on the card.** Every meter has factory presets; pick one with Select+X. Tau Omega can edit, add and remove them, and TAU remembers your choice.
- **Sound Map**, a new meter: it draws the stereo field and the character of the sound (loudness, balance, brightness).
- **Waterfall Grid**, a new meter: a grid of small cells showing the spectrum scrolling by.
- **About page.** A short page with the version, your card and library, and what is playing, instead of the long technical table. The full table, Check and test menus are in **TAU Diagnostics**. Select+Start still saves a support report picture.

### Improved
- **Layered Wave:** tapered edges with a choice of curves, Direction, Head and Tail length, a SCROLL view, and a guard that keeps it from overloading the player.
- **Waterfall:** a sideways spectrogram, colour maps and a sparkle effect; it fills its box.
- **Meters are smoother** (faster graphics memory), and a meter that hangs is switched off instead of freezing the player.
- **Now Playing:** long titles scroll instead of being cut off; the first tag shows the Halcyon preset.
- **Settings are remembered better:** your meter, preset per meter, last played track and colour come back after a restart, and settings from older versions are carried over.

### Bug fixes
- Accented folder names no longer end in "No playable tracks".
- Fixed a crash in the library tool on a ReplayGain peak of 2.0 or more.
- Fixed purple icons after a Check, and a false "Track changes" Check failure.

### Technical
- New SDRAM controller and graphics engine (hardware fence, burst copy); the old path is removed.
- Meters are loadable packs (`tau-packs.bin`) with cycle limits, three strikes and a 300 ms hardware watchdog.
- Settings are stored by area and migrated automatically; wall clock and extra counters for support.
- Every meter also builds as WebAssembly for Tau Omega's Meter Lab.
- **Known:** Japanese and Chinese names show as Latin letters (no CJK font yet); Shift-JIS tags are not detected; tempo above 1.75x still clicks.
- Omega: needs 0.6.0 (`min_omega`); persist layout v2 (`persist_layout`, fixtures in `docs/research/persist_layout/`); meter presets are files in `Assets/tau/common/tau-presets/<meter id>/` (the user's once an index exists); `tau-names.json` and `tau-names.bin` are new optional generated files; card names follow `docs/specs/reference/CARD_NAME_RULES.md`; leave `tau-packs.bin` alone; `TAU Diagnostics` is back.

## v0.6.1 — 21 October 2026

A small release that makes the card setup clearer and meets the openFPGA Library's requirements.

- **Fallback screens.** When TAU has no usable library it now says so instead of showing an empty player: no library file, a library that can't be read (with its error code), an empty library, or a library whose track files aren't on the card. Each one shows the Tau Omega address (github.com/alfatreze/Tau-Omega) and what to do. A opens Help.
- **Menu > HELP.** Three pages: adding music with Tau Omega (Mac, Windows and Linux), where things are on the card, and the Python alternative from the repository (`tools/sync_media.py`), with pointers to the Tau Omega help and `docs/guide/MEDIA_AND_TOOLS.md`.
- **Core details.** `core.json` now carries the repository URL (an openFPGA Library requirement) and a description that says music is synced with Tau Omega or the repo's tools; the About screen (`info.txt`) explains the card setup.
- Omega: nothing changed in the files or persist ids since v0.6.0; the core's description and url fields are new.

## v0.6.0 — 17 October 2026

The first release on the **Stable** channel of the new scheme: **TAU** (Player 2) on platform `tau`, replacing the TAU core of v0.5.0. Player 2 is a rewrite of the player firmware (fw2/); the diagnostics (Info, Check, report grids) are
part of it, so there is no separate Diagnostics core any more (remove `TAU_DIAGNOSTIC` / `TAU Diagnostics` / `TAU Preview` cores from older installs). Needs the matching new bitstream (writable font memory, CORE_VERSION rev 27).
Everything in v0.6.0-preview.1 and preview.2 is included: Halcyon EQ as the only EQ, 192 KB RAM and 66.667 MHz clock, hardware MP3 window and FLAC LPC units, FLAC Rice fast path, dB volume with ReplayGain, audiobook tempo,
gapless FLAC, the Cymo resampler, the pixel-grid report codes and the full-version splash.

- **New now-playing screen** laid out after the Figma frames: cover top left, SMOOTH / format tags, title, artist, album, a full-width meter, progress bar with elapsed, track n/m and total, and a bottom bar with the Select and Start hints and repeat, shuffle and volume icons (the 14-pixel player icons). The no-track state shows a note icon and "SELECT A TRACK".
- **Settings > CONTROLS** lists every button and combination, with the player icons.
- **Fonts.** Tamzen Regular is the default; Tamzen Bold, Space Grotesk SemiBold and Bold are in Settings > Appearance > FONT (saved). Latin-1 accented text works; Japanese is not supported yet.
- **Speed and Time Stretch.** SPEED (varispeed) and TEMPO (pitch-preserving, MP3 only) are separate rows with their own speed lists; Normal only has 1.0x. FLAC plays at 1.00x only.
- **Meters.** Double-buffered, flicker-free redraws, the Winamp Scope trail fades by alpha blend, Settings pages cross-fade, presets (Select+X) and a Configure page with colour pickers, experimental Layered Wave options, saved tuned values and a code export; presets can be replaced from the METR section of tau-assets.bin.
- **Diagnostics** (Settings > Diagnostics): runtime toggles and the audio tests in Check, plus FONT MEMORY and ICONS rows.
- **Known:** seek acceleration while holding is untested; tempo above 1.75x still clicks; font sizes and icon use need more tuning (0.7).
- Omega: persist id 29 (meter presets) and word 18 bits 20-22 (font) are new since v0.6.0-preview.1; ids 20-23 carry the saved meter tuning; the Diagnostics core is no longer shipped.

## v0.6.0-preview.2 — 17 October 2026

**Player 2.** The player firmware is rewritten (fw2/) and ships as one core, **TAU Preview**, which includes the diagnostics (Info, Check, report grids). The old Diagnostics core of preview.1 is not
replaced: remove it. Needs the matching new bitstream (writable font memory, CORE_VERSION rev 27); the firmware refuses an older one.

- **Fonts.** Tamzen Regular is the default; Tamzen Bold, Space Grotesk SemiBold and Bold are in Settings > Appearance > FONT (saved). Latin-1 accented text works; Japanese is not supported yet. Fonts live in the cold image and are loaded into a new writable font memory.
- **Icons.** A 14-icon player strip is loaded and drawn through the palette blit (not yet used by the screens: transport icons still use the drawn ones; this comes in 0.7).
- **Speed and Time Stretch.** SPEED (varispeed) and TEMPO (pitch-preserving, MP3 only) are separate rows, each with its own speed list; Normal only has 1.0x. FLAC plays at 1.00x only.
- **FLAC** uses the new decoder (the old one is retired); gapless FLAC verified with a 1 kHz tone.
- **Meters.** Double-buffered, flicker-free redraws (Chladni and Layered Wave compose off screen), the Winamp Scope trail fades by alpha blend, Settings pages cross-fade, presets (Select+X) and a Configure page with colour pickers, experimental Layered Wave options, saved tuned values and a QR/grid export of a tuned config; presets can be replaced from the METR section of tau-assets.bin (also over 4 KiB).
- **Audio diagnostics are back:** runtime toggles under Diagnostics and the audio tests in Check (plus FONT MEMORY and ICONS rows).
- **Known:** seek acceleration while holding is untested; tempo above 1.75x still clicks; font sizes and icon use need more tuning (0.7).
- Omega: persist id 29 (meter presets) and word 18 bits 20-22 (font) are new; the card layout is unchanged from preview.1 except that `TAU Preview Diagnostics` is no longer shipped.

## v0.6.0-preview.1 — 9 October 2026

First release on the new channel scheme. **TAU Preview** and **TAU Preview Diagnostics** install beside your existing TAU (they have their own entries in the Select Core list and read the music, covers
and theme file already on your card, so nothing is copied twice). Each core shows its full version on the splash and under Menu > Info. The next alpha of the 0.6.0 line, `v0.6.0-alpha.4`, was never published: everything in it is in this release too (listed below it).

- **Halcyon EQ replaces the old equalizer.** The fixed-preset EQ (eight presets) is removed from the hardware and the firmware. Settings > Audio > HALCYON EQ opens the full page (response
  curve, six sliders, presets in the header: Up from the first slider selects the preset area, Left/Right change it); **Y** steps the Halcyon preset. Your saved EQ choice is now the Halcyon
  preset. Needs the matching new bitstream (older ones show NO UNIT and play without an EQ).
- **No more flutter on the EQ, and a softer preset change.** The engine's sample clock is exact now (the 30 Hz flutter on every non-flat setting is gone) and stereo pairs can no longer
  tear. A preset change fades the sound down and up over about 16 ms (it was about 5 ms and could pop). The same fade is used by the Cymo resampler and 16-bit output switches in the Diagnostic Build.
- **Audiobook tempo (MP3, Settings > Playback > TEMPO) is in the normal core now**, not only the Diagnostic Build. It keeps the pitch and is clean to about 1.50x; at 1.75x there are still occasional clicks (known, being worked on).
- **Report codes are the pixel grid only** (Check, Info export): the QR code encoder is removed to free memory; press X on a report to switch between the robust and the lossless grid. Tau Omega
  reads the grid.
- **Info page export in the normal core** (A on Menu > Info shows every Info row as a report code).
- **Smaller:** the hardware gain stage no longer pops when switched off after a track start; ReplayGain, dB volume and the rest of alpha.4 are unchanged.
- **Diagnostic Build:** Diagnostics are a build-time register now (smaller builds can drop pieces); the Info page's I2S JITTER average wraps after about a minute of playback (cosmetic). `Track changes`
  still fails in Check (a test issue).
- **Installing:** use Tau Omega or copy the zips to the card root; the files that belong to a core now live in that core's own folder, so a Preview and a Stable core can never overwrite each other.
- Omega: the tau-compat.json of this release describes the new per-core file layout; the persisted EQ choice (id 16) now holds the Halcyon preset, and ids 20-23 keep carrying the report as before.

## v0.6.0-alpha.4 — 7 October 2026

- **Simpler menu.** The Settings group is gone: Diagnostics (Diagnostic Build only) and Info are now on the main menu, with Info always last.
- **Volume is a dB taper with a click-free ramp** (100 positions over 60 dB); hold Up/Down repeats the volume. Saved
  volumes sound quieter than before (same number, different loudness); the default is higher to compensate.
- **ReplayGain** (Off / Track / Album) under Settings > Audio, reading ID3 and FLAC tags, attenuate-only. The setting
  now saves correctly and the row is shown in the menu.
- **FLAC 24-bit files are rounded, not truncated**, when reduced to 16 bits (removes a small DC offset and distortion).
- **Cymo resampler** and the 16-bit output switch toggle without a level step (Diagnostic Build); hardware gain stage
  and 24-bit EQ coefficient groundwork are in the firmware as probes that stay off on this bitstream.
- **Report codes** (Check, Info) are shown as a pixel grid by default, with the QR code one press away.
- **Diagnostic Build:** gap-latency and hardware-gain Info rows, MP3 LAME gapless tag parsing, Halcyon EQ data format
  and tools (not active), more Check measurements. `Track changes` still fails in Check (a test issue).
- **Info page export in the normal core.** Press A on Menu > Info to show every Info row as a report code (pixel grid, X for the QR code), as the Diagnostic Build already did.
- **Audiobook tempo** (MP3 only, Settings > Playback > TEMPO) is now in the Diagnostic Build; it works to about 1.75x and clicks at 2.00x.
- The bitstream is the same as alpha.3 (no hardware changes).

## v0.6.0-alpha.3 — 4 October 2026

- **MP3 playback uses much less CPU.** On a stereo MP3 at 1.00x the processor was busy 55% of the time; it is now
  44%. Two firmware changes: the hardware synthesis-window unit now works while the CPU runs the next slot's
  software transform (the CPU used to wait for it), and audio samples are pushed to the output FIFO in bursts
  instead of one status check per sample. Output is sample-for-sample identical (checked against the old path on
  the host); the extra headroom goes to meters, speed changes and the UI. The bitstream is the same as alpha.2.
- **Diagnostic Build: stress tests no longer fill the screen with noise.** The SDRAM stress pump overlapped the
  second display buffer used by the double-buffered UI; it now works on memory nothing else uses.
- **Diagnostic Build: new report and measurement tools.** Check and the Info page can show their report as a pixel
  grid as well as a QR code, and the Check report now includes CPU load over the audio window and where the time
  goes (decode, meters, sample push).
- **Release tooling.** Packaging now refuses a firmware that the bitstream would refuse at boot (the cause of the
  alpha.1 normal core not starting).
- **Known limits.** `Track changes` still fails in the Diagnostic Build's Check (a test issue). Audiobook tempo is
  built but not in this release.

## v0.6.0-alpha.2 — 4 October 2026

- **FLAC decodes much faster.** The residual (Rice) decoding was rewritten around a 32-bit window with an
  inline leading-zero count. On a hard 48 kHz stereo file (415 kbps) the CPU went from fully busy (0% idle,
  12 FIFO stalls in 30 s) to 45% idle with none. Output is bit-identical to before (checked on random
  streams and on eight real files, including a 96 kHz 24-bit one). Speed changes remain MP3 only.
- **Layered Wave meter**, a new nested-envelope meter, plus fixes for meter flicker and for the Configure
  screen; Settings and fullscreen meters no longer steal time from the audio.
- **Start opens Settings** (on release), **Start+Y** jumps to Meter > Configure; **hold Up/Down repeats the
  volume**; the speed list goes up to 2.00x for MP3.
- **Better diagnostics.** A HEADROOM row on the Info page (idle CPU, worst second, projected maximum speed),
  a library-file-missing screen, CPU LOAD and fullscreen label fixes. The Diagnostic Build also counts every
  FIFO stall and reports the heap peak in Check.
- **Audio hand-off fix (bitstream).** The resampler's input hand-off no longer repeats or drops samples
  (hardware-confirmed); the resampler is on by default only in the Diagnostic Build, for 44.1 kHz files at
  1.00x.
- **Cover and splash colours fixed.** Cover art and the meter previews had their palette shifted by one
  slot (a hardware write-address skew); the hardware now writes the right slot and the firmware detects
  which behaviour it is on. The boot splash uses a 256-colour palette. Meter previews now draw correctly in
  both display buffers, and the embedded-JPEG cover fallback uses less on-chip RAM.
- **Known limits.** `Track changes` still fails in the Diagnostic Build's Check (a test issue). Audiobook
  tempo is built but not in this release.

## v0.6.0-alpha.1 — 30 September 2026

- **FLAC decoding on hardware.** Like MP3's synthesis filterbank in v0.5.0, FLAC's LPC/FIXED sample
  reconstruction (the largest single share of FLAC decode cost) now runs in the FPGA, bit-exact with the
  software version and falling back to it if the unit ever disagrees.
- **More on-chip memory and a faster clock.** The CPU's on-chip RAM was reorganised (freeing 64 KB) and the
  system clock raised from 60 to 66.667 MHz -- both built and closed together on real hardware with real
  timing margin, and firmware now fits the smaller RAM comfortably (15.8 KB of free heap to spare).
- **Settings persist properly.** Theme and Dark/Light mode are now remembered across a restart (previously
  reset every time); two leftover "Load Audio File" / "Load Playlist" actions from the old playlist mode
  are gone from Core Settings.
- **Meter fixes.** Fullscreen Winamp Bars no longer clip at 127 rows -- the hardware field behind them was
  widened. Winamp Scope's fade trail no longer accumulates into a solid smear on repeated use. The
  Chladni-pattern meter no longer goes blank after leaving Settings, fullscreen or the Configure page. All
  four live-preview meters (Bars, Scope, Chladni, VU Master) now animate correctly on the Configure page
  instead of freezing. The MASTER VU meter, listed since v0.5.0 but never actually wired in, now works.
- **Smoother menu transitions.** Settings menu changes now cross-fade using the display hardware's own
  alpha blend instead of a software colour trick.
- **Known limits.** `Track changes` still fails in the Diagnostic Build's Check (a test issue, playback is
  unaffected; carried over from v0.5.0). Meter preset choices (not theme/mode) still reset on restart --
  there is persistence storage to spare, but the display file's own hard 16-entry cap left them out of
  this round. Speeds above 1.20x remain Diagnostic Build only.

## v0.5.0 — 27 September 2026

- **Themes.** Settings > Appearance has a THEME and a MODE row. Two built-in themes (TAU and OCEAN), each in Dark and Light,
  and the accent colour palette now matches its reference colours (the old values were wrong in green and blue). Text stays
  crisp in Light mode: the display hardware has a second text-weight table for it. Extra themes can be loaded from a
  `tau-assets.bin` file beside the music (format: `docs/specs/features/settings-ui/THEME_FILE_FORMAT.md`); Info shows THEME FILE and METER FILE. The
  chosen theme and mode are not remembered across a restart yet.
- **Faster covers.** A pre-scaled cover file (`tau-art/cover_128.pal256.timg`, written by `tools/sync_media.py --art-variants`)
  shows an album's cover in about 90 ms instead of decoding the embedded JPEG (2.6 to 15.8 s). Albums without one still use
  the embedded cover. The sync tool now finds covers in MP3 and FLAC tags and, failing that, any image in the album folder.
- **MP3 decoding on hardware.** The synthesis-window stage of the MP3 decoder (the largest single cost) now runs in the
  FPGA, bit-exact with the software version and falling back to it if the unit ever disagrees. Result: much more headroom;
  playback stays clean at speeds that used to stutter, and the visualisers get more of the CPU.
- **Meters.** Winamp Bars and Winamp Scope with a Configure page (Settings > Appearance > METER: CONFIGURE: presets, band
  count, easing, peak caps), a Chladni-pattern meter (with a fullscreen view: Select+Y, presets on Select+X), hardware level
  and spectrum measurement, and a waterfall and waveform that follow the theme. Bars resume after a menu closes (a stuck
  yield could freeze them). Meter settings are not remembered across a restart yet.
- **Menus.** Full-screen menus with a persistent action bar; text on them now sits directly on the page instead of on grey
  boxes. Start closes any menu from any depth.
- **Under the hood.** Hardware-assisted drawing (blit engine, rounded rectangles, palette blits), tear-free meter drawing
  (waits for the display beam), more free on-chip memory (49.7 KB free in the release build; the 64 KB RAM shrink is built
  and fit-proven but not in this release, since the firmware does not fit it yet). New
  developer tooling is documented in the repository; the Diagnostic Build gained Meter Sweep, Info export by QR code and
  more Check tests.
- **Known limits.** `Track changes` still fails in the Diagnostic Build's Check (a test issue, playback is unaffected). The
  release and diagnostic builds may restore the last track differently after a restart. Speeds above 1.20x are Diagnostic
  Build only for now.

## v0.4.0 — 22 September 2026

- **Media library.** Point the sync tool at your music (`tools/sync_media.py --library`) and Select opens a
  browsable library instead of a plain playlist: Artists, Albums, Tracks and Shuffle All, playlists carried over
  from your `.m3u` files, and history that resumes what you were playing (loaded, not started) after a restart.
  A library is entirely optional; without one the player works exactly as before (now called Legacy Playlist Mode,
  explained under Settings > How it works).
- **More free memory.** Cold, less-time-critical code (the settings menus, the library browser, the playlist
  overlay, the loading screen, and cover-art handling) now runs from the Pocket's PSRAM instead of sitting
  permanently in on-chip memory, the same way the album-art buffer already did. This roughly quadruples the
  player's free memory with no change to playback; a bitstream without PSRAM instruction support falls back
  cleanly (no library, no menus, single-file playback still works).
- **Left and Right are consistent everywhere.** In every menu, list and the playlist, Right now opens or selects
  (like A) and Left goes back (like B); on a switch or the Volume row they still change the value. Previously
  Left/Right in the settings menus and the playlist paged through the list, which on a short list looked like it
  jumped to the start or end; that paging moved to the shoulder buttons (L/R) in the playlist.
- **Menus scroll continuously** on a held Up/Down, matching the playlist and library lists (previously one tap
  moved one row).
- **Fixed:** Left/Right in the settings menus (including Volume) briefly seeked the currently playing track
  instead of only changing the setting. Also fixed: album art could go blank after changing tracks within an
  album, and a track change while browsing a library could report "no playlist" instead of skipping.
- **Playlist list restyled** to match the settings and library rows (taller, centred, the same selection style)
  instead of the older, denser list look.
- A separate Diagnostic Build (`alfatreze.TAU_DIAGNOSTIC`) ships as before, with the library, the developer test
  menus, and a new one-button **Check** (Settings > Diagnostics > Check): a self-test with a plain-language
  result, a QR code carrying the full report, and longer soak profiles for testers. It is not in the normal
  release.

## v0.3.0 — 21 September 2026

- **PSRAM support.** The bitstream now drives the Pocket's PSRAM chips as a second memory area
  (32 MiB, checked on every start). The album-art working buffer (about 11 KiB) moved there,
  which leaves about 11 KiB more free memory in the player. Validated with a 1,000-pass
  window soak (1.05 billion checks, zero failures) and a 30-minute stress soak on real playback
  with no late underruns.
- **New platform artwork** for the core in the Pocket's menu.
- **Speed list, meter previews and the settings menu** from the 0.2 releases are unchanged.
- **A separate Diagnostic Build** (`alfatreze.TAU_DIAGNOSTIC`, its own zip) is released with every version:
  the same player and FPGA design with the Tests, Stress and All Speeds menus switched on. The README now
  explains what the diagnostics are for and how to send results.
- Known limits: file and folder names with accented characters cannot be opened by the player
  (use plain ASCII names; the sync tool in `tools/sync_media.py` converts them). Album art that is
  very large or lightly compressed takes several seconds to appear (a 455 px cover of 255 KB took
  about 5 s), so re-encode covers to about 100 KB or less for a fast start.
- If PSRAM is not detected at start, album art is switched off and everything else keeps working.

## v0.2.2 — 21 September 2026

- **Greyscale meter previews**, so they sit well on every accent colour, and stored more compactly
  (about 1 KiB less memory than the colour versions).

## v0.2.1 — 21 September 2026

- **Meter previews in the meter list** — each of the eleven meters shows its artwork next to
  the name (Settings > Appearance > Meter).
- **Speed is a list** in Settings > Playback: 0.85x, 0.95x, 1.00x, 1.10x and 1.20x. (1.25x and
  above stutter on some material at this clock speed, so they are not offered.)
- Fixed: opening the settings while the playlist was open drew the playing track over the top
  row.

## v0.2.0 — 21 September 2026

- **Settings menu** — tap **Start**. Appearance (colour, meter, album art, screen blank),
  Audio (equalizer, volume) and Playback (repeat, shuffle, resume, speed). Colour, meter,
  equalizer, repeat and screen blank open a list: move with **Up**/**Down**, **A** selects,
  **B** goes back. **Start** no longer stops playback; **B** still returns to the start of the track.
- **Full-screen playlist and settings**, with a position counter and a hint line.
- **1.2x moved into Settings > Playback.** A long press of **A** no longer changes speed.
- **Diagnostics > Info** in Settings: firmware, FPGA revision, memory, playlist, track, underruns,
  draw stall and load timings at a glance.
- **The playlist now lives in the Pocket's SDRAM**, freeing 13 KiB of on-chip memory (the room
  the settings menu needed). Validated with a 32-minute soak (279 million checks), a whole-window
  address-line and CRC test, and playback under heavy memory load, all with zero failures.
- New bitstream: SDRAM CPU window enabled (the SDRAM read-return bug is fixed) and no diagnostic
  overlay on screen.

*Releases before Tau (the v1.x line of the project this core started from) are not listed here.*
