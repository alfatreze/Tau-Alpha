# Track key, format 1

The 32-bit ID a user playlist (and an overflow statistics record) uses to name a track, so that it survives a rebuild of the library index. **Tau Alpha defines this format; the Pocket Sync plugin and Tau Omega implement it.** Nothing is added to the library index: every side computes the key from data it already has. Reference code: `tools/track_key.py` (computer) and `fw2/cores/trackkey_core.h` (player), tested against each other by `sim/test_p2_trackkey.py`. Example vectors: `docs/research/track_key/golden_vectors.json`.

## 1. Definition
`key = CRC-32(bytes)`, the IEEE CRC-32 (zlib, Rust `crc32fast`); **a result of 0 is replaced by 1** (0 means "no key"). `bytes` is built from:

1. **The path under the library root** (`Assets/tau/common/`, not included), folders separated by `/`, no leading `/`.
2. Put in **Unicode NFC**, then encoded in **code page 437** (one byte per character). macOS reports accented names decomposed: composing first is required.
3. **ASCII `A`-`Z` lowered.** No other letter is changed (`É` and `é` stay different).
4. **Cue tracks only** (one file cut into several tracks): append one `0x00` byte and the track's **first sample** at the file's own rate, u32 little-endian (the value in the index marks section; a cue time `mm:ss:ff` at 44,100 Hz is `(mm*60+ss)*44100 + ff*588`). A file with chapters but no cue is one track and gets no suffix.

A name that cannot be encoded in code page 437 is in no index (the Pocket cannot open it) and has no key.

The player builds the same bytes from the index: album folder, `/` (left out when the folder is empty), file name, lowered, plus the cue suffix.

```
key("Artist/Album/01 Intro.flac")   = CRC-32("artist/album/01 intro.flac")
key("Mixes/set.mp3", cue_start=882000) = CRC-32("mixes/set.mp3" 00 50 75 0d 00)
```

## 2. Reading a key
To find a track, compute the key of every track of the current index and match. If two tracks give the same key, **the lower track id wins**. A key that matches nothing is **kept** (never deleted from the file) and shown as missing.

## 3. What changes a key
| Change | Key |
|---|---|
| Library rebuilt, tracks added or removed | unchanged |
| Tags edited | unchanged |
| Case of A-Z in a folder or file name | unchanged |
| File or folder renamed or moved | changes: the track drops out of its playlists |
| Cue sheet edited so a track starts elsewhere | changes for that track |

## 4. Collisions
With random 32-bit values the chance that any two tracks of a library share a key is about 0.05 % at 2,000 tracks and about 3 % at the 16,384-track limit. The effect is limited to those two tracks (a playlist entry would resolve to the lower id). A computer tool should warn when it sees one.

## 5. For the plugin and Omega
- Implement section 1 and check it against the example vectors (`path`, `cue_start`, the encoded bytes before lowering, the key).
- Playlists are stored as lists of these keys in the `PLST` section of `tau-user.bin` (`../features/build-release/USER_STATE_FILE_SPEC.md`); **the layout inside `PLST` is not defined yet** and comes with the playlist step.
- This replaces the earlier plan of a key section in library index version 3: no index change is needed.

## 6. Not measured
The time the player takes to compute the keys of a large library on the Pocket (it is done once, when playlists are first opened).
