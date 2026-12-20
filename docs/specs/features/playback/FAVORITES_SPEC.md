# Favorites (0.9 goal 9.2): draft spec

Status: **DRAFT, not built.** 2026-12-20. Scope: `RELEASE_0_9_SCOPE.md` section 3.2. Depends on the user-state file (`../build-release/USER_STATE_FILE_SPEC.md`, section `FAVS`, decided D-R01) and the track key (P0.2); needs the Up next view's list primitives (`UPNEXT_QUEUE_SPEC.md`) but not its code.

## 1. Behaviour
- A favorite is a per-track flag. **X toggles it** on the selected track in the library, and **Select+A** toggles it for the playing track on Now Playing. A mark (a star; the Latin-1 font has none, so either a custom glyph in the 191-glyph set if a cell is free or a prefix character such as `*`) shows next to a favorite in lists and on Now Playing.
- New Home row **FAVORITES**: all favorite tracks, built as a normal queue kind `BK_FAVS` (`library_build_queue`), so it plays, shuffles, repeats and resumes through the sleep record like any list (resume stores `kind` and `parent`; a favorites queue is rebuilt from the flags).
- The flag set is stored in the user-state file; the host writes it at Quit or power-off, so a crash or a pulled card can lose the changes of the last session. The toast says "Favorite" / "Removed"; nothing else is promised to the listener.
- Tau Omega shows favorites and may export them as an `.m3u`; since Omega may now write the file (D-R01), it may also set or clear flags (for example from a Mac view), using the device's two-generation protocol.

## 2. Design
- **Pure module `fw2/cores/favs_core.h`**: a bitmap over track ids (16,384 bits = 2 KiB RAM) rebuilt at load from the stored key list; `fv_get`, `fv_set`, `fv_count`, `fv_next` (iteration for the queue builder). The stored form is the sorted key list or the key bitmap (a list is smaller for few favorites: 4 B each; the bitmap form is 2 KiB flat): the file codec picks the smaller. Keys come from the index's key section (P0.2).
- **Load:** at boot and after a library change, map stored keys to ids (one pass over the key section, a hash probe table or a sorted merge); keys that match no track are **kept** in the file (the file may belong to a library with more tracks) and not shown.
- **Browser:** the row mark is drawn in the existing row renderer; the toggle updates the bitmap and marks the state dirty; the flush is lazy and never during streaming (`SF_LAZY_FIRST` pattern).
- **No new storage kind in the index:** the index stays read-only (the Omega-regenerated file); only `tau-user.bin` carries the flags.

## 3. Tests and gates
Host: `sim/test_p2_favs.py` over the core (set, clear, count, iterate at the 16,384 limit, a key that matches no track, duplicate keys), the file codec round trip against `tools/user_state.py`, a queue-kind test for `BK_FAVS` (order, shuffle, resume), mutants. Pocket proof: toggle, quit, power-cycle, the flag is back; sleep and wake; a card swap with Omega editing the file; heap gap measured (`tools/check_heap_gap.py`). Audit entry with its evidence label.

## 4. Risks
A moved or renamed file gets a new key and loses its flag (decision below). The host writes only at Quit or power-off (unknown: whether the sleep record flush also persists the slot). The star glyph may need a font change (the font memory is about 24 M10K and was timing-limited: a prefix character avoids any RTL).

## 5. Decisions for the owner
1. How a moved track keeps its flag: (a) path hash only (a move loses it; recommended for 0.9: simple, predictable), (b) fall back to a title, album and duration hash when the path hash misses (keeps flags across reorganising folders; costs a second key per track).
2. The mark: a custom star glyph, or a prefix character.
3. Whether FAVORITES sorts by artist and title, or keeps the order the flags were set (proposal: library order).
