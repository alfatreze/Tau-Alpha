# User-state file `tau-user.bin` (0.9 groundwork P0.1): draft spec

Status: **DRAFT; the file format core and the reference are built (B-1433, section 9), nothing uses them yet.** Written 2026-12-20 from the owner's decisions of the same day (D-R01). Scope doc: `RELEASE_0_9_SCOPE.md` (sections 2 and 3.0). Everything marked *unknown* has not been measured.

> **2026-12-20 (D-R05):** the slot is **external memory** (SDRAM or PSRAM) behind a cached bridge read, not M10K; see `RTL_BUNDLE_0_9.md` section 1a. The layout below is unchanged. If the 128 KiB hardware test fails (KB-003), the file becomes two slots of 0xFE00 bytes and the sections split between them.

## 1. What it is
One new save-RAM data slot that keeps what the player learns about the listener: **favorites** (9.2), **user playlists** (9.3) and **play statistics** (9.5). Same family as `tau-meter-settings.bin` (`fw2/cores/mset_file_core.h`): the CPU never writes an SD file; the Pocket host persists the slot at Quit or power-off; a crash loses the changes since the last host write.

## 2. Decisions (owner, 2026-12-20)
- **One slot, exactly 128 KiB (131,072 bytes).** The Pocket refuses any other size later, so the number is final once shipped.
- **Tau Omega may write the file and do every operation on it** (D-R01, D-R02). See section 6: no data loss is possible by design.
- All nine 0.9 goals are in scope (D-R01), so the layout reserves room for all three users.

## 3. Layout (proposal, revised 2026-12-20 for "statistics for every played track, even in huge libraries")
Two generations of 64 KiB (bank A, bank B), the pattern of `mset_file_core.h`: a generation is written whole into the older bank, header last (magic word last of all), so one complete generation always exists. A generation holds a header (magic `TUSR`, version, section count, sequence, build id of the library index, CRC-32) and sections, each with its own id, length and CRC-32, so a reader skips a section it does not know:

| Section | Content | Size at the library limit (16,384 tracks) |
|---|---|---|
| `FAVS` | bitmap by track id | 2 KiB |
| `STAT` | **dense** table by track id: play count u8 (saturating at 255), last-played day u16 = 3 B per track; global listen seconds u32 | 48 KiB |
| `SOVF` | "overflow": sparse records (track key u48, count u8, flags u8, day u16) for plays made while the stored build id does not match the library | 4 KiB (409 records) |
| `PLST` | user playlists: lists of track keys, 6 B each | about 10 KB (about 1,600 entries) |

Statistics are dense on purpose: every track of a 16,384-track library has a slot, so **no played track can be lost for lack of room**. The price is playlist space (about 2,000 entries in total, not 3,000).

## 4. Keys and index rebuilds
Track ids (u16 positions in the index) change when the index is rebuilt. Dense tables (`FAVS`, `STAT`) are by id and carry the index **build id**; playlists and overflow records use the **track key** (`../../reference/TRACK_KEY.md`, format 1: computed by each side from the path and cue start; the index does not change, B-1448).
- **Rebuild by Omega or the Pocket Sync plugin (the normal case):** both use `tau-core`, which reads the old state file, maps old id to key and key to new id, and writes the dense tables again for the new index and its build id (same safe write protocol, section 6). Nothing is lost for tracks that still exist; the data of a track that disappeared is kept in a `SOVF`-style "orphan" list in the Omega history (below) rather than dropped.
- **Index rebuilt by a tool that does not know the file** (an old Omega, a script): the build id no longer matches. The device does **not** delete anything: it ignores the dense tables, shows "Statistics need a sync with Tau Omega", and records new plays and favorites into `SOVF` (sparse, key based). The next Omega sync folds `SOVF` into the right dense slots.
- A moved or renamed file gets a new key and loses its flag and counts in the file (the Omega history may keep them under the old path; decision below).

## 5. Package and install changes
`data.json` slot entry with the exact size and a "no seed file" parameter (bit 5 trick of KB-254/KB-255) or an installed seed file; the bridge region and the settings word for the slot; `tools/package_dev_build.py` and `tools/check_tau_package.py`; the compatibility manifest (`tau-compat.json` gets the slot size and file version; `min_omega` follows the rule that no unreleased Omega is named); the Pocket Sync plugin and Tau Omega read, and now may write, the file. A core without the slot (0.8.0) keeps working: an older firmware ignores the data.json entry it does not have, and a 0.9 core on a card without the file creates it empty (to verify on a Pocket: *unknown*).

