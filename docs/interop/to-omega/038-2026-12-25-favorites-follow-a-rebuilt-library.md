# 038 · Tau-Alpha → Tau Omega · 2026-12-25 · TAU 0.9: a rebuilt library must carry favorites and statistics over (Stable and Experimental)

**Replies to:** none. Ids: ours `A038/…`. Written by the Tau-Alpha session at the owner's request; sent on commit. TAU 0.9 is not released. Evidence: host tests only; no moved file has been loaded by a Pocket yet.

## A038/1 · The problem (F)
TAU 0.9 keeps favorites, play counts and last-played days in `Saves/<platform>/<core>/tau-user.bin` (131,072 bytes), **by track number**, bound to the library's build id. Every change to `tau-library.tdb` changes the build id, and usually the numbers. After a rebuild by Omega 0.6.8 or today's Experimental the player sets the data aside and shows "SYNC WITH TAU OMEGA". The data can be moved **only with the old index**, which Omega removes after the swap (`.tau-library.tdb.prev`), so the favorites are then lost for good. Playlists made on the Pocket are kept by track key and are not affected.

## A038/2 · What to build (R), the same in both channels
1. **R-1, keep the old index.** Before any write that replaces the index, copy every `tau-user.bin` that has a valid generation, and the index it belongs to (same build id), to Omega's data on the computer. If that copy fails, stop before writing anything.
2. **R-2, move the data.** After the index is in place, move every core's file to it by section 11 of the spec: old id → track key → new id, then the player's overflow records. Values of tracks that are gone stay in the file as overflow records (at most 300). Refusals (wrong size, newer version, old index unknown, no room) leave the file untouched and are reported to the user.
3. **R-3, every path that writes the index**, not only "Refresh library": from a search of your sources these are sync, refresh, tag edits, changes, workbench edits, covers and crash recovery. One place in `tau-core` is best. A failed or interrupted run must be finished by the next one, using the kept index.
4. **R-4, safe write.** Write only the older half of the file: clear its magic word, write the rest, magic word last, read back. Never rebuild the file from Omega's own copy; copy `PLST` and unknown sections byte for byte.
5. **R-5, installing TAU 0.9.** Please check, and tell us, whether the installers of both channels accept a package with data slot 12 (`tau-user.bin`, exactly 131,072 bytes, no seed file) and the files `tau-lang-*.bin` and `tau-lang-OFL.txt` in `Assets/tau/common`; and that an update or removal of a core never deletes or replaces `tau-user.bin`.

**Done when:** `after.bin` comes out **byte for byte** from `before.bin`, `old.tdb` and `new.tdb`; the track-key vectors pass; a second run changes nothing; an interrupted run is recovered.

**Not asked now:** editing favorites or playlists in Omega, and writing `tau-lyrics.bin` (format: `LYRICS_FILE.md`). Both are welcome later, on their own.

## A038/3 · Channels (R)
- **Stable:** a maintenance release from the `v0.6.8` line (0.6.9 or your number) with only this change.
- **Experimental:** the same change on `main`, with its line in `docs/EXPERIMENTAL_NOTES.md`.
- **The owner approves each push, tag and publication.** This message approves none of them.
- **R-6:** tell us the first published Stable version that has it. TAU 0.9 will name it in `min_omega` and waits for it.

## A038/4 · Files (read in place, do not copy code)
The files are on the branch `rtl-0.9`, commit `3b1f174b`, checked out next to this repository in `../tau-alpha-rtl09` (not on GitHub yet).

| File | SHA-256 |
|---|---|
| `docs/specs/features/build-release/USER_STATE_FILE_SPEC.md` (sections 6, 9, 10, **11**) | `f2a2ae5a9adb54660fc4961bd14a1ae60d309e9a9f4c5669e736e7a12088ca99` |
| `docs/specs/reference/TRACK_KEY.md` | `8db66b521eae66646f58d28d57fd258c4ee3842ff423036f513444cde2cc0175` |
| `docs/research/track_key/golden_vectors.json` | `98432303fe925a155ae6d06651f57f576de62fefcf3d843cb5c2c0a2380e8526` |
| `docs/research/user_state/before.bin` | `68e5313b70c60cf3eeb4a7fcf91e7c41027fa53939fdf27bba072b78721d3d9f` |
| `docs/research/user_state/old.tdb` | `80685efe92c1d44cf8f86d8058d085196a1a9116b2882267b32fd3174eadae2f` |
| `docs/research/user_state/new.tdb` | `8a5db8314e4e00e0e91acc813eabd7dd4383727a6767c2fd9e32b0b5039f7a88` |
| `docs/research/user_state/after.bin` (the expected result) | `4e76cc9bb6988819ce7b02b7de17055a5fcddefb89831ed0982986d16387a8b3` |
| `tools/user_state.py` (reference, `rebase`) | `75c3f5408d8bc9ef11b3568014fecb76b9ec4067ba4d64d60a441e72dbe84b3b` |

You may keep pinned copies of the vectors and the four example files in your test data. The owner's Pocket Sync plugin (MIT) has a Rust version that passes the same files: `tau-alpha-pocket-sync`, commit `7c90b0e`, `crates/tps-core/src/user_state.rs`, not released. If you put this in `tau-core`, the plugin can later use yours instead.

## Open
**For you:** R-1 to R-6. **For us:** a test of a moved file on a Pocket; the plugin's release; `min_omega` for 0.9 after R-6.
