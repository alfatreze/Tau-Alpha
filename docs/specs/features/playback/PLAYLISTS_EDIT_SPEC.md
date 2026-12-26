# Edit and create playlists in the player (0.9 goal 9.3): draft spec

Status: **BUILT, not run on a Pocket** (section 6, B-1452). 2026-12-20. Scope: `RELEASE_0_9_SCOPE.md` section 3.3. Depends on the user-state file (`../build-release/USER_STATE_FILE_SPEC.md`, section `PLST`), the track key (`../../reference/TRACK_KEY.md`, built: B-1448), the Up next view (`UPNEXT_QUEUE_SPEC.md`, whose list view and reorder keys this reuses) and favorites (the same load-and-flag pattern). Largest UI surface of the release.

## 1. Behaviour
- **Today:** playlists are `.m3u` files packed into the read-only index by Omega (up to 64, ASCII names up to 63 characters (31 before B-1493)), shown in the Home row PLAYLISTS.
- **User playlists** appear in the same PLAYLISTS row after Omega's, marked as editable (a small tag). They live in `tau-user.bin` as lists of track keys. Limits (proposal, from the 8 KiB `PLST` budget): up to 32 user playlists, 300 tracks each, about 2,000 tracks in total; a full list refuses the add with a toast.
- **Names are typed on the Pocket** (owner, 2026-12-23; this replaces "no text entry on the device"). Two keyboards on one screen, **Select** switches: a QWERTY grid and a T9 keypad whose presses cycle a key's characters, shown with the current one highlighted until it is applied. Up to 31 characters. The owner tries both and picks one, the other or both (`fw2/cores/keyboard_core.h`).
- A new playlist starts with an automatic name ("Playlist 1" and so on) that can be typed over. **Tau Omega does every operation** (D-R02): create, rename, delete, add, remove, reorder, duplicate, import an `.m3u`, export as an `.m3u`, merge into the index, with the no-data-loss rules of `USER_STATE_FILE_SPEC.md` section 6.
- **Adding:** the library context menu (**X** on a row, shared with Up next and favorites): "Add to playlist" (pick one, or "New playlist"), "Play next", "Add to queue", "Favorite". It applies to the selected track, album or playlist row.
- **Editing a playlist** (open a user playlist, then Select+X): move a track up or down (Select+Up/Down, as in the Queue tab), remove (X), delete the playlist (a confirm prompt: A to confirm, B to cancel), "Save the queue as a playlist" from the Queue view (copies the main queue or Up next).
- Playing a user playlist works like any list: `BK_ULISTS` kind rebuilt from keys, so shuffle, repeat and sleep resume behave as for other lists.

## 2. Design
- **Pure module `fw2/cores/uplist_core.h`**: playlists as an array of (first, count) into one key array in RAM (2,000 keys = 8 KiB, the largest RAM user of the 0.9 state: it must be loaded lazily from the save RAM when the PLAYLISTS row is opened and written back in one generation; so the hot RAM is untouched: **to measure**, the heap margin is nearly gone, scope constraint 3). Operations: create, add, remove, move, delete, clear, rename-by-index (Omega side), bounds and full results.
- **Context menu view** (the 15th view) with a list of actions; a confirm prompt is a small modal in the same view.
- **Index with stale keys:** keys that match no track in the current index are kept in the file and skipped on play (shown as "missing" in the editor, with a "remove missing" action).
- **Two writers:** the same rule as the whole file (`USER_STATE_FILE_SPEC.md` section 6): Omega writes only when the card is in the computer, with the device's protocol and a backup; the device rereads at boot.

## 3. Tests and gates
Host: `sim/test_p2_uplist.py` with a C harness (every operation at the bounds; full and empty; the key array compaction after a delete; the file codec round trip against `tools/user_state.py`; the queue builder for `BK_ULISTS`; stale keys) and mutants; a UI table test for the context menu (every key edge). Pocket proof through the release suite: create, add, reorder, play, quit, power-cycle, play again; Omega edits the file on the Mac and the Pocket shows the change; sleep and wake mid-playlist; heap gap. Audit entry per step.

## 4. Risks
The biggest UI surface of the release; RAM for the key array; two writers of the same data (mitigated by the physical card hand-over and the backup); a library change invalidating keys; the 64-playlist index limit is separate from the user limit (the row may show up to 96 entries: the browser's list size must be checked).

## 5. Decisions
Decided (2026-12-20): Omega does all operations. Defaults taken, to adjust in testing: 32 user playlists, 300 tracks each, about 2,000 in total (the `PLST` share after the dense statistics table); the context menu is X; user playlists stay in the file and are exported to `.m3u` only on request; "Save the queue as a playlist" is in 0.9.

## 6. As built (B-1452, 2026-12-23)
- **Where:** PLAYLISTS on Home (shown whenever the user-state file exists), Omega's lists first, then the user's, then "+ NEW PLAYLIST".
- **X on a row:** an artist-free row (track, album, list) offers Play next, Add to queue and **Add to playlist** (pick one or make one). X on one of your playlists adds **Rename** and **Delete** (delete asks: A deletes, B keeps). Inside your playlist, X on a track offers **Remove from playlist**; **Select+Up/Down** moves it.
- **Keyboard:** A presses, B deletes (empty name: cancels), X space, Y case, Select or L1 switches grid and T9, R1 finishes. An empty name takes "Playlist N".
- **Save the queue:** on the Up next page (L1/R1), **Y** asks for a name and saves the Up next list, or the whole play queue when nothing is queued up (up to 300 tracks).
- **Missing files** show as "(FILE MISSING)" (or "(TWO FILES MATCH)") and are skipped on play; Remove takes them out.
- **Storage:** `tau-user.bin` section `PLST`, rewritten after each edit. Keys do not depend on the library build.
- **Differences from section 1:** remove is in the X menu, not on X directly; no "editable" tag on user lists; "remove all missing" is **not built**. Deleting a playlist shifts the ones after it: if the deleted or a later one is playing, turning shuffle off afterwards may rebuild from another list.
- **Test:** `sim/test_p2_playlists.py` drives the real library and browser code with key presses. NOT covered: drawing on the Pocket, saving across Quit and power-off.
