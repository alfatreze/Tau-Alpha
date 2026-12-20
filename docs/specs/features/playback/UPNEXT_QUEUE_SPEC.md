# Temporary "Up next" queue (0.9 goal 9.4): draft spec

Status: **DRAFT, not built.** 2026-12-20. Owner goal (2026-12-18): a Winamp-style temporary playlist for on-the-fly playing. Scope: `docs/specs/features/build-release/RELEASE_0_9_SCOPE.md` section 3.4. First feature of phase B because it needs no storage, no Omega work and no RTL, and it builds the list UI that favorites (9.2) and playlists (9.3) reuse.

## 1. Behaviour (what the listener sees)
- In the library browser, on a track, album or playlist row: **X = Play next** (goes to the front of Up next), **L1 = Add to queue** (back of Up next). Both are free keys there today (`fw2/transport/browser.c`; the scope doc lists X, L1 and R1 as free). An album or playlist adds all its tracks in order.
- A toast confirms ("Playing next", "Added 12 tracks") and shows the count.
- **Up next plays before the main queue continues.** When the current track ends, the player takes the head of Up next; when Up next is empty it continues the main queue where it was. The main queue's position, shuffle and repeat are not changed by Up next, and Up next never repeats (a played entry is consumed).
- New **Queue view** (the 14th view; one entry in the view table, `fw2/cores/view_core.h`): lists Up next, then "then: <main queue's next track>". Keys: Up/Down move, A play now (jump to it, dropping the entries before it), X remove, L1/R1 move the row up/down, Select+X clear all, B back. Opened from Now Playing with a free chord (proposal: Select+R1, free per `fw2/ui/nowplaying.c`) and from the Home list.
- Sleep and resume: the sleep record keeps only the track playing (as today); Up next is **lost on power-off** (RAM only) and is stated in the Help page. An optional later step stores up to 8 ids in the spare record words (not in this spec).

## 2. Design
- **Pure module `fw2/cores/upnext_core.h`**: a ring of up to 256 u16 track ids (512 B, RAM): `un_push_front`, `un_push_back`, `un_remove`, `un_move`, `un_take`, `un_clear`, `un_count`, bounds and a full-list result (the add is refused with a toast "Queue full (256)"). No allocation; cold code where possible (the heap margin is at its floor: see the scope doc constraint 3; the RAM cost of 512 B and the code must be measured with `tools/check_heap_gap.py` and paid for by P0.3).
- **Queue hook:** `queue_next` / `mp3play_next` ask Up next first. The gapless pre-load of the next track (`GAPLESS_SPEC.md`) must see the Up next head, not the main queue's neighbour: the single function that answers "what plays after this" is changed (`queue_peek` gains the Up next layer in one place), so playback, pre-load and the Now Playing "next" line cannot disagree.
- **Previous** goes back through what was actually played (the queue history already does this for shuffle); an Up next track counts as played history.
- **Shuffle and repeat:** repeat-all wraps the main queue only; repeat-one repeats the current track and ignores Up next until the track is skipped; shuffle never reorders Up next.
- **Library change:** ids are positions in the index; the index does not change while the core runs, so ids stay valid. (A key-based store is only needed for 9.2 and 9.3.)

## 3. Tests and gates
Host: `sim/test_p2_upnext.py` with a C harness over `upnext_core.h`: every operation at the bounds (empty, one, full, wrap of the ring), consume order, remove and move of the head, push-front on a full ring; plus queue integration tests (Up next then main queue continues; shuffle + repeat-all + repeat-one; previous after an Up next track; the pre-load answer equals the next played track). Mutants for each comparison. Pocket proof by the release suite over JTAG (a new gate in `tools/dbg/release_suite.py`): add tracks, play through the boundary gaplessly, no under-run, no resync. Audit entry with its evidence label.

## 4. Risks
Gapless across an Up next boundary is the one to prove on hardware. Heap margin (see above). Key conflict: L1/R1 are used by the Now Playing page for other things; the browser keys must be re-checked at build time (`fw2/cores/controls_core.h`).

## 5. Decisions for the owner
1. Keys: X Play next, L1 Add to queue (proposal); the chord to open the Queue view.
2. Capacity 256 entries (proposal), and whether Up next survives power-off (proposal: no).
3. Whether "Play next" repeated several times stacks in the order pressed (proposal: yes, newest goes after the previous Play-next entries, like Winamp's "Play next" stacking, not in front of them).
