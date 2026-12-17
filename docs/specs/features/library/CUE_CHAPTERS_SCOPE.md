# Cue sheets and chapters: scope (not built)

Status: **scoped, owner decisions taken 2026-12-17 (section 9, D-C21). Stages 1 and 2 are built host-only (B-1321, B-1322); stage 4, the FLAC transport and `MPA_PLAY_MARK`, is built host-only (B-1331; MP3 cue still held back): the index format is `MEDIA_LIBRARY_0.4_SPEC.md` section 17, the parser is `tools/tau_cue.py`; the transport and UI stages (4 to 6) are not started.** Read from `tools/tau_library.py`, `fw2/cores/library_core.h`, `fw2/transport/track_start.c`, `fw2/transport/mp3play.c`, `fw2/cores/flac2_open.h` and `docs/specs/features/audio/AUDIOBOOK_IDEAS_PARKED.md`; the parts marked *measure* need a Pocket or a real file set. Depends on the scrub seek work (`SCRUB_SEEK_SPEC.md`, branch `scrub-seek`) for one seam, section 6.

## 1. What the owner asked for

Cue support at a level of parity with a plain MP3: cue sheets, ID3v2 chapters, how they look in the library, gapless, seek, and whatever else is needed.

## 2. What exists today

* **Formats:** MP3 (Mera) and FLAC only (`AUDIO = {.mp3, .flac}` in the index builder). No WAV, APE, WavPack or m4b. A cue sheet that names one of those cannot be played.
* **Tags are read on the PC, never on the Pocket.** `tools/tau_library.py` (`read_id3v2`, `read_id3v1`, `read_flac`) builds the index; the firmware only reads the index. So cue and chapter parsing belongs in the builder; the firmware needs a place in the index to read the result from. (The FLAC decoder walks the metadata blocks at open time, but only keeps STREAMINFO, SEEKTABLE and VORBIS_COMMENT; the CUESHEET block is skipped.)
* **The index** (`TLIB`, version 1, `lib_track_t` = title, file, secs, tno, album, fmt, flags: 16 bytes; a 32-byte optional details record per track) has **one record per file**. Caps: 16,384 tracks, 2,048 albums, 4 MiB file. Ids are `u16`.
* **A track is a file.** The queue holds track ids, `begin_track()` opens the file and plays it from 0 to its end, `track_ended()` goes to the next id, and the same sample rate continues without a flush (`gapless_next`), other rates drain first.
* **Two mechanisms already do most of what a cue track needs:** `skiplist` (skip silence) gives a per-file *lead* position (applied as a seek after the first block) and *tail* position (ends the track early); and `do_seek` / `seek_apply` seek to an absolute pair. A cue track is "a file with a lead and a tail", plus the display, the library and the queue knowing about it.
* **Audiobooks:** `AUDIOBOOK_IDEAS_PARKED.md` already lists "ID3 CHAP/CTOC chapter navigation for MP3" as a parked idea; m4b/M4A is out (no AAC decoder).

## 3. The sources of track boundaries

| Source | Where it lives | Notes |
|---|---|---|
| External `.cue` | next to the audio file, same name or any name | the common case for album rips: one big FLAC (or MP3) plus `Album.cue`. Encoding is UTF-8, UTF-8 with BOM, or Windows-1252; `FILE` often names a different extension (`FILE "x.wav"` for an `x.flac`) or a different case; `FILE` may appear once (an image) or once per track (already split: then it is only a metadata source) |
| FLAC CUESHEET block (type 5) | inside the file, exact sample offsets, 44.1 kHz CD layout | skipped today by the metadata walker; the builder can read it host-side |
| FLAC `CUESHEET=` Vorbis comment | inside the file | the usual way tools embed a cue text in FLAC; same grammar as the external one |
| ID3v2 `CHAP` + `CTOC` | inside an MP3 | start/end in **milliseconds**, title in a `TIT2` sub-frame, order from `CTOC`; the audiobook case |
| Pregap / hidden track | cue `INDEX 00`, `PREGAP` | a track's own pregap is audio that belongs to nobody by default; "hidden track one audio" is `INDEX 00` of track 1 > 0 |

Precision: a cue time is in frames of 1/75 s (588 samples at 44.1 kHz, 640 at 48 kHz, not an integer at 32 kHz); ID3 chapters are milliseconds. The index stores **samples at the file's rate** (a `u32` covers 27 hours at 44.1 kHz), so the FLAC CUESHEET block is exact and a cue time is converted once, on the PC.

## 4. Parity checklist (what "as an MP3" means), one row per feature

