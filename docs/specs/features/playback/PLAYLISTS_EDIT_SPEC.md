# Edit and create playlists in the player (0.9 goal 9.3): draft spec

Status: **DRAFT, not built.** 2026-12-20. Scope: `RELEASE_0_9_SCOPE.md` section 3.3. Depends on the user-state file (`../build-release/USER_STATE_FILE_SPEC.md`, section `PLST`), the track key (P0.2), the Up next view (`UPNEXT_QUEUE_SPEC.md`, whose list view and reorder keys this reuses) and favorites (the same load-and-flag pattern). Largest UI surface of the release.

## 1. Behaviour
- **Today:** playlists are `.m3u` files packed into the read-only index by Omega (up to 64, ASCII names up to 31 characters), shown in the Home row PLAYLISTS.
- **User playlists** appear in the same PLAYLISTS row after Omega's, marked as editable (a small tag). They live in `tau-user.bin` as lists of track keys. Limits (proposal, from the 12 KiB `PLST` budget): up to 32 user playlists, 500 tracks each, 3,000 tracks in total; a full list refuses the add with a toast.
- **No text entry on the device.** Names are automatic ("Playlist 1" and so on, from a counter); the owner renames and merges on the Mac through Tau Omega, which may write the file (D-R01) or export the playlist as an `.m3u` for the index.
- **Adding:** a context menu opens from the browser on X-hold or a chord (decision below; X short-press is Play next, see Up next): "Add to playlist" (pick one, or "New playlist"), "Play next", "Add to queue", "Favorite". It applies to the selected track, album or playlist row.
- **Editing a playlist** (open a user playlist, then Select+X): move a track up or down (L1/R1), remove (X), delete the playlist (a confirm prompt: A to confirm, B to cancel), "Save the queue as a playlist" from the Queue view (copies the main queue or Up next).
- Playing a user playlist works like any list: `BK_ULISTS` kind rebuilt from keys, so shuffle, repeat and sleep resume behave as for other lists.

## 2. Design
- **Pure module `fw2/cores/uplist_core.h`**: playlists as an array of (first, count) into one key array in RAM (3,000 keys = 12 KiB, the largest RAM user of the 0.9 state: it must be loaded lazily from the save RAM when the PLAYLISTS row is opened and written back in one generation; so the hot RAM is untouched: **to measure**, the heap margin is nearly gone, scope constraint 3). Operations: create, add, remove, move, delete, clear, rename-by-index (Omega side), bounds and full results.
- **Context menu view** (the 15th view) with a list of actions; a confirm prompt is a small modal in the same view.
- **Index with stale keys:** keys that match no track in the current index are kept in the file and skipped on play (shown as "missing" in the editor, with a "remove missing" action).
- **Two writers:** the same rule as the whole file (`USER_STATE_FILE_SPEC.md` section 6): Omega writes only when the card is in the computer, with the device's protocol and a backup; the device rereads at boot.

## 3. Tests and gates
Host: `sim/test_p2_uplist.py` with a C harness (every operation at the bounds; full and empty; the key array compaction after a delete; the file codec round trip against `tools/user_state.py`; the queue builder for `BK_ULISTS`; stale keys) and mutants; a UI table test for the context menu (every key edge). Pocket proof through the release suite: create, add, reorder, play, quit, power-cycle, play again; Omega edits the file on the Mac and the Pocket shows the change; sleep and wake mid-playlist; heap gap. Audit entry per step.

## 4. Risks
The biggest UI surface of the release; RAM for the key array; two writers of the same data (mitigated by the physical card hand-over and the backup); a library change invalidating keys; the 64-playlist index limit is separate from the user limit (the row may show up to 96 entries: the browser's list size must be checked).

## 5. Decisions for the owner
1. Limits: 32 playlists, 500 tracks each, 3,000 total (proposal); or a different split.
2. The key for the context menu (X-hold or a chord) now that X is Play next.
3. Whether Omega merges user playlists into `.m3u` files at sync (and clears them in the file), or keeps them separate (proposal: keep them, export only on request).
4. Whether "Save the queue as a playlist" is in 0.9 (proposal: yes, it needs no extra UI beyond the Queue view).
