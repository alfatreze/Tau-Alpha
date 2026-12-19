# Coverage test: every supported format, played and scored over JTAG

Status: **built, host-tested and run on a Pocket (B-1369 to B-1374).** It answers the owner's request of 2026-12-19 for "a longer test that exercises all different types of music and formats". The release suite's other gates (R01 to R05) measure one album; this one walks a playlist.

## What it is

1. **A generated album, "TAU Coverage"** (`tools/make_coverage_media.py`). Thirteen tracks of about 70 s, each in one format the player supports and the real library lacks or only has once: FLAC 16-bit at 48 kHz; FLAC 24-bit at 44.1 and 48 kHz (the heaviest FLAC), FLAC mono 16-bit at 44.1 kHz and 24-bit mono at 32 kHz; MP3 at 48 kHz CBR 128, CBR 320 joint stereo, VBR V0 with a Xing table, ABR 160, CBR 192 plain stereo, 32 kHz CBR 96, 22.05 kHz mono (MPEG-2) and 44.1 kHz mono. The audio is a deterministic chord progression with vibrato and a little noise, so the decoder has real work to do. The library builder reads each file as the codec, rate, channels and bit depth meant (`sim/test_coverage_walk.py`).
2. **A playlist and a manifest** (`tools/coverage_plan.py playlist`). The playlist (`TAU Coverage Walk.m3u`, a file of its own so the card's `playlist.m3u` is left alone; it appears under PLAYLISTS in the library) lists the generated album, then real tracks of the card's own library picked by category: MP3 128 and 192 kbit/s CBR, a variable-bitrate one, one the index has no rate for, FLAC 16-bit with and without a cover, the longest track of at most 12 minutes, and the six `rate-test` tracks (16, 22.05, 24 and 32 kHz, mono). The manifest (`coverage_manifest.json`) records what each must look like: codec, rate, channels, bits, length, kind. With the card's backup index of 2026-12-19 this is 26 tracks and about 52 minutes of audio. `coverage_plan.py album` writes the manifest of one library album instead (for example a cue album).
3. **A suite gate, R12** (`tools/dbg/coverage_walk.py`, `release_suite.py run --gates R12 --coverage MANIFEST`). One session per track, about 115 s each (about 50 minutes for the 26 tracks): identify the track (np.rate and np.total against the manifest), read the counters at the start, measure the decode share of the time budget, seek +5 s, -5 s and +15 s, read the counters and the seek counters, land 14 s before the end, and watch the natural boundary into the next track (the next session starts there). No menu is touched, so a walk cannot leave a setting changed (the tempo gate R04 steers Settings and did, B-1368).

## Scoring

A track **FAILS** on a hard counter that moves (errors, acct_bad, seek_fail, poly_mismatch, poly_timeout, gov_mode, degrade), a steady-state under-run, window slots frozen in two or more windows, an aborted session, or a rate or length the manifest does not expect (the walk is out of step with the playlist). Decoder **resyncs are WARN**, with when they happened (at the start, after the seeks): B-1368 R02 saw 7 on a real MP3 and it is not yet known whether that is the file or the firmware, so the walk collects them per file first. The gate fails if any track fails; a WARN alone does not. The per-track table (rate, length, decode share, resyncs at the start and after the seeks) is written to `work/gates/coverage_<UTC>.md`.

## How to run it

1. Generate the album: `python3 tools/make_coverage_media.py work/coverage_media`.
2. Build the plan from the card's index: `python3 tools/coverage_plan.py playlist --index /Volumes/Pock/Assets/tau/common/tau-library.tdb --media work/coverage_media/coverage_media.json --out work/coverage_plan`.
3. Card (the owner approves each write, `docs/project/CARD_INSTALL_PROCEDURE.md`): copy the album with `tools/sync_media.py` (dry run first; it also writes an album playlist), copy `work/coverage_plan/TAU Coverage Walk.m3u` to `Assets/tau/common/`, back up the index files and rebuild the index with `--playlists`.
4. On the Pocket (a physical step): Select, PLAYLISTS, "TAU Coverage Walk", A on the first track; the queue is the playlist.
5. `python3 tools/dbg/release_suite.py run --elf work/diagnostics/player2/fw2.elf --gates R12 --coverage work/coverage_plan/coverage_manifest.json --non-interactive` (use `--coverage-from N --coverage-to M` for a part).
6. Log the result as an audit entry with the evidence label POCKET (JTAG-driven).

## Staying in step

The first session restarts its track (a long left hold). Every session closes with one more NPS capture, the track playing after the boundary; when that is still the same track (rate and length of the planned entry) the runner presses Next once before the next session, and notes it in the table. A session whose track does not fit its planned entry is matched to one of the next three entries that has a known rate and length (an entry of unknown format fits nothing, so it cannot swallow a session); when none fits it stays a FAIL with the advice to restart the playlist. Run 3 on DEV 262 (B-1371) fell out of step at the long real tracks because of exactly this.

## Guards (B-1374)

- The generated album has 17 tracks of 70 s: 5 FLAC and 12 MP3, with MP3 at every rate from 8 to 48 kHz (8, 11.025, 16, 22.05, 24, 32, 44.1, 48). The 30 s `rate-test/` tracks are no longer walked: a session takes longer than the track, so they were skipped or mis-scored.
- A session with no player readings is a FAIL; two in a row stop the walk, with the advice to check that the **walk playlist**, not an album, is in the queue (an album queue ends and the player stops).
- R04 learns its menu state from a failed check: the tempo index the Pocket stored is where the Settings cursor really ended (it is only stored when it changes, so it cannot be read at rest), and the gate retries that target once from there (`release_suite.g_tempo`). A stale `work/gates/menu.json` now costs one retry and a note, not the gate. Pitch mode is not recognised and keeps the remembered state.
- The card must be re-synced after this change (the four new MP3 files, a new playlist, an index rebuild): an owner-approved card write, `docs/project/CARD_INSTALL_PROCEDURE.md`.

## Limits (stated, not hidden)

- **Cue tracks and chapters** are not in the playlist: a playlist names files, and a cue file is many tracks. Walk a cue album by starting it from the library and passing the manifest of `coverage_plan.py album --album "CUE I Mp3 Cue Cbr"` (made from an index that has the cue marks); the boundaries between its segments are the "natural boundary" of each session.
- **Tempo** is not exercised by R12: it needs the Settings menu (R04 steers it by button presses, and now re-learns its state from `mp.tempo_idx`).
- **Audio quality** (clicks, dropouts) is not heard by this test; R10 (loopback recording) is the gate for that.
- The synthetic tracks load the decoder realistically but are not music: they do not replace listening.
- A walk that falls out of step (the Pocket was paused, or skipped a track) fails the tracks whose rate or length mismatch, and the cause shows in the table.
