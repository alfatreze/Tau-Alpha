# Lyrics file `tau-lyrics.bin` (version 1)

The words of the library's tracks, in one file in the library folder (`Assets/tau/common/`, next to `tau-library.tdb`). Written on a computer (reference: `tools/tau_lyrics.py`; the Pocket Sync plugin does the same, Tau Omega is asked to in message 041), read by the player (`fw2/cores/lyrics_core.h`). Test: `sim/test_p2_lyrics.py`. **Example files: `docs/research/lyrics/`** (a music folder and the file a writer must make of it, byte for byte). The player shows them in the LYRICS meter (`fw2/ui/lyrics_host.c`, `fw2/ui/meter_lyrics.c`; 0.9 development, not run on a Pocket).

One file, not one per track: nothing is opened for tracks without words, and no new index version is needed. (This replaces the per-track `tau-lyrics/<key>.tlr` idea of `RELEASE_0_9_SCOPE.md` 3.7.)

## Layout (little-endian)
| Part | Bytes | Content |
|---|---|---|
| header | 16 | `TLYR`, version u8 = 1, 0, 0 u16, number of entries u32 (at most 16,384), file size u32 |
| index | 16 per entry | track key 6 bytes (`TRACK_KEY.md`), flags u16 (bit 0: timed), offset u32, length u32. Sorted by key, no key twice |
| words | per entry | lines, one after another: time u32 (milliseconds; 0 when not timed), length u8, that many Latin-1 bytes |

Limits per track: 16,384 bytes, 400 lines, 120 characters a line (longer lines are cut at spaces). Times never go down. An empty line is kept (a pause in the song).

## What the writer does
- Looks, for each track of the index, for `<name>.lrc`, then `<name>.txt`, next to the file, then the file's own tag (MP3 `USLT`, FLAC `LYRICS` / `UNSYNCEDLYRICS`). `SYLT` is not read.
- LRC: several stamps on one line repeat it; `[offset:N]` (positive shows the words sooner) is applied; word stamps `<mm:ss>` and tag lines are removed.
- Text becomes Latin-1: typographic quotes, dashes and ellipses are simplified, other accented letters lose the accent. A track whose words are more than 30% outside the font (Japanese, Cyrillic, ...) is left out and listed.
- Cue tracks get no words. Two files with the same key get none.
