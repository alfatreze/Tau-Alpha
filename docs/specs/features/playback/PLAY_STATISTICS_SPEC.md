# Track statistics and play metrics (0.9 goal 9.5): draft spec

Status: **PARTLY BUILT** (branch `rtl-0.9`, B-1443): counting plays and listened time, the Home rows MOST PLAYED and RECENT (top 50), two rows on the About page. Not built: the Stats page, Reset statistics, Omega's side. Storage: section `STAT` of `tau-user.bin` (`../build-release/USER_STATE_FILE_SPEC.md`). Owner requirement (2026-12-20): **know every played track, even for large lists**, and consider a central location versus per-album storage.

## 1. Central or per album? Central (one file), with the Mac as the long-term store
- **Per-album or per-track files are not possible on the device:** the CPU never writes SD files; the only persistence is the settings register file and one save-RAM file per data slot, written by the Pocket host. So the device keeps **one central table**.
- **The table is dense**, so it has a slot for every track of a library at the limit (16,384 tracks x 3 B = 48 KiB): no played track can be lost for lack of room. A play count is a u8 that saturates at 255; the last-played day is a u16; a global listen-seconds counter (u32) is kept once.
- **Tau Omega keeps the unlimited history on the computer** (its own database, keyed by track path): at each sync it reads the card's table, computes the delta since it last saw each track (card count minus the last value it merged), and adds it to its history. The card table is therefore a *recent* counter and never needs to be reset or trimmed; if a count has saturated at 255 Omega still has the true total, and an optional "rebase" operation lowers card counts after merging. Per-album and per-artist statistics are views Omega computes from the history, not storage.

## 2. What counts as a play (defaults, to adjust in testing)
A track counts as **played** when it has been heard for at least 50% of its length or 30 seconds, whichever comes first, counted in real time of audio output (scrubbing and seeking do not add to it). A track left before that point counts as a **skip** (kept as a count in the same record only if there is room: 1 byte; otherwise statistics keep plays only: decision below). Repeat-one counts one play per full loop. Cue tracks count per cue track (the track key includes the segment). The rule is a pure function (`fw2/cores/stats_core.h`: input listened ms, track length ms, ended flag; output none/skip/play) with tests and mutants.

## 3. Device behaviour
- Recording: on a track change or a stop, the rule above updates the table in RAM (a small write-through window, not the whole table) and marks the state dirty; the flush follows the lazy rule used by the settings (`SF_LAZY_FIRST`: never during streaming; at pause, at menus and at sleep). The host persists the slot at Quit or power-off; the sleep record flush may or may not make the Pocket persist the slot (*unknown*, to test: it decides how many plays a pulled card can lose).
- Views: an Info-style **Stats page** (total hours, tracks played, plays today/this week from the day counter, top 10 played) and two new Home rows built as queues (new kinds): **MOST PLAYED** (top N by count) and **RECENT** (by last-played day, then count). Both play and shuffle like any list.
- Privacy: everything stays on the card and the Mac; no network.
- **Reset:** a Settings action ("Reset statistics", with a confirm prompt) clears the dense table (it first asks Omega-style backup: the device cannot back up, so the confirm text says it cannot be undone; Omega's history keeps the past).

## 4. Omega operations (all of them, D-R02)
View and export (CSV and JSON); per-track, per-album, per-artist and per-playlist views; reset the card table or one track; rebase after merge; remap at index rebuild; fold `SOVF`; restore from a backup; all writes follow the no-data-loss rules (`USER_STATE_FILE_SPEC.md` section 6).

## 5. Tests and gates
Host: `sim/test_p2_stats.py` (the play rule at its boundaries: 50% and 30 s, short tracks, seeks, repeat-one, cue segments; saturation at 255; the dense table at 16,384 tracks; the day counter around midnight and a missing wall clock; MOST PLAYED and RECENT ordering and ties; mutants); codec round trip against `tools/user_state.py`; Omega merge delta arithmetic (an Omega-side test, a cross-project task). Pocket proof through the release suite: play a track past the threshold, quit, power-cycle, the count is there; a skip; sleep and wake; heap gap (the table is 48 KiB in the save RAM, not in the heap: the working RAM cost is the small window; to measure). Audit entry with its evidence label.

## 6. Risks
The host writes the slot only at Quit or power-off. The wall clock may be missing or wrong (the host command 0090 gives it; without it the last-played day stays 0). Playlist space shrinks to about 2,000 entries because statistics are dense. A library above 16,384 tracks does not exist (the index limit).

## 7. Decisions
Defaults taken (adjust in testing): the 50% / 30 s rule; skips counted (1 byte, taken from the playlist budget if needed); central dense table; the Mac as long-term store. Open for the owner: whether skips matter enough to spend the byte; whether Omega's history should keep counts under the old path for a moved file (proposal: yes, by matching on title, album and duration when the path is new).

**Owner decision, 2026-12-22: skips are dropped.** No skip count is stored (it does not fit, `USER_STATE_FILE_SPEC.md` section 9); this replaces the "skips counted" default above. A track left before the threshold is simply not counted.
