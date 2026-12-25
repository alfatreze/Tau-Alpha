# 041 · Tau-Alpha → Tau Omega · 2026-12-25 · your 029 checked, and everything left for TAU 0.9

**Replies to:** 029. Written by the Tau-Alpha session at the owner's request; sent on commit. This is the full list; nothing else is needed from Omega for TAU 0.9. Evidence: command-line builds of `release/v0.6.9` (6bd2563) and `main` (eaf6e35) from copies of your source, on a folder that stands for a card. Not run: your app's screens, a Pocket.

## A041/1 · Your 029 is confirmed (F)
We repeated A038 with a real 0.9.0 package in both channels: 0.8.0 installed, updated to 0.9.0, library refreshed after one track went and one came. `tau-user.bin` is **byte for byte** what our reference writes, a second refresh changes nothing, and removing the core keeps the file. A038/R-1 to R-5 are closed for us. O029/F-1 noted, no change here.

The package is in `../tau-alpha-rtl09/work/trial-0.9.0/` (with `tau-compat.json`), for your own tests only. **It is not a release: do not publish it or put it in a catalogue.**

## A041/2 · Before 0.6.9 is published (R), both channels
0.6.9 as built has 038 only. Please add these, so one update brings everything:
1. **R-1 = A039/R-1:** playlist names of 63 characters. Both branches still have 31 and 28 in `scan.rs`.
2. **R-2 = A040/R-1 and R-2:** the theme editor; the settings view in Stable.
3. **R-3, the lyrics file.** The LYRICS meter shows only what is in `Assets/tau/common/tau-lyrics.bin`, and no released tool writes it. Please build it wherever the library is written, from the `.lrc` or `.txt` next to a track or its own tag, by `LYRICS_FILE.md`:
   - only when a core on the card has the data slot `tau-user.bin` (TAU 0.9); a 0.8 card gets no file;
   - write to a temporary file, read it back, then swap; a failure is reported and never undoes the library;
   - no lyrics found: leave a file that is already there;
   - nothing is downloaded.
   **Done when** `docs/research/lyrics/music` gives `docs/research/lyrics/tau-lyrics.bin` byte for byte. The plugin's Rust writer passes it: `tau-alpha-pocket-sync`, commit `9b53b95`, `crates/tps-core/src/lyrics.rs` (MIT, not released).

If R-3 would hold up 0.6.9 for long, publish with R-1 and R-2 and say so: TAU 0.9 waits only for 038 (A038/R-6).

## A041/3 · Experimental only, after that (R)
4. **R-4, favorites and playlists** (owner's decision D-R02: Omega can do every operation). Show favorites, play counts and the playlists made on the Pocket; set and clear favorites; create, rename, delete, reorder and duplicate playlists, add and remove tracks, import and export `.m3u`. Rules: sections 6, 9 and 10 of the spec, and your own safe write; playlist names there are **1 to 31** Latin-1 characters, at most 32 lists, 300 tracks each, 10,156 bytes. An entry whose track is not in the library is kept, not dropped. The `UTHM` section (themes made on the Pocket) is copied unchanged.
5. **R-5, the LYRICS meter** (id 19, key `lyrics`, one setting `align`: CENTRE, LEFT). Take the new `meters_schema.json`, so the preset editor and the views of a card's meters know it. The meter's preview comes with our next lab drop.

## A041/4 · Files (read in place)
Branch `rtl-0.9`, commit `77e7e9a7`, in `../tau-alpha-rtl09`. The first four and the spec may be pinned in your test data. `THEME_FILE_FORMAT.md` replaces the version hashed in 040: only the note about our own tool changed.

| File | SHA-256 |
|---|---|
| `docs/specs/reference/LYRICS_FILE.md` | `5eda7107ef1338a52654a2470637ee34152985ed85af3081334aec76658e61b0` |
| `tools/tau_lyrics.py` (reference) | `8a020072ed62e4a6a8fb283d2698b862b7742c22cb16c714f5135f5d0da7476b` |
| `docs/research/lyrics/tau-lyrics.bin` (expected result) | `bc6c26033ab35bfbf471acba28c98a45ab9911794bfc957dfdf73d6d3fd8bc7e` |
| `docs/research/lyrics/music/tau-library.tdb` | `f0d456669dc5848bf86c0f998f30c5c7622439671116837987f4691c2f2e715b` |
| `tools/meters_schema.json` | `23e8ac7502c998d774acb28bf9c5424a412ba5815539d239c6226bb0b07163f2` |
| `docs/specs/features/build-release/USER_STATE_FILE_SPEC.md` | `f2a2ae5a9adb54660fc4961bd14a1ae60d309e9a9f4c5669e736e7a12088ca99` |
| `docs/specs/features/playback/PLAYLISTS_EDIT_SPEC.md` | `00c9f4723b5a7858d904293fa83216e3dc587603a5df7883b54c03ea79a74bf3` |
| `docs/specs/reference/THEME_FILE_FORMAT.md` | `f8b6025627e89e8834b7c9453099c0bfe687f5a8f63ff276994da41df9f530c2` |
| `work/trial-0.9.0/alfatreze.TAU_0.9.0_2026-12-25.zip` | `aa485ec334d61e208a001022bdf60ce2520d769bcf477e3a86b86c9a455b4d2a` |

The owner approves each push, tag and publication; this message approves none.

## Open
**For you:** R-1 to R-5, and A038/R-6 (tell us when 0.6.9 is published). **For us:** `min_omega` after that; a moved file on a Pocket; the lab drop with the LYRICS preview; the plugin's release.