## 6. Two writers: no data loss by design
The host and Omega never touch the file at the same time: the card is in the Pocket (the device writes, through the host, at Quit or power-off) or in the computer (Omega writes). The rules, all of which are tested:
1. **Copy on write, header last.** Omega builds the new generation in the older bank, header last (magic word last of all), bumps the sequence, and keeps the CRC-32s. The previous generation is never modified, so a crash or an unplugged card leaves the old state intact.
2. **Operations, not file replacement.** Omega reads the newest valid generation, applies the requested operation to it, and writes the result; it never builds the file from its own copy of the data. Every section it does not understand is copied **byte for byte**; a newer file version makes Omega refuse to write (it still reads what it understands).
3. **Read back and verify** before reporting success: re-read the card file, check both generations (the new one valid, the old one untouched), and compare the logical content with the intended result. A mismatch restores the previous generation and reports an error.
4. **Backups on the computer, not on the card.** Before every write Omega keeps a timestamped copy of the file (a rotating set: the last 20 writes plus one per day for 30 days) next to its own data; a restore command puts one back (as a new generation, never by overwriting the live one in place).
5. **Both banks bad:** if neither generation is valid, Omega does not write; it offers the newest valid backup. The device in the same case starts with empty state and does not overwrite the bad file until it has something to save.
6. **Fixed size:** the file is always exactly 131,072 bytes; Omega never creates a different size (the Pocket would refuse it).
7. **Concurrency on the computer:** one Omega process holds a lock while it edits; the Pocket Sync plugin follows the same module (`tau-core`), so both tools share one implementation.
8. **Device side:** the firmware writes with the same protocol (`ustate_file_core.h`); a write in progress when the power fails costs the newest change, never the file. The device also validates the sequence and the build id, and ignores records with unknown keys instead of deleting them.
The Python reference (`tools/user_state.py`, next to `tools/meter_settings.py`) and the firmware core are tested against each other (`sim/test_p2_ustate_file.py`, the pattern of `sim/test_p2_mset_file.py`), including a **power-cut test at every write step**, a fuzz test (random byte corruption never yields a wrong accepted state: it yields the old generation or empty), and an "unknown section survives an Omega write" test.

## 7. Work and gates
1. `fw2/cores/ustate_file_core.h` (pure, stateless like `mset_file_core.h`, cold code) with host tests and mutants; heap cost must fit after P0.3.
2. `tools/user_state.py` reference and the cross test.
3. data.json, bridge region, packaging, manifest, installer.
4. Omega: reader, writer, backup, the track key of `TRACK_KEY.md` (an Omega-repo task, message to Omega after the owner approves this spec).
5. Pocket proof: write, quit, power-cycle, read back (evidence label HARDWARE only when run); sleep and wake; a card swap between Pocket and computer.

## 8. Not decided
Track-key fallback for moved files; the statistics-flush moments (the sleep record at host command 00A0 may or may not make the Pocket persist a snapshot: *unknown*); a "reset statistics" action; the playlist name store (auto-names plus rename by Omega).

## 9. As built (B-1433): the bytes
Code: `fw2/cores/ustate_file_core.h` (firmware, not yet compiled into the player) and `tools/user_state.py` (independent reference); test `sim/test_p2_ustate_file.py`. All values little-endian.
- **Generation (64 KiB):** 32-byte header: magic `TUSR`, version u16 (1), section count u16, sequence u32 (newer by signed difference), library build id u32, used bytes u32, two zero words, CRC-32 over those seven words and then every section's CRC. Sections follow, each: id (4 characters), length u32, CRC-32 (id, length, payload), payload padded to 4.
- **Writing:** clear the other bank's magic, build the sections there, header last and the magic word last of all. A newer version anywhere in the file: nothing is read or written.
- **Sections:** `FAVS` 2,048 (bit = track id); `STAT` 49,156 (u32 listened seconds, then per track: play count u8, last day u16); `SOVF` 4,096 (409 records of 10 bytes: key u48, count u8, flags u8 with 0x80 used, 0x01 favorite set, 0x02 favorite cleared, day u16; key: `TRACK_KEY.md`, B-1449; no record was ever written with the earlier 32-bit layout); `PLST` variable, at most 10,156 bytes (contents belong to the playlist step). Unknown sections are copied unchanged.
- **Added to the draft layout:** the `SOVF` flags byte, so a favorite set while the library is stale is not lost (section 4 promised it; the 7-byte record had no room).
- **Does not fit:** a skip count per track (PLAY_STATISTICS_SPEC section 2 default "skips counted, 1 byte"): 4 bytes per track is 64 KiB, the whole bank. Plays and last day are kept. **Owner decision, 2026-12-22: skips are dropped.**
- **Not measured:** the time of a scan and a commit on the Pocket (both read the generations through a byte-wise CRC; a commit writes 64 KiB).