| Feature | Today (plain file) | With cue / chapters | Work |
|---|---|---|---|
| Library listing | one row per file, album from folder / tags | one row per cue track, titles and performers from the cue; the big file itself is not listed; the album comes from the cue `TITLE` | index v2 + builder |
| Sort and letter order | `track_by_title`, `album_by_title`, `letters` | cue tracks sort like any track | builder |
| Now Playing | clock and bar for the file, `n/N` from the queue | clock and bar **relative to the cue track** (0:00 at its start, length = end - start) | transport + `np_info_t` |
| Next / Previous | opens the next file | inside one file: a seek to the next start, **no re-open, no gap** | transport |
| Restart (B) | reopens the file | seeks to the track start | transport |
| Natural end | file end, then the next id | the track's end position, then the next id; contiguous cue tracks of one file continue straight on | transport |
| Seek and scrub | bounded by the file | **bounded by the cue track**; a scrub clamps at the track end (the spec's rule); seeking past the end of a cue track is a normal track end | scrub seam (section 6) |
| Gapless | same rate, next file starts at once | contiguous tracks in one file are inherently gapless (the same decode stream); a boundary between two files is as today; MP3 files keep the LAME trim at the file ends only | transport |
| Tempo / Pitch | works on the stream | unchanged (positions are source pairs) | none |
| ReplayGain | per-file values from the details record | a cue track has no own value unless the cue says `REM REPLAYGAIN_TRACK_GAIN`; the PC cannot measure it without decoding, so default to the album value, flag it | builder |
| Skip silence | `skiplist` per path | keyed by path **and** track; the cue start/end replace the file lead/tail inside the cue | transport |
| Repeat, shuffle, album jump | on ids | work on cue track ids unchanged; "album" = the cue album | none beyond the index |
| Last played / resume | track id | the id is a cue track id; the position is not stored today either | none |
| Track details page | per-file record | per-cue-track title, performer, start, length; file path shown | UI |
| Cover art | one per album folder | the same cover for every cue track (it is the album's) | none |
| ASCII names on the card | `sync_media` transliterates file names | the `.cue` file name and the titles inside it follow the same name rules (`docs/features/CARD_NAME_RULES.md`) | builder |
| Names sidecar | `NAME_SIDECAR_SPEC` | titles for cue tracks come from the cue itself; the sidecar can still override | builder |

## 5. Proposed design

### 5.1 Index version 2: a "marks" section

* New section `marks`: one 8-byte record per track id, `{start_samples u32, end_samples u32}`, `end = 0` meaning the file end, a flag bit in `lib_track_t.flags` (`CUE`) saying the record is meaningful. A plain file has no flag and plays exactly as today, byte for byte.
* Cue tracks are ordinary `lib_track_t` records: `file` points at the shared audio file path (string pool, stored once), `secs` is the cue track's own length, `tno` the cue number, `title` and `album` from the cue. Nothing in the library views, the sort orders or the queue needs to know that a track is virtual.
* The version moves to 2 with the new section; the firmware loader accepts 1 (no marks) and 2; the builder writes 1 when no cue or chapter is present, so existing indexes and Tau Omega keep working unchanged.
* Cost: 8 bytes x the track count (at the cap 128 KiB of the 4 MiB budget). The per-track limit of 16,384 now counts cue tracks, not files: a library of 1,000 albums ripped as images of 15 tracks needs 15,000 records. This is the one hard capacity effect to confirm with the owner.

### 5.2 Builder (host, `tools/tau_cue.py` + `tau_library.py`)

Parse the cue grammar (REM, PERFORMER, TITLE, FILE, TRACK n AUDIO, INDEX 00/01, PREGAP, POSTGAP, ISRC, CATALOG, SONGWRITER, `REM DATE/GENRE/DISCID/COMMENT/REPLAYGAIN_*`), read FLAC CUESHEET blocks and `CUESHEET=` comments, read `CHAP`/`CTOC`, resolve `FILE` leniently (case-insensitive, extension swap to `.flac`/`.mp3`), pick one source per audio file with a stated precedence, validate (monotonic starts, inside the file's length, one audio file per cue image), and fall back to the plain-file entry with a **warning in the build report** when anything is wrong, never a half-broken album. Unsupported targets (WAV, APE, WV) are listed in the report and left as they are.

### 5.3 Firmware (transport)

A track record with the `CUE` flag gives `seg_start` and `seg_end` (samples = source pairs). `begin_track` opens the file as today and seeks to `seg_start` (the `skip_lead` path); `track_ended` fires when the decoder position reaches `seg_end` (the `skip_tail` path); when the next queue entry is the same file and starts at the previous `seg_end`, the decoder keeps running and only the bookkeeping moves (`np`, queue position, counters): **no re-open, no seek, no gap, no fade**. `np.pos` and `np.total` become segment-relative. MP3 seeks to an arbitrary start rely on Mera's seek plan: **measure** the landing error on VBR files without a Xing table before promising frame-exact cue starts for MP3 (FLAC has a seek table and probes).

### 5.4 UI

Library and Now Playing already show title / artist / album / `n of N`; they need no new screens. Additions: an optional chapter label for audiobooks (5.5), the details page fields, and a Controls-page row if a chapter key is added.

### 5.5 ID3 chapters (audiobooks): marks inside one track, visible in the library (decided, D-C21)

A book with chapters stays **one library track**. Its chapters are a table the player and the library can read:

* **Index:** a `chapters` section of 8-byte records `{start_samples u32, title string offset u32}` (cap 16,384 chapters in all, `u16` index, 128 KiB), and for a track with the `CHAP` flag its `marks` record is `{first chapter, count}` instead of a start and an end. A track with chapters and no cue has no start/end (it plays the whole file).
* **Library subpage:** a track with chapters shows a marker in the track list. The key that opens an item (Right, as for folders) opens a **CHAPTERS** page for that track: one row per chapter (title, start time), Up/Down move, **A plays the track from that chapter**, B goes back. Cue tracks need no subpage: they already appear as tracks of their album.
* **Now Playing:** the current chapter title is shown under the track title, and the same chapter list is reachable from the playing track (the key is chosen with the Controls page in the UI stage; not Select+Y, which is the fullscreen meter).
* **Seek and scrub:** a scrub may later snap to chapter starts (a cheap addition once the table exists; not part of the first version).
* **Play from a mark** is "start the track, then the `skip_lead` seek to the chapter start": one new transport entry point, `MPA_PLAY_MARK`.

## 6. Seam with the scrub seek

The scrub core works on a position and a length in milliseconds and sends one absolute seek. For a cue track the position and length are segment-relative, so `MPA_SEEK_ABS` must mean "relative to this track's start" and the transport adds `seg_start`; the clamp "end minus 1 s" is then the segment end. `seek_target` (relative seeks, Select+Left/Right) must clamp to the segment, not wrap to the file start. Nothing in `scrub_core.h` changes.

## 7. Things the request did not name but need an answer

1. **Capacity:** the 16,384 limit is on the whole index (every track record of every album), not per cue. A cue album costs the same as the same album as separate files, so a library that fits today fits as cue images; the limit is hard (`u16` ids) and is left as it is (decided).
2. **WAV/APE/WV images** with a cue are common in rips; unsupported unless a decoder or a PC-side conversion is added (Tau Omega has a conversion feature; the PC tools could split or convert on import instead of the firmware playing a cue: **the cheaper alternative** is to split the FLAC at the cue points on the PC, lossless and sample-exact, which needs no firmware change and keeps gapless when no padding is added; it loses the single-file album and cannot be done losslessly for MP3).
3. **Hidden track one audio** (audio before track 1's `INDEX 01`): decided, section 9.
4. **Per-track ReplayGain** is not measurable on the PC without decoding the file; use the album gain, or add a decode pass to the builder.
5. **Which source wins** when an external cue and an embedded one disagree.
6. **Multiple `FILE` lines** (a cue over several files): treat each file's track block independently, tracks numbered continuously.
7. **Tau Omega** builds and edits cards too: its library handling must keep working with index version 2 and the `.cue` files must reach the card (and not be cleaned off as unknown files). Read-only on this side; the interface is the index spec.
8. **Resume across a card change:** ids come from the index; a rebuild changes them (as today).
9. **Time budget:** the firmware path is small (the lead/tail mechanism exists); the bulk is the parser, the grammar's real-world mess, the index version and the tests.

## 8. Stages (each host-tested, logged in the audit trail, none needs a fit)

1. Owner decisions (section 9) and the spec of the index v2 `marks` section.
2. `tools/tau_cue.py`: parser for cue text, FLAC CUESHEET block, `CUESHEET=` comment and ID3 `CHAP`/`CTOC`, with a fixture set (BOM, Latin-1, wrong extension, pregap, hidden track, multi-FILE, bad times) and a fuzz pass; no firmware yet.
3. Index v2 in the builder, the verifier and the firmware reader (`library_core.h`), with the loader accepting v1 and v2; `sim/test_library_*` extended; a synthetic 16,384-track image test.
4. Transport: segment start and end, contiguous hand-off, relative `np`, relative seek and scrub, Restart; host model first (the pump and `timeline_core` have host tests), then a test core.
5. Library and Now Playing details; Controls text; user guide.
6. Pocket test: a FLAC image with an external cue, a FLAC with an embedded CUESHEET, an MP3 with a cue, an MP3 with chapters; Next/Previous inside the file with no gap (loopback recording, as in the gapless work), seek and scrub at a track boundary, shuffle and repeat, an album of 1,000 cue tracks for list speed.

## 9. Decisions (owner, 2026-12-17; recorded as D-C21 in `docs/project/DECISIONS.md`)

1. **Native** cue playback in the firmware (not split-on-import).
2. **Cue sheets: virtual tracks. ID3 chapters: marks inside one track**, and the marks are visible in the library on a subpage (5.5).
3. **FLAC first** (image plus external cue, embedded CUESHEET, `CUESHEET=` comment); **MP3 second**, after the seek-landing measurement.
4. **Hidden track one audio (owner: "you decide"):** a track's boundary is its `INDEX 01`. Audio before track 1's `INDEX 01` is **folded into track 1** (track 1 starts at 0:00 of the file), so nothing is lost and nothing needs a new row. Pregaps of the other tracks (`INDEX 00`) stay at the end of the previous track: no sample is skipped and every boundary stays gapless. Revisitable later as a setting if a user wants a separate track 0.
5. **The 16,384 record limit stays** (it is per index, not per cue: see section 7, item 1).

## 10. Next

Stage 1 (the index v2 section list: `marks`, `chapters`, `CUE`/`CHAP` flags; loader accepts v1 and v2) and stage 2 (the parser `tools/tau_cue.py` and its fixtures) can start now; both are host-only.
