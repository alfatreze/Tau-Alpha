# Cue sheets and chapters: Pocket test plan

Status: test plan, written 2026-12-17 (B-1333). Covers stages 1-5 of `CUE_CHAPTERS_SCOPE.md`: the index (v2 marks), the cue parser, the transport (FLAC cue segments, `MPA_PLAY_MARK`) and the UI (CH marker, CHAPTERS page, chapter line, Start+Y). Nothing here has run on a Pocket yet.

## 1. The media

`python3 tools/make_cue_test_media.py` writes 15 albums (about 115 MB; `--small` gives a fifth of the length for the host test) into `work/cue_test_media/Assets/tau/common/<album>/`, plus `work/cue_test_media/expected.json` (what the builder must give). The audio is synthetic and made to be heard:

- Track N is a steady tone of its own pitch, opened by N short high beeps (N capped at 9; the 1,000-track album uses (N-1) mod 9 + 1 beeps), and has a faint tick at every second counted from the track's own start.
- A wrong boundary, a gap, a repeated or a missing second is therefore audible, and `CUE G` sounds exactly like `CUE A`.
- Pitches (Hz) of tracks 1-6: 262, 330, 392, 440, 523, 587.

Put the albums next to the owner's own on the card (one shared `Assets/tau/common/`), rebuild the library index over the whole folder (section 2), then test. Every album name starts with `CUE `.

## 2. Building the library on the card (for the session that does the card step)

The index is rebuilt over the WHOLE shared `common/` folder, the owner's existing albums included; one `tau-library.tdb` (+ `tau-names.json`/`.bin`) describes all of it. Do the card backup first (`docs/project/CARD_INSTALL_PROCEDURE.md`).

