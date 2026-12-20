# User-state file `tau-user.bin` (0.9 groundwork P0.1): draft spec

Status: **DRAFT, not built.** Written 2026-12-20 from the owner's decisions of the same day (D-R01). Scope doc: `RELEASE_0_9_SCOPE.md` (sections 2 and 3.0). Everything marked *unknown* has not been measured.

## 1. What it is
One new save-RAM data slot that keeps what the player learns about the listener: **favorites** (9.2), **user playlists** (9.3) and **play statistics** (9.5). Same family as `tau-meter-settings.bin` (`fw2/cores/mset_file_core.h`): the CPU never writes an SD file; the Pocket host persists the slot at Quit or power-off; a crash loses the changes since the last host write.

## 2. Decisions (owner, 2026-12-20)
- **One slot, exactly 128 KiB (131,072 bytes).** The Pocket refuses any other size later, so the number is final once shipped.
- **Tau Omega may write the file** (not only read it). See section 6 for the rule that keeps two writers safe.
- All nine 0.9 goals are in scope (D-R01), so the layout reserves room for all three users.

## 3. Layout (proposal)
Two generations of 64 KiB (bank A, bank B), the pattern of `mset_file_core.h`: a generation is written whole into the older bank, header last (magic word last of all), so one complete generation always exists. Inside a generation a header (magic `TUSR`, version, section count, sequence, build id of the library index, CRC-32) is followed by sections, each with its own id, length and CRC-32, so a reader skips a section it does not know:

| Section | Content | Size at the limits |
|---|---|---|
| `FAVS` | bitmap keyed by track key | 16,384 tracks = 2 KiB |
| `STAT` | per track: play count u8, last-played day u16 (3 B); global listen seconds u32 | 48 KiB at 16,384 tracks |
| `PLST` | user playlists: n x (name index, count, list of track keys, 4 B each) | the rest: about 12 KiB per generation (about 3,000 keys) |

**Open problem:** 64 KiB per generation leaves only about 12 KiB for playlists once statistics hold the full 16,384 tracks. Options for the owner: (a) accept it (a real library rarely fills every stat record; records are written only for tracks that were played: a sparse list of (key, count, day) at 8 B would fit the typical 1,000 played tracks in 8 KiB); (b) keep statistics sparse and keep the bitmap; (c) make the generations unequal. Recommendation: **(a) sparse STAT records** so the budget follows use, not library size. *Unknown:* the real distribution of played tracks.

## 4. Keys
Track ids are not stable across an index rebuild (u16 positions). Every record uses the **track key** (P0.2): a 32-bit hash of the track path (plus the cue segment for cue tracks), written by Omega into the library index (index version 3, 4 B per track) so the firmware maps key to id once at load. A moved or renamed file loses its flag (owner decision pending: fall back to a title, album and duration hash). The generation header holds the index `build_id` for fast invalidation.

## 5. Package and install changes
`data.json` slot entry with the exact size and a "no seed file" parameter (bit 5 trick of KB-254/KB-255) or an installed seed file; the bridge region and the settings word for the slot; `tools/package_dev_build.py` and `tools/check_tau_package.py`; the compatibility manifest (`tau-compat.json` gets the slot size and file version; `min_omega` follows the rule that no unreleased Omega is named); the Pocket Sync plugin and Tau Omega read, and now may write, the file. A core without the slot (0.8.0) keeps working: an older firmware ignores the data.json entry it does not have, and a 0.9 core on a card without the file creates it empty (to verify on a Pocket: *unknown*).

## 6. Two writers: the rule
The host and Omega never touch the file at the same time (the file is on the card, which Omega edits only while the card is in the computer, and the Pocket writes it only while the card is in the Pocket). Omega **must write with the device's protocol**: build the new generation in the older bank, header last, bump the sequence, keep the CRCs, preserve sections it does not understand byte for byte, refuse to write if the version is newer than it knows. The Python reference (`tools/user_state.py`, to be written next to `tools/meter_settings.py`) and the firmware core are tested against each other (`sim/test_p2_ustate_file.py`, the pattern of `sim/test_p2_mset_file.py`), including a power-cut test at every write step. Risk to watch: an Omega bug that corrupts both generations loses the user's favorites; Omega keeps a backup copy before every write.

## 7. Work and gates
1. `fw2/cores/ustate_file_core.h` (pure, stateless like `mset_file_core.h`, cold code) with host tests and mutants; heap cost must fit after P0.3.
2. `tools/user_state.py` reference and the cross test.
3. data.json, bridge region, packaging, manifest, installer.
4. Omega: reader, writer, backup, track key in the index (an Omega-repo task, message to Omega after the owner approves this spec).
5. Pocket proof: write, quit, power-cycle, read back (evidence label HARDWARE only when run); sleep and wake; a card swap between Pocket and computer.

## 8. Not decided
Track-key fallback for moved files; the statistics-flush moments (the sleep record at host command 00A0 may or may not make the Pocket persist a snapshot: *unknown*); a "reset statistics" action; the playlist name store (auto-names plus rename by Omega).