## 10. The `PLST` section (B-1451)
version u8 (1), number of playlists u8, next default number u16; then each playlist: name length u8 (1..31), 0 u8, tracks u16, the name (Latin-1), 6 bytes of track key per track (`../../reference/TRACK_KEY.md`). Little-endian, no padding, no bytes left over. Limits: 32 playlists, 300 tracks each; a reader accepts 10,156 bytes in all, **an edit may not make it longer than 9,420** (the rest of the generation is kept for the themes made on the Pocket). An empty section means no playlists. Reference: `plst_pack` / `plst_unpack` in `tools/user_state.py`; player: `fw2/cores/uplist_core.h`; test `sim/test_p2_uplist.py`.

## 11. Rebasing the file onto a rebuilt index (B-1491): the rule for the Pocket Sync plugin and Tau Omega
**Every tool that replaces `tau-library.tdb` must do this**, for every `Saves/<platform>/<core>/tau-user.bin` on the card. **It needs the old index: read and keep it before replacing it.** Without it the tables can never be matched again (the device keeps them, but they stay unused). Every rebuild that changes a byte of the index changes its build id.

Reference: `rebase` in `tools/user_state.py`; test `sim/test_p2_ustate_rebase.py`; example files `docs/research/user_state/` (the result must match byte for byte).
1. **Do not write** when: another size than 131,072; a newer version in either bank; no valid generation; build id 0 (not bound to a library, the device binds it). When the build id is already the new one, write only if an overflow record names a track of the library.
2. The file's build id differs: take the index with that build id (the one just replaced, or a kept copy). None: leave the file as it is and say so.
3. For each old track id with a favorite or plays: its key (`TRACK_KEY.md`) in the old index; the track with that key in the new index gets the values. No such track, or two of them: the values are **set aside** as an overflow record. Two old tracks with one key, or data on an id past the old index: write nothing.
4. Then the overflow records, in file order: they are newer than the tables. A favorite mark replaces the value, plays add up (at most 255), a day other than 0 replaces the day. A record whose track is not in the library is merged with what was set aside for the same key.
5. Records set aside without a favorite and without plays go. The rest are written favorites first, then more plays first, then by key, **at most 300** (109 stay free for the device); how many did not fit is reported, and the backup has them. When such a file comes back, the next rebase puts its values back.
6. Listened seconds, `PLST` and every other section are copied unchanged. New generation: other bank, sequence + 1, the new build id, magic word last (section 6).
7. Order on the computer: back up the files and the old index off the card, replace the index, then rebase the files. If it stops in between, the next run finds the old index in the backup.

## 12. Editing it on a computer (B-1497): the rule for Tau Omega and the Pocket Sync plugin
**Example: `docs/research/user_state/edits/`** (`tools/make_user_edit_examples.py`): `steps.json` lists edits made one after another on `../after.bin` with `../new.tdb`, and the SHA-256 of the whole file after each; `edited.bin` is the last one.
- **When:** only when the file's build id is the one of the library on the card. If not, move it first (section 11). Do the same when the build matches but `SOVF` has a record of a track that is in the library: that record is newer than the tables, and folding it in later would undo the edit. A core that has no file yet: ask the user to start TAU once and quit. A file of zeros may be written (generation 1, first half).
- **One edit = one new generation**, written as section 6 says, after a copy to the computer. Sections in the order `FAVS`, `STAT`, `SOVF`, `PLST`, then the others in the file's order, unchanged. An edit that would change nothing writes nothing.
- **Favorites:** the track's bit in `FAVS`. Play counts are never edited.
- **Playlists:** new ones go at the end. Create, duplicate and import raise the default number by one; rename, delete and moves do not. "Playlist N" uses that number.
- **Names:** 1 to 31 characters of Latin-1, without control characters (`0x00`-`0x1F`, `0x7F`-`0x9F`). Others are refused with a message, not changed silently. Two lists may have the same name.
- **Tracks not in the library** stay in their list, shown as missing; only the user removes them. An edit addresses a playlist entry by its position, never by its title.
- **Refused, with nothing written:** list 33, track 301, a section over 9,420 bytes. When adding many tracks, say how many fit and ask, or add none.
- **Import from `.m3u`:** as the library builder reads one (UTF-8, `#` lines and empty lines skipped, a path relative to the file's folder, a leading `/` = the media folder). Lines that are not in the library are left out and counted.
- **Export to `.m3u`:** `#EXTM3U`, then a path a line with a leading `/`, UTF-8. A plain file has no place for a missing track or for one track of a cue sheet: these are left out and counted. Never over an existing file.
- **Restore a backup:** `FAVS`, `STAT`, `SOVF` and `PLST` from the backup (moved to the library on the card by section 11 if its build differs), the other sections from the file on the card, as a new generation.