1. Stage the media: copy the `CUE ...` folders from `work/cue_test_media/Assets/tau/common/` into `/Volumes/Pock/Assets/tau/common/`. To get the SHA-256 check and the BUG-001 name conversion use `python3 tools/sync_media.py work/cue_test_media/Assets/tau/common/<album> ... --card /Volumes/Pock --core <the DEV core id> --library` (one source folder per album; `--dry-run` first; `.cue` files are now copied and their FILE lines follow renamed files). The names here are plain ASCII, so nothing is renamed.
2. Rebuild the index over everything: `python3 tools/tau_library.py build --card /Volumes/Pock --core <the DEV core id> --playlists` (the same call `sync_media.py --library` makes; the `common` folder is derived from the core's platform). It writes `tau-library.tdb` and the name sidecar next to it, nothing else. `python3 tools/tau_library.py verify /Volumes/Pock/Assets/tau/common/tau-library.tdb --root /Volumes/Pock/Assets/tau/common` must print `OK`.
3. What changes for the existing albums: their files are only read (tags, FLAC header, a folder's `.cue`), never written. Their tracks and albums are the same, but the index is rebuilt from scratch and sorted, so ids (positions) shift when albums are added, and the header `build_id` changes. The firmware drops a saved library resume whose build id no longer matches (silently, by design), and the playlists section is rebuilt from the `.m3u` files (`--playlists`). If an existing folder already holds a `.cue` or FLAC with a CUESHEET, those albums now appear as cue tracks too (check `Report` for "cue sheets used" before and after). The index becomes format version 2 (it stays version 1 when nothing uses a cue or chapters).
4. The build prints the report; the expected cue lines are in section 4.

## 3. Albums and what to check

Common checks per cue album (C1-C8), then per-album ones. Timings are from the start of the whole image unless noted.

- C1 Track count and order in the library (album page).
- C2 Titles (and accents) as listed; track times (length of each) plausible: ends where the next starts.
- C3 CH marker on chapter rows only (not on cue rows).
- C4 A plays the track from its own start: you hear N beeps, then the tone of pitch N.
- C5 Next / Previous inside the image: no gap, no repeat, no click at the boundary; the beeps of the next track come on time.
- C6 Seek and scrub: Right/scrub across a boundary lands in the neighbour track; the position display is relative to the track (0:00 at its start).
- C7 Repeat (track, album) and shuffle: each track plays from its own start to its own end only.
- C8 Restart (Back at 0:00-3 s) and resume after turning the Pocket off and on (settings persist per core folder).

| Album | What it is | Expect |
|---|---|---|
| CUE A External Image | one FLAC + `.cue`, 6 tracks, track 3 has INDEX 00 (2 s of silence before it), track 4 PREGAP, track 6 POSTGAP | 6 tracks: Opening Theme, River Song, Interlude, Long Road, Café Blue, Finale. The 2 s silence belongs to track 2 (the track starts at INDEX 01), PREGAP/POSTGAP add nothing. |
| CUE B Embedded Block | one FLAC with a CUESHEET block, no `.cue` | 5 tracks titled Track 1..5 (the block holds no titles). |
| CUE C Comment Sheet | one FLAC with a `CUESHEET=` Vorbis comment | 4 tracks Alpha, Bravo, Charlie, Delta. |
| CUE D Hidden Track | audio (a low 110 Hz tone, 15 s) before track 1's INDEX 01 | 4 tracks; track 1 starts at 0:00 and so plays the hidden low tone first, then the beep. |
| CUE E Multi File | two FLACs, one `.cue`, tracks 1-3 and 4-6 | 6 tracks numbered continuously; track 3 to 4 changes files (a re-open, a short gap is acceptable and is NOT the seamless case). |
| CUE F Lenient Utf8 Bom | UTF-8 BOM `.cue`; FILE says `CUE F LENIENT.WAV`, the file is `cue f lenient.flac` | 4 tracks with the accents Été à Paris, Naïve, Señor Niño, Über (the pocket font shows them as it does any Latin-1). |
| CUE F2 Latin1 No Bom | same sheet in Windows-1252, no BOM | the same 4 titles. |
| CUE G Split Control | the six tracks of A as six FLAC files | 6 plain tracks, no CH, same sound as A. Compare the boundaries (gapless/boundary) with A: record any audible difference. |
| CUE H1 Book Info Header | MP3, CBR 128, Info header, ID3 chapters | ONE track marked CH, 12 chapters (Prologue ... Epilogue); chapter 8 has a long title (cut at 63 characters), chapter 7 has É and Ø. Y opens the CHAPTERS page; A on a chapter plays it (MP3 lead seek: record how far the audio lands from the chapter start; the beeps tell). Start+Y on Now Playing opens the same page; the chapter line follows the position. |
| CUE H2 Book VBR No Xing | MP3 V4 VBR, no Xing/Info table | 1 plain track, NO CH, build warning `landing check: ... variable bitrate ...; N chapters not used`: a seek into a variable-bitrate file lands off (MP3_SEEK_LANDING_MEASUREMENT.md), so the builder keeps it plain on purpose. |
| CUE H3 Book ABR No Xing | MP3 ABR 64 kbit/s, no table | 1 plain track, NO CH, build warning `landing check: ... variable bitrate ...; 12 chapters not used` (before the gate its chapters were accepted and landed up to 83 s off). |
| CUE I Mp3 Cue Cbr | MP3 CBR 128 (Info frame) + external `.cue`, 4 tracks | 4 cue tracks One, Two, Three, Four (no CH); C1-C8 apply. MP3 specifics (B-1362): each track starts on its own beeps (CBR landing is exact on the host: expect no early or late start); Next from track 1 to 2 is a hand-over inside the file (decoder runs on, no re-open): listen for a gap or click at the boundary and compare with album A (FLAC); with Tempo on, a boundary is a re-open (a short gap is expected, the tempo does not carry over); seek and scrub inside a track stay inside it. |
| CUE I2 Mp3 Cue Vbr Refused | MP3 ABR no table + external `.cue` | 1 plain track `CUE I2 Mp3 Cue Vbr`, no CH; build warning `landing check: variable bitrate ...; the cue is not used`. It plays whole. |
| CUE J1 Broken Order | cue whose times do not increase | 1 plain track; warning `track 3 starts at or before track 2 (times do not increase)`. |
| CUE J2 Broken Beyond End | cue with a track beyond the end of the file | 1 plain track; warning `... past the end of the file`. |
| CUE K Thousand Tracks | one 1 h FLAC, 1,000 tracks "Track 0001".."Track 1000" (3.6 s each; each 3.6 s track has (N-1) mod 9 + 1 beeps) | 1,000 tracks in one album. Measure: time to open the album page; scroll from the top to the bottom with Down held / paging; jump to the middle; play track 500 and 1000; Next 20 times quickly (the segment hand-over must keep up). |

Chapter checks (H1; H2 and H3 are refused by the landing gate and stay plain):

- Library: the row shows CH; Y opens CHAPTERS; Up/Down move, Left/Right page, B goes back, A plays from the selected chapter (the first row is the chapter at 0:00).
- Now Playing: a chapter line under the album shows the current chapter and changes at each chapter start (each chapter opens with N beeps and has its own tone: chapter 1 = Prologue 1 beep, up to 9); Start+Y opens CHAPTERS on the playing track with the current chapter selected.
- Seek across a chapter boundary updates the line; resume after power-off returns to the same position.
- Chapter starts (full size, seconds): 0, 45, 125, 195, 290, 350, 435, 510, 600, 665, 745, 815 (`chapter_ms` in `expected.json`); the audiobook is 870 s.

The VBR/ABR chapter refusals (H2, H3), the MP3 cue refusals (I, I2) and the broken-cue fallback also have the build warning text; see section 4.

## 4. Expected build report (full size)

```
cue sheets used: 8 (A, B, C, D, E, F, F2, K)
files with chapters: 1 (H1)
cue sheets NOT used (files stay plain): 4 (I, I2, J1, J2)
unsupported cue targets: 2 (the .mp3 of I and of I2)
warnings include: H2 and H3 "landing check: ... variable bitrate ...; N chapters not used", I2 "landing check: variable bitrate ...; the cue is not used" (I, the CBR one, is used)
```

(The numbers come from `sim/test_cue_test_media.py`, which builds the small set with the real builder and checks them.)

## 5. Results (to be filled in on the Pocket)

DEV core: ______   Date: ______   Library build id: ______

| Check | A | B | C | D | E | F | F2 | G | H1 | I | J1 | J2 | K |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| C1 count / order | | | | | | | | | | | | | |
| C2 titles, lengths | | | | | | | | | | | | | |
| C3 CH marker | | | | | | | | | | | | | |
| C4 A plays from a track / chapter start | | | | | | | | | | | | | |
| C5 Next / Previous, no gap | | | | | | | | | | | | | |
| C6 seek / scrub at a boundary | | | | | | | | | | | | | |
| C7 repeat / shuffle | | | | | | | | | | | | | |
| C8 restart / resume | | | | | | | | | | | | | |
| Y opens CHAPTERS | | | | | | | | | | | | | |
| Now Playing chapter line | | | | | | | | | | | | | |
| Start+Y | | | | | | | | | | | | | |

Single results:

| Item | Result | Note |
|---|---|---|
| K: album page opens in | | s |
| K: scroll top to bottom | | s |
| K: Next x20 keeps up, no dropout | | |
| A vs G boundary: audible difference | | |
| H1: chapter landing error | | ms |
| I and I2 refusal: plain track plays whole | | |
| J1 / J2 fall back to a plain file | | |
| Existing albums unchanged after the rebuild | | |

## 6. MP3 landing measurement (D-C21.3, B-1337)

Why: `MPA_PLAY_MARK` on an MP3 restarts at a byte the firmware ESTIMATES; the host numbers (`docs/specs/features/library/MP3_SEEK_LANDING_MEASUREMENT.md`) say CBR is exact and VBR/ABR is not. This section measures the same on the device. Predicted by the host: **H1 (CBR with Info): every chapter lands within 1 frame (26 ms). H3 (ABR, no table) and H2 (VBR, no table): plain tracks now (the landing gate refuses their chapters); a seek lands off by up to 83 s (H3, from the chapter table the host computed: 7.9 s at chapter 2 to 82.8 s at chapter 11) or anywhere from 0 to minutes (H2).** Each of these is a prediction to confirm or refute.

What to play (the three books are 14.5 minutes; chapter k opens with k beeps (at most 9) and has its own pitch; a tick sounds each second from the start of the chapter; the chapter lengths are 45, 80, 70, 95, 60, 85, 75, 90, 65, 80, 70, 55 s, see `work/cue_test_media/expected.json` `chapter_ms`):

1. H1: Y on the book, A on chapter 2, 5, 8, 12 (one recording each, 10 s). Expect: the recording starts with the beeps of that chapter (k beeps, the 0.05 s after the start), no earlier sound.
2. H3 has no chapters any more (the builder refuses its variable bitrate); use scrub/seek on it exactly as for H2 below, and also on H2.
3. H2: no chapters, so use scrub/seek: from 0:00 seek forward by the key's step to about 5:00 and 10:00 and record 10 s each; note the position the Pocket shows at the start of the recording.

Reading the landing error from a recording (loopback of the Pocket's audio, opened in any audio editor):
* **Which chapter you are in:** the pitch (262 Hz chapter 1 ... see the pitch list, `PITCHES` in `tools/make_cue_test_media.py`: 262, 330, 392, 440, 523, 587, 659, 698, 784, 880, 988, 1047) and the beep count at the chapter's start.
* **Early landing** (negative error): the recording starts with the TAIL of the previous chapter (another pitch), then the beeps of the wanted chapter. Error = minus the time from the start of the recording to the first beep.
* **Late landing** (positive): the recording starts inside the wanted chapter (no beeps), or in a later chapter. Count the seconds (ticks) from the start of the recording to the next chapter's beeps: error = (length of the chapter it starts in - that time) + the lengths of the chapters skipped. For an error below one second the first tick time gives it (a tick sounds at every full second of the chapter's own time).
* Record the error to about 0.1 s.

Counters that exist (Diagnostic Build, Info page): `MP SEEKS`, `MP SEEK FAIL`, `MP SEEK IGN`, `MP SEEK TO` (the last target in pairs). They show that the seek happened and its target, not the landing. A new DIAG-only counter `MP SEEK END DELTA` that does show the landing (decoded frame count at the end of the file against the Info/Xing count) is designed in the measurement document, section 7; it does not exist yet.

| MP3 landing (Pocket) | Predicted | Measured | Note |
|---|---|---|---|
| H1 chapter 2 start | 0 | | |
| H1 chapter 5 start | 0 | | |
| H1 chapter 8 start | 0 | | |
| H1 chapter 12 start | 0 | | |
| H3 seek to about 5:00 | tens of seconds off | | |
| H3 seek to about 10:00 | tens of seconds off | | |
| H2 seek to about 5:00 | minutes off | | |
| H2 seek to about 10:00 | minutes off | | |
| H1 first chapter play after a cold start: beeps heard in full | yes | | |

## 7. JTAG proof of the track structure (`tools/dbg/cue_walk.py`, B-1378)

What a person would check by ear in C4 to C6 for the structure alone, read from the player's own variables over the debug port (Diagnostic Build with the debug-port bitstream, DEV 262): open the album, start its first track and PAUSE it on Now Playing (a session needs about 30 s to start, and a cue track of 30 s would be over; the session presses A itself), then `python3 tools/dbg/cue_walk.py --elf work/diagnostics/player2/fw2.elf --album "CUE A External Image"`. One session presses A, restarts the first track, presses Next to each following track, Previous back to the first (a short Left is always Previous; B restarts the track), then one long scrub. The album wraps, so a mistaken extra press shows up as a track of the wrong length. At each step it reads the rate, the length and the position and compares them with the start list of `work/cue_test_media/expected.json`: each track must show the length of its own segment (not the whole image) and a position within 6 s of its start, the hard counters must stay at zero (resyncs warn), and the scrub must land in a track of the sheet at a position inside it. The table goes to `work/gates/cue_<album letter>_<UTC>.md`. **It cannot** hear the audio (the beeps and pitches, gaps and clicks: C4's sound, C5's "no click", A against G) and does not check the exact landing of the scrub or of MP3 chapter marks (section 6): those stay with the ear and the loopback. The last track of a file has no end in the start list, so its length is not checked (its start is). Single-track albums (H1 chapters, K) are not a fit for it.

