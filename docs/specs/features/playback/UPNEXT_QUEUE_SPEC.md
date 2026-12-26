# Temporary "Up next" queue (0.9 goal 9.4): draft spec

Status: **PARTLY BUILT** (branch `rtl-0.9`, B-1445): Up next, the X menu and the QUEUE page (L1/R1). Differences from the draft: no tab strip and no Left/Right tab switching; Select+X in the QUEUE page clears at once (no hold); Previous from an Up next track goes to the queue track before it. Not built: Add to playlist (9.3), the Help page line, the Now Playing next line, the Pocket gate in the release suite. Scope: `docs/specs/features/build-release/RELEASE_0_9_SCOPE.md` section 3.4. First feature of phase B because it needs no storage, no Omega work and no RTL, and it builds the list UI that favorites (9.2) and playlists (9.3) reuse.

## 1. Behaviour (owner decisions of 2026-12-20 applied)
- **The queue is a small separate tab in the library menu**, not a chord on Now Playing. The library gets a tab strip (HOME | QUEUE; later tabs can join) at the top. **L1/R1 switch tabs, and so do Left/Right when the focus is on the tab strip** (Up from the first list row moves the focus to the strip; Down returns to the list). Left/Right keep paging inside a list as today. A tab is one more entry of the library's own state, not a new top-level view, so Now Playing, Settings and the rest are unaffected.
- **Adding tracks.** In the library, **X opens a small context menu** on the selected track, album or playlist row: Play next, Add to queue, Add to playlist (9.3), Favorite or Unfavorite (9.2). An album or playlist adds all its tracks in order. **Select+X** is the quick Favorite toggle (see `FAVORITES_SPEC.md`). A toast confirms ("Playing next", "Added 12 tracks").
- **Queue tab** lists Up next, then "then: <the main queue's next track>". Keys: Up/Down move, A play now (jump to it and drop the entries before it), X remove, **Select+Up/Down move the row**, Select+X (hold) clear all, B back. The tab strip hint stays visible.
- **Up next plays before the main queue continues.** When the track ends the player takes the head of Up next; when it is empty the main queue continues where it was. Up next never repeats (a played entry is consumed). The main queue's position, shuffle and repeat are not changed by Up next.
- **Sleep and resume:** the sleep record keeps only the playing track (as today); Up next is lost at power-off (RAM only) and the Help page says so. Storing up to 8 ids in the spare record words is a later option.

## 2. Design
- **Pure module `fw2/cores/upnext_core.h`**: a ring of up to 256 u16 track ids (512 B, RAM): `un_push_front`, `un_push_back`, `un_remove`, `un_move`, `un_take`, `un_clear`, `un_count`, bounds and a full-list result (the add is refused with a toast "Queue full (256)"). No allocation; cold code where possible (the heap margin is at its floor: see the scope doc constraint 3; the RAM cost of 512 B and the code must be measured with `tools/check_heap_gap.py` and paid for by P0.3).
- **Queue hook:** `queue_next` / `mp3play_next` ask Up next first. The gapless pre-load of the next track (`GAPLESS_SPEC.md`) must see the Up next head, not the main queue's neighbour: the single function that answers "what plays after this" is changed (`queue_peek` gains the Up next layer in one place), so playback, pre-load and the Now Playing "next" line cannot disagree.
- **Previous** goes back through what was actually played (the queue history already does this for shuffle); an Up next track counts as played history.
- **Shuffle and repeat:** repeat-all wraps the main queue only; repeat-one repeats the current track and ignores Up next until the track is skipped; shuffle never reorders Up next.
- **Library change:** ids are positions in the index; the index does not change while the core runs, so ids stay valid. (A key-based store is only needed for 9.2 and 9.3.)

## 3. Tests and gates
Host: `sim/test_p2_upnext.py` with a C harness over `upnext_core.h`: every operation at the bounds (empty, one, full, wrap of the ring), consume order, remove and move of the head, push-front on a full ring; plus queue integration tests (Up next then main queue continues; shuffle + repeat-all + repeat-one; previous after an Up next track; the pre-load answer equals the next played track). Mutants for each comparison. Pocket proof by the release suite over JTAG (a new gate in `tools/dbg/release_suite.py`): add tracks, play through the boundary gaplessly, no under-run, no resync. Audit entry with its evidence label.

## 4. Risks
Gapless across an Up next boundary is the one to prove on hardware. Heap margin (see above). Key map: L1/R1 become tab switches in the library, so any other use of them there must be removed; X (menu) and Select+X are free in the browser today (`fw2/cores/controls_core.h`, to re-check at build time).

## 5. Decisions
Decided by the owner (2026-12-20): the queue is a tab in the library menu reachable with direction keys or L/R. Sensible defaults taken, to adjust in testing: capacity 256 entries; "Play next" pressed several times stacks in the order pressed (after earlier Play-next entries); Up next is not kept over power-off. The Queue tab is the 14th UI state but not a 14th view table entry.
