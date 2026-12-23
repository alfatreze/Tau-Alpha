# Track key, format 1

The 48-bit ID a user playlist (and an overflow statistics record) uses to name a track, so that it survives a rebuild of the library index. **Tau Alpha defines this format; the Pocket Sync plugin and Tau Omega implement it.** Nothing is added to the library index: every side computes the key from data it already has. Reference code: `tools/track_key.py` (computer) and `fw2/cores/trackkey_core.h` (player), tested against each other by `sim/test_p2_trackkey.py`. Example vectors: `docs/research/track_key/golden_vectors.json`.

## 1. Definition
`h = FNV-1a 64(bytes)` (start `0xCBF29CE484222325`, for each byte `h = (h XOR byte) * 0x100000001B3`, modulo 2^64), folded to 48 bits: `key = (h XOR (h >> 48)) AND 0xFFFFFFFFFFFF`; **a result of 0 is replaced by 1** (0 means "no key"). Stored as **6 bytes, little-endian**. `bytes` is built from:

1. **The path under the library root** (`Assets/tau/common/`, not included), folders separated by `/`, no leading `/`.
2. Put in **Unicode NFC**, then encoded in **code page 437** (one byte per character). macOS reports accented names decomposed: composing first is required.
3. **ASCII `A`-`Z` lowered.** No other letter is changed (`É` and `é` stay different).
4. **Cue tracks only** (one file cut into several tracks): append one `0x00` byte and the track's **first sample** at the file's own rate, u32 little-endian (the value in the index marks section; a cue time `mm:ss:ff` at 44,100 Hz is `(mm*60+ss)*44100 + ff*588`). A file with chapters but no cue is one track and gets no suffix.

A name that cannot be encoded in code page 437 is in no index (the Pocket cannot open it) and has no key.

The player builds the same bytes from the index: album folder, `/` (left out when the folder is empty), file name, lowered, plus the cue suffix.

```
key("Artist/Album/01 Intro.flac")      = F("artist/album/01 intro.flac")
key("Mixes/set.mp3", cue_start=882000) = F("mixes/set.mp3" 00 50 75 0d 00)
```
(`F` = the hash and fold above.)

## 2. Reading a key
To find a track, compute the key of every track of the current index and match. **If two tracks give the same key, neither is chosen**: the entry is shown as unclear (`tk_resolve` returns `TK_AMBIGUOUS`). A key that matches nothing is shown as missing. In both cases the entry is **kept**, never deleted from the file.

## 3. What changes a key
| Change | Key |
|---|---|
| Library rebuilt, tracks added or removed | unchanged |
| Tags edited | unchanged |
| Case of A-Z in a folder or file name | unchanged |
| File or folder renamed or moved | changes: the track drops out of its playlists |
| Cue sheet edited so a track starts elsewhere | changes for that track |

## 4. Collisions
With random 48-bit values the chance that any two tracks of a library share a key is about 1 in 140 million at 2,000 tracks and 1 in 2 million at the 16,384-track limit. Section 2 means such a pair is never played in each other's place. One case it cannot see: a listed track is deleted and another file happens to have its key; at this width it is ignored. A computer tool should warn when it sees two tracks with one key. (The first draft used 32 bits: about 3 % at the limit.)

## 5. For the plugin and Omega
- Implement section 1 and check it against the example vectors (`path`, `cue_start`, the encoded bytes before lowering, the key as 12 hex digits).
- `tau-user.bin` overflow records (`SOVF`) carry the same key: key 6 bytes, plays u8, flags u8, last day u16 (10 bytes, 409 records).
- Playlists are stored as lists of these keys in the `PLST` section of `tau-user.bin` (`../features/build-release/USER_STATE_FILE_SPEC.md`); **the layout inside `PLST` is not defined yet** and comes with the playlist step.
- This replaces the earlier plan of a key section in library index version 3: no index change is needed.

## 6. Not measured
The time the player takes to compute the keys of a large library on the Pocket (it is done once, when playlists are first opened).
