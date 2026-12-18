# Release 0.9: scope, dependencies, order and open decisions

Status: **scope only (B-1360); nothing started, nothing promised for 0.8.** Goals are the owner's (2026-12-18, logged in `docs/project/ROADMAP.md` section 2b); the order and the cut line are the owner's too. Evidence labels: **source-verified** (read in this tree on 2026-12-18; paths given), **docs-verified** (Analogue's text via the `analogue-pocket-dev` skill), **estimate** (mine, to be measured), **unknown** (needs a test). Effort is in work sessions of the kind used so far (one session is roughly one spec step with tests), not calendar time.

## 1. The nine goals in one table

| # | Goal | Touches | Needs Omega | New RTL / fit | Biggest risk | Effort (est.) |
|---|---|---|---|---|---|---|
| 9.1 | Crossfeed | RTL audio path, Settings row | no | yes (small) | timing slack is thin | 3-4 sessions + a fit |
| 9.2 | Favorites | per-track state store, library UI | yes (reads/merges) | no | track identity across index rebuilds | 3 sessions |
| 9.3 | Edit/create playlists in the player | state store, library UI, queue | yes (merge to `.m3u`) | no | no text input on the device | 4-5 sessions |
| 9.4 | Temporary now-playing queue | queue model, new Queue view | no | no | the queue model has no insert/remove | 3 sessions |
| 9.5 | Track statistics and metrics | state store, Info/Stats view | yes (reads) | no | save-slot size is fixed by the host | 3 sessions |
| 9.6 | Localization | all UI strings, layout | yes (ships language files) | maybe | the font is Latin-1 on chip | 4-6 sessions |
| 9.7 | Lyrics meter | sidecar, pack API, meter module | yes (extracts lyrics) | no | the meter API has no text or time | 4-5 sessions |
| 9.8 | Themes + accent as one system | theme core, file format, appearance | yes (exporter) | no | settings migration, design work | 4 sessions + design |
| 9.9 | Docked mode, 16:9 layout | video timing, scanout, every view | no | yes | framebuffer and layout size | 6-10 sessions + a fit |

Section 4 explains why the order below is not the order of the table.

## 2. Constraints that cut across every goal (source-verified unless noted)

1. **The CPU never writes SD files.** Persistence is the 32-word register file the Pocket host persists through `interact.json` (`fw2/cores/settings_core.h:25-43`; all 16 persist variables are used, word 15 is free, word 6 has spare bits) and **one** save-RAM file, `tau-meter-settings.bin` (data slot 11, exactly 8,192 bytes: two 4 KiB banks with a header-last commit, `fw2/cores/mset_file_core.h:9-22`; `docs/project/CROSS_PROJECT_INTERFACE.md:89`: the Pocket refuses any other size, Omega may read the file but never overwrite it). The host writes the file at Quit or power-off only, so a crash loses what changed since. **Favorites, playlists and statistics all need a second save slot** (data.json entry, address in a new bridge region, a seed file installed by Omega or the "parameters bit 5, no file" trick of KB-254/KB-255) with a size chosen once. This is the single most important shared decision (section 3.0).
2. **The library index is read-only on the device** (`tau-library.tdb`, version 1-2, at most 4 MiB, 16,384 tracks, 2,048 albums, 1,024 artists, 64 playlists; `fw2/cores/library_core.h:23-31`) and Omega regenerates it, so track ids (u16) are **not stable** across rebuilds. User state must be keyed by something that survives a rebuild (a 32-bit hash of the track's path, plus the cue segment for cue tracks) and tied to `build_id` for fast invalidation.
3. **Firmware heap margin is nearly gone.** After sleep the heap-gap check passes 16 B above its tolerance floor (DIAG=0 17,616 B, baseline 18,112 B; two-bars alone took 464 B). Every 0.9 firmware feature must be **cold code** (`P2_COLD_TEXT`, `.cold_data`) or pay for itself, and the rule stands: drop features, never lower the floor (`PROJECT_RULES.md` rules 5 and 6). Work package P0 below buys room first.
4. **RTL timing is the limit, not area.** The sleep fit has 15,723 ALMs, 284 M10K, 23 DSP and setup slack of only +0.051 ns (earlier fits about +0.65 ns). Any RTL goal (9.1, 9.9) must come with fits on two seeds, and the timing recovery of the SPDX/second-seed fit decides how much room there is. (The 18,480 ALM device total is from earlier status pages, not re-read.)
5. **UI input is a fixed button set and there is no text input.** 13 views (`fw2/ui/views.h:8`), a view is `{enter, exit, input, draw, invalidates}` so a new view is one table entry (`fw2/cores/view_core.h:15-22`). Library browser keys: Up/Down move, Left/Right page, A enter/play, B back, Y chapters; **X, L1, R1 are free there** (`fw2/transport/browser.c:36-45`). Now Playing is fully mapped; free: Select+A, Start+A, Select+R1 (`fw2/ui/nowplaying.c:259-270`, `fw2/cores/controls_core.h:15-39`). Settings are data-driven rows (`fw2/cores/menupages_core.h:15`). Anything that needs a name (playlists) must use auto-names plus a rename in Omega.
6. **Every Player 2 meter needs a wasm module of its drawing source** (D-M15) and packs get a host function table (`fw2/ui/meters_packs.c:62`); a card read during playback must quiesce music streaming first (`meters_packs.c:14-21`).
7. **The pipeline is Latin-1 end to end.** The font draws 0x20-0x7E and 0xA0-0xFF only (`fw2/ui/gfx.c:86-91`), tags are folded or transliterated by Omega (`tools/tau_library.py:66`), `fw2/cores/names_core.h` shows an original UTF-8 name only if every character is Latin-1.
8. **Every firmware or RTL change keeps the project's gates:** full `make test-host`, `make test-rtl`, mutants for new logic, an audit entry (B-NNN) with the evidence label, and a Pocket proof before a hardware claim.

## 3. Per goal

### 3.0 P0: shared groundwork (before any goal that stores user data)
* **P0.1 User-state slot ("tau-user.bin").** One new save slot holding: a favorites bitmap, user playlists, play statistics, each in its own section with a header, a CRC and two generations (the pattern of `mset_file_core.h`). Size is chosen once (the Pocket refuses another size later): proposal 64 KiB (favorites 2 KiB for 16,384 tracks; statistics 16,384 x 3 B = 48 KiB: a play count u8 and a last-played day u16; playlists the rest of the budget in a second slot if it does not fit). **Decision needed: one slot or two, and the size.** Needs a `data.json` change, a bridge region, an Omega installer for the seed file (or the bit-5 trick so no seed is needed), `tools/package_dev_build.py`, the compatibility manifest, and a migration rule for cores that do not have it.
* **P0.2 Track key.** Omega adds a per-track key section (version 3 of the index, 4 B per track = 64 KiB at the limit; or reuse the TDET details record) so the firmware can map key -> id once per load. Omega's index writer and `tools/tau_library.py` change together; `min_omega` and `library_index_version` move (the cue release already needs index version 2).
* **P0.3 Heap budget.** Find about 2 KB of hot text to move cold or remove (the transport and view code is the usual place), so that 0.9 features do not start at the floor. Measured with `tools/check_heap_gap.py`.
* **P0.4 Pocket test rig.** The release suite over JTAG (`tools/dbg/release_suite.py`, B-1359) gets a gate per 0.9 feature as it lands, so each one has an automated check next to the host tests.

### 3.1 Crossfeed (9.1)
* **Today:** audio path in RTL is `pcm_fifo` -> `tau_gain_stage` (Q15, 16-bit) -> `tau_cymo_resamp` -> `tau_halcyon` (17 biquads per channel, one time-multiplexed multiplier, no L/R cross terms) -> I2S (`src/fpga/core/tau_soc.v:1050-1334`). A written design exists: `docs/specs/features/audio/CYMO_HEADPHONE_PLAN.md` section 4 (difference form d = R - L, L' = L + c, R' = R - c, 700 Hz one-pole, 13-sample delay, presets 0.20/0.30/0.45, mono bit-exact, about 10-15 clocks per sample of 1,250 free, no DSP block: all **estimates**) and a host model `tools/lab/cymo_crossfeed_model.py` (B-621). It was parked (D-H03).
* **Design:** a linear stage between the resampler and Halcyon, a capability bit (probe, not a `CORE_VERSION` bump, as for sleep), a Settings > Audio row (Off / Light / Medium / Strong), applied to every format. No CPU cost.
* **Work:** RTL block plus bench (mono passes bit-exact; known-signal crosstalk and phase; mutants), integration behind `TAU_CROSSFEED`, firmware row and persistence (one word of settings), loopback measurement with `tools/lab/cymo_loopback.py` against the model, a listening pass.
* **Risks:** timing slack (above); the sleep/dock fits compete for the same budget; "natural" presets are subjective, so the owner's ears decide.
* **Decisions:** the presets and the default (Off), and whether it sits before or after the EQ (the plan says before Halcyon).

### 3.2 Favorites (9.2)
* **Today:** nothing; the index cannot carry user flags (read-only, regenerated). Free keys in the library: X, L1, R1.
* **Design:** a favorites bitmap in the user-state slot keyed by the track key (P0.1/P0.2); X in the library (and Select+A on Now Playing) toggles it with a visible mark (a star glyph in the Latin-1 font needs a custom glyph, or a prefix character); a new Home row "FAVORITES" using the existing queue builders with a new `BK_FAVS` kind (so it plays, shuffles and resumes through the sleep record like any list); Omega shows favorites and may export them as an `.m3u` (read-only for Omega, never overwrite the file).
* **Work:** state-file section and its pure core with tests and mutants, key map on load, browser kind and row, the toggle, Pocket proof.
* **Risks:** a track that moved loses its flag (the key falls back to the title+album+duration hash? decision); the host writes the file only at Quit.

### 3.3 Edit/create playlists in the player (9.3)
* **Today:** playlists are read-only: Omega packs `*.m3u` into the index (`tools/tau_library.py:327-362, 644-653`), the Home "PLAYLISTS" row plays them (`fw2/transport/browser.c:20`, `BK_LISTS`/`BK_TRACKS_LIST`). 64 playlists, names ASCII up to 31 characters. No `.pls`.
* **Design:** user playlists live in the user-state slot (section P0.1) as lists of track keys, shown in the same PLAYLISTS row after the Omega ones (a flag marks them editable). Operations: add the selected track or album to a playlist (A-hold or a context menu on X), create (auto-name "Playlist N"), remove, move up/down, delete, save the current queue as a playlist. **No text entry on the device**; names come from Omega (rename and merge into `.m3u` on the Mac at sync, then the user playlist is cleared or kept).
* **Work:** playlist section in the state core with mutants, edit operations in the browser, a context menu (a new small view), Omega merge (reads the file, writes `.m3u`; a cross-project task), limits and error handling (full list, missing track, rebuilt index), Pocket proof.
* **Risks:** the largest UI surface of the release; stale keys after a library change; two writers (device and Omega) of the same data, so the file's owner rule must be explicit. **Decision:** may Omega write the state file at all (today it must not), or only read it and apply changes through its own copy?

### 3.4 Temporary now-playing queue (9.4)
* **Today:** `queue_t` has a caller-owned id array, a position, repeat, shuffle seed and 32 history entries; the pure functions are `queue_set/next/prev/goto/shuffle/restore`; **there is no insert or remove** (`fw2/cores/queue_core.h:13-121`). The queue array is PSRAM `u16[16384]` with a natural-order copy (`fw2/stream/library.c:18, 92-93`). Queues are built by `library_build_queue(kind, parent, pos)` (`library.c:201-212`). Resume rebuilds only from `kind` and `parent`, so an ad-hoc queue is **not restorable** (`fw2/cores/lastplayed_core.h:5-8`).
* **Design (the least invasive):** keep the main queue untouched and add a small "up next" list (for example 256 ids) consumed before the main queue: "Play next" puts a track at the front, "Add to queue" at the back (library keys: a free button or hold-A menu; Now Playing: a Queue view). A new **Queue view** (the 14th view) lists it, with remove and reorder. RAM only; the sleep record carries only the playing track (an optional later step adds up to 8 ids in the spare record words).
* **Work:** a pure `upnext_core.h` (insert, remove, move, consume, bounds) with tests and mutants, hook into `queue_next`/`mp3play_next`, the view, the keys, Pocket proof (including shuffle, repeat and gapless across an up-next boundary).
* **Risks:** interaction with shuffle and repeat-all (does the up-next list repeat? no); gapless pre-load of the next track must know the up-next head.
* **Why first:** no new storage, no Omega, no RTL; it gives 9.3 its UI primitives.

### 3.5 Track statistics (9.5)
* **Today:** nothing stored. The wall-clock epoch from the host (`0090`) is available for "last played" (settings already keep a previous-boot epoch in the save probe).
* **Design:** per-track play count (u8, saturating), last-played day (u16), total listen seconds as a global counter, plus an optional skip count; recorded when a track has played at least 50% or 30 s (a pure rule with tests). Stored in the user-state slot (P0.1), flushed at the same times as the settings (lazily, not during streaming; `SF_LAZY_FIRST`). Views: an Info-style "Stats" page (top played, most recent, total hours) and a Home row "MOST PLAYED" and "RECENT" built as queues. Omega reads the file (read-only) for a Mac-side view.
* **Risks:** the host writes only at Quit or power-off (a sleep without a wake, or a pulled card, drops the session's counts; the sleep record flush at 00A0 could also push a stats snapshot into the save RAM, **unknown** whether the Pocket then persists it); size (48 KiB at the track limit, section P0.1); privacy: everything stays on the card.
* **Decisions:** what counts as a play; whether to keep skips; a "reset statistics" action.

### 3.6 Localization (9.6)
* **Today:** UI strings are literals in `fw2/cores/menupages_core.h`, `about_core.h`, `help_core.h` and the view files (no total counted; **estimate** several hundred); no string-table mechanism. Latin-1 font, 16 x 16 cells, 400 px line, no wrap (`fw2/ui/gfx.c:86-119`, `FONT_SPEC.md:36`): the on-chip font memory is about 24 M10K for 191 glyphs, and a PSRAM glyph fetch was rejected for timing (`FONT_SPEC.md:25`).
* **Design:** (a) **string ids**: every UI string becomes an id into a table (a generated header keeps English in firmware as the fallback); (b) **language files** (a `LANG` section in the assets container, `docs/specs/features/settings-ui/THEME_FILE_FORMAT.md` style) selected in Settings, loaded to PSRAM; (c) layout: measure rather than assume (a text width helper, truncation with an ellipsis, optional two-line rows where there is room), a pseudo-language test build (accented, 40% longer) to find overflows; (d) number, time and sort rules per language where they differ.
* **Scope line:** **Latin-1 languages only** (English, French, German, Spanish, Italian, Portuguese, Dutch, Nordic). Cyrillic, Greek, CJK and RTL scripts are **out** for 0.9: they do not fit the on-chip font and need either a much larger font RAM or the rejected PSRAM fetch, a separate decision.
* **Work:** extract strings (mechanical but large), the id header generator, loader, selector, overflow tooling and a pseudo-locale test, translations (the owner or contributors), Omega distribution of language files.
* **Decisions:** the language list, who translates, and whether tag text stays as Omega folds it.

### 3.7 Lyrics meter (9.7)
* **Today:** no lyrics code at all. Meters are `tick(const mtr_in_t *in)` functions whose input has spectrum bands, peaks, RMS, correlation and the rectangle, **no text and no playback position** (`fw2/ui/meter.h`). Packs get a host function table with `gfx_text`, `gfx_rect`, `th_role` (`meters_packs.c:62`); the draw budget steps a meter down when it is too slow (`fw2/cores/meter_budget_core.h`). Text drawing queues one `OP_CHAR` per glyph (`FONT_SPEC.md:13`), so cost scales with the characters on screen. Firmware tag readers are narrow (ReplayGain, Vorbis comments into a bounded buffer, chapters; no USLT, SYLT or `.lrc`).
* **Design:** **Omega extracts** lyrics (ID3 USLT/SYLT, Vorbis `LYRICS`, or an `.lrc` next to the file), folds them to Latin-1 and writes a compact sidecar per track (`tau-lyrics/<trackkey>.tlr`: timed lines, or plain lines for unsynced) and a flag in the index details; the firmware reads the sidecar at track start (the cover-art sidecar is the precedent, `library.c:217-228`, with streaming quiesced) into a small PSRAM buffer; **a pack API extension** gives meters `lyric_line(now)` (current, previous, next line and a progress fraction) and the playback position; the lyrics meter is a normal wasm pack (D-M15) drawing three lines with the accent, scrolling by time for synced and by progress for unsynced lyrics.
* **Work:** Omega extractor and sidecar writer, sidecar core (pure parse and seek, tests and mutants), host API version bump with the old packs unaffected (a versioned function table), the meter module and its native twin, the Pocket proof for the quiesce hazard.
* **Risks:** the pack ABI change touches shipped packs (version it; old packs keep working); large lyrics (cap per track, for example 16 KiB); Latin-1 only (non-Latin lyrics are transliterated or dropped).
* **Decisions:** sidecar location, size cap, whether synced display needs A/B scrub awareness (seek must re-find the line).

### 3.8 Themes and accent as one system (9.8)
* **Today:** 21 theme roles (`TR_BG_TOP` .. `TR_COUNT`, append-only, `fw2/ui/theme.h:9-13`) and **three independent variables**: `th_theme`, `th_pol` (light/dark) and `th_pal` (one of 19 Analogue colours as the accent; `tc_accent` darkens a bright pick for light mode; `fw2/cores/theme_core.h:11-24`). Built-in themes come from `themes/*.json` through `tools/gen_themes.py`; up to four more load from `tau-assets.bin` (`THEM` and `METR` sections, `THEME_FILE_FORMAT.md`; `fw2/ui/theme_file.c`); the choice persists in `SF_COLOUR/SF_THEME/SF_POLARITY/SF_FONT` (`fw2/ui/appearance.c:14`; `THEME_FILE_FORMAT.md:35` still says nothing is persisted: stale). The exporter (Figma variables to RGB565) belongs to Tau Omega (`THEME_SPEC.md:59-61`).
* **Design (to be confirmed with the owner's design intent):** one **style** = a theme file that defines both polarities **and** its accent family (an accent set and derived roles: subdued, pressed, on-accent text, chart ramp) so that the accent is part of the theme instead of an overlay; the user picks a style and, optionally, one of its accents; contrast is checked at export and at load (the existing `tc_accent` logic generalised); built-in themes regenerated from one source; the seek bar's subdued tone (`np_blend565`) becomes a role instead of a computed blend.
* **Work:** a design pass first (Figma), the format v2 with a version byte and a reader that still reads v1, the settings migration (old colour+theme+polarity words map to a style), the appearance UI, contrast tests (a host test over every theme x polarity x accent for minimum contrast), Omega exporter update (a cross-project task), and the stale doc lines.
* **Risks:** design churn; settings migration must never reset a user's choice badly (a migration test from a saved v0.7.5 settings word set).
* **Decisions:** how many accents per theme, whether users may still pick any of the 19 colours.

### 3.9 Docked mode, 16:9 layout (9.9)
* **Today:** one scaler mode, 400 x 360 at 10:9 (`dist/Cores/alfatreze.TAU/video.json`), `core.json` declares `dock.supported: true`. **Docs-verified:** `video.json` allows up to **8 scaler modes** that the core can switch between at runtime, each with optional `dock_aspect_w/h` used only when docked (framework 2.0); the host tells the core whether the Pocket is docked with host command **00B2 OS Notify: Docked State** (framework 1.2). The Pocket's own screen must stay as it is.
* **Stage A (cheap, one session):** add `dock_aspect_w: 16, dock_aspect_h: 9` to the existing mode: the same raster, stretched by the Dock's scaler. No layout work, but pixels are no longer square on the TV. **Pocket-and-dock test needed** to see if it is acceptable.
* **Stage B (the real 16:9 layout):** a second scaler mode at a true 16:9 raster, for example **640 x 360** (or 480 x 270), selected when 00B2 reports docked. Needs: scanout timing for the second raster (`src/fpga/core/tau_scanout.sv`), framebuffer size and bandwidth for it (**unknown** until measured: 640 x 360 x 16 bit is 450 KB against 281 KB for today's raster, with the double buffer), the graphics engine's screen-size constants made variable (`fw2/ui/gfx.h:7-10`), a layout table per view (`layout[docked]`: positions, sizes, row counts, art size, meter rectangle), larger meters and library list, and the handling of the 00B2 command in the bridge. A new fit and two seeds.
* **Test:** needs a Dock and a display; JTAG cannot see the video. Screenshots of the Pocket's own capture (`Memories/Screenshots`) show only the handheld raster, so the docked proof is a photo of the TV by the owner.
* **Decisions:** the target raster (640 x 360 recommended: exact 3x to 1080p, 6x to 4K), whether docked and handheld may switch live (docking while playing), whether docked adds features (bigger art, two columns).

## 4. Proposed order (the owner sets it)

Reasoning: build shared pieces first, put the no-storage features before the storage ones, keep RTL work together so one fit covers it, and leave the cross-project features (Omega) to when Omega's side is ready.

| Phase | Items | Why here |
|---|---|---|
| A: groundwork | P0.1 state slot, P0.2 track key (with Omega), P0.3 heap room, P0.4 suite gates | everything below needs room and a store |
| B: queue features | 9.4 temp queue, then 9.2 favorites, then 9.3 playlists | 9.4 needs no storage and builds the list UI that 9.2 and 9.3 reuse; 9.2 is the smallest state-file user |
| C: data features | 9.5 statistics | same store, new views; after favorites proves the slot on a Pocket |
| D: look and feel | 9.8 themes, then 9.6 localization | localization's layout work is cheaper after the theme and layout rework, and its string table touches every view |
| E: RTL fit group | 9.1 crossfeed and 9.9 stage B docked layout | one fit pair for both; docked needs the layout tables from D |
| F: meters | 9.7 lyrics meter | needs the pack API bump and Omega's extractor; last because it depends on the most outside work |

9.9 stage A can go in any phase (one session). A different order is fine; the only hard dependencies are: P0 before 9.2/9.3/9.5; 9.4 before 9.3's UI; 9.8 before 9.6 and 9.9 stage B (layouts); Omega's index v3 before anything keyed by track key.

## 5. Cross-project work (Tau Omega)
Track key section and index version 3; `.m3u` merge of user playlists and favorites export (read-only use of the state file unless the owner decides otherwise); lyrics extractor and sidecar writer; language-file distribution; theme exporter v2; `min_omega` and `library_index_version` updated with each release (the rule: never a number no released Omega satisfies). These are Omega-repo tasks (the owner's project): this repository writes the interface (`docs/project/CROSS_PROJECT_INTERFACE.md`) and the test fixtures, nothing else.

## 6. Acceptance gates for the 0.9 release
Each goal's own list (host tests with mutants, RTL benches, a Pocket proof logged in the audit trail with its evidence label), plus: a full `make test-host` and `make test-rtl`; two fit seeds with positive setup and hold slack and the macro bundle in `tools/release_*_qsf_append.txt`; heap gap above the ratchet; the release suite (`tools/dbg/release_suite.py`) green with the 0.9 gates added; the upgrade test from 0.8 settings (every new settings word has a migration); the release procedure of 0.8 (two zips, `tau-compat.json`, `SHA256SUMS.txt`, assets compared after publishing).

## 7. Owner decisions collected
1. The cut line: all nine goals, or a 0.9 of phases A-D with E-F later.
2. State slot: one or two, size (P0.1); may Omega write it (3.3).
3. 9.1: presets, default, position before the EQ.
4. 9.2/9.3: how a moved track keeps its flag; playlist limits; naming only through Omega.
5. 9.5: what counts as a play; skips; a reset action.
6. 9.6: the language list, translators, and that non-Latin scripts are out of 0.9.
7. 9.7: sidecar location and cap; synced display scope.
8. 9.8: accents per theme, free colour pick, the Figma design source.
9. 9.9: raster (640 x 360 recommended), live dock switching, whether docked adds features; whether a Dock and a display are available for tests.

## 8. Not in this scope
Savestates beyond the sleep record; non-Latin scripts; streaming services; a text-entry keyboard; any change to the shipped 0.8 behaviour except through the migrations above.
