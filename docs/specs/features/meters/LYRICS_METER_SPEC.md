# Lyrics meter (0.9 goal 9.7): draft spec

Status: **built on branch rtl-0.9, not run on a Pocket** (2026-12-23, B-1456): one file `tau-lyrics.bin` (`../../reference/LYRICS_FILE.md`) instead of a file per track; the meter asks the player for wrapped rows through pack ABI 1.3 (`lyric`); one setting, ALIGN. Extractor in Omega not built. The draft below is kept as written. Drafted 2026-12-20. Scope: `RELEASE_0_9_SCOPE.md` section 3.7. Last phase (F): needs a pack API bump and Omega's extractor. Defaults below are taken without owner input (D-R02 item 5).

## 1. Behaviour
A meter view that shows lyrics for the playing track: three lines (previous, current, next) with the accent colour on the current line. **Synced lyrics** (timed lines) scroll by playback time; **unsynced lyrics** scroll by playback progress (an estimate, labelled as such by a subtle mark). Without lyrics the meter shows the title and artist instead of an empty screen. After a seek the line is re-found from the new position.

## 2. Design
- **Omega extracts** the lyrics (ID3 USLT/SYLT, Vorbis `LYRICS` and `UNSYNCEDLYRICS`, or an `.lrc` file next to the track), folds them to Latin-1 (transliterating or dropping what does not fit, the same rule as tags) and writes a compact sidecar per track: `Assets/tau/common/tau-lyrics/<trackkey>.tlr` (timed lines, or plain lines for unsynced), capped at 16 KiB per track; a flag in the index details record says a sidecar exists.
- **Firmware** reads the sidecar at track start into a small PSRAM buffer (the cover-art sidecar is the precedent: `library.c:217-228`, with music streaming **quiesced** around the card read, the hazard in `meters_packs.c:14-21`). A pure module `fw2/cores/lyrics_core.h` parses and seeks (line for time, line for fraction) with bounds checks.
- **Pack API extension:** the host function table (`fw2/ui/meters_packs.c:62`) gets `lyric_line(now_ms, which)` and `play_pos_ms()`, **versioned** so shipped packs keep working (a pack declares the API version it needs; an older firmware refuses a newer pack cleanly). The lyrics meter is a normal wasm pack (D-M15: every meter needs a wasm module of its drawing source, with its native twin) drawing three lines.
- Draw cost scales with characters on screen (one `OP_CHAR` per glyph): three lines at most, truncated with an ellipsis; the meter budget (`meter_budget_core.h`) steps it down if it is slow.

## 3. Omega (all operations)
Extractor and sidecar writer; a preview of the lyrics for a track; edit or replace a sidecar; rebuild with the index; remove all sidecars; backup before replacing. A cross-project task; the message to Omega is sent after the owner approves the spec.

## 4. Tests and gates
Host: the sidecar parser and seek (timed, untimed, empty, oversize, corrupt CRC), the API version negotiation (old pack on new firmware, new pack on old firmware), line scrolling at seek, mutants; Omega's extractor against a corpus (USLT, SYLT, Vorbis, `.lrc`, odd encodings). Pocket proof: play a track with lyrics, seek, sleep and wake; the quiesce hazard (no under-run when the sidecar is read); heap gap (cold code, PSRAM buffer). Audit entry per step.

## 5. Risks
The pack ABI change touches shipped packs (versioned, old packs unaffected); Latin-1 only (non-Latin lyrics lose characters); large lyrics (the cap); synced lyrics need exact positions after VBR seeks (the TSEK table helps).

## 6. Defaults taken
Sidecar under `common/tau-lyrics/` keyed by track key; 16 KiB cap; synced and unsynced both supported; the meter shows title and artist when there are no lyrics.
