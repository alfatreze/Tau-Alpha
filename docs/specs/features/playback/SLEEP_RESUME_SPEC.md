# Sleep and exact resume (Pocket sleep, no user-visible save states)

Status: **built (B-1353) and covered by host and RTL-simulation tests; fit queued; nothing run on a Pocket.** As built: the RAM is `tau_save_ram` (64 words) plus `tau_sleep_ctl.sv` (the handshake, not a separate `tau_sleep_ram.sv`); MMIO 0x68 (control: read [31] built in, [0] load_pending, [15:8] 00A0 count, [23:16] 00A4 count; write bit 0 clears load_pending), 0x1F8 (index), 0x1FC (data); the record has one extra word, the shuffle anchor (w9); it is written every 250 ms while playing and at once on a change; `maxloadsize` is 256; macro `TAU_SLEEP` (bundle `tools/sleep_qsf_append.txt`); `sleep_supported` is set by `package_dev_build.py` when the fit manifest lists `TAU_SLEEP`. The diagnostic rows of 3.6 are not built yet. Original status: **specification and plan (B-1352).** Owner request 2026-12-18: "sleep support so that I can resume exactly where I was; save states and Memories are wholly unneeded." Owner's SpectrumDeck already has working Pocket sleep and is the reference (section 7).

Evidence labels: **docs-verified** (Analogue's text via the `analogue-pocket-dev` skill, KB-016/KB-017), **source-verified** (read in a source tree), **hardware-confirmed** (our own Pocket result), **unknown** (to be measured, section 6).

## 1. Goal and non-goals

* Press the Pocket's power button while TAU plays; wake it; TAU is where it was: same track (or cue segment, or chapter position), **the same position to the sample pair**, same queue (including a shuffle order), volume, tempo, repeat/shuffle, and the same screen. Playing stays playing, paused stays paused (default, section 3.4).
* Not a goal: user save states, Memories slots, a snapshot of RAM or the CPU. The "state" is a small **resume record**.
* Today (hardware-confirmed, B-1146): a direct power-off flushes our nonvolatile save file, and the persist words give a coarse resume (track and whole seconds, `LIB_POS`/`LIB_ID`, `MEDIA_LIBRARY_0.4_SPEC.md` section 8). The owner reports the Pocket offers no Sleep for TAU. This spec adds sleep and keeps the coarse resume as the fallback.

## 2. What the Pocket requires (docs-verified, KB-016, KB-017)

* `core.json` `framework.sleep_supported: true` (framework 2.1 or later; SpectrumDeck uses `version_required` 2.1). Sleep is built on the **save state** host commands `0x00A0` (start/query) and `0x00A4` (load/query); a core that cannot answer them gets only power off. So a savestate interface is unavoidable; what goes into it is the core's business.
* The core answers: `supported`, `addr` (a bridge address where the blob lives), `size` (what a save reads), `maxloadsize` (what a load may write), and the handshake `ack` / `busy` / `ok` / `err` for each command. The template `core_bridge_cmd.v` (already in `src/fpga/core/`) implements the command side; `core_top.v` today ties every savestate input off (`savestate_supported = 0`, lines 372 to 385) and `core.json` says `sleep_supported: false`.
* NES/NGPC use a blob at `0x4000_0000`; the NES sets `maxloadsize` to `size + 0x1000` (KB-016, source-verified). SpectrumDeck: blob at `0x4000_0000`, 128 KiB plus 256 B header (source-verified in the owner's tree).

## 3. Design

### 3.1 Resume record v1 (the blob)

256 bytes, fixed, little-endian words, at bridge `0x4000_0000` (region 4 is free: 2 = persist words, 3 = meter save RAM, `core_top.v` lines 330 to 331). Two **generations** (A at +0, B at +128, 128 B each) so a record read while the CPU writes is never trusted half-written: each carries a sequence number and a CRC-32, the newest valid one wins (the pattern of `tau-meter-settings.bin`, `METER_SAVE_FILE_SPEC.md`, hardware-confirmed B-1146). One generation:

| Word | Content |
|---|---|
| 0 | magic `TSLP` |
| 1 | record version (1), generation size |
| 2 | sequence number (increments at every write) |
| 3 | `CORE_VERSION` of the bitstream (a record from another bitstream or layout is ignored) |
| 4 | library `build_id` (low 31 bits; a rebuilt library discards the record, as `LIB_ID` does) |
| 5 | flags: playing, held, repeat (2 bits), shuffle, view id, cue-active, chapter-active |
| 6 | queue source (kind, parent) and queue position (what `library_build_queue` needs to rebuild the same queue) |
| 7 | shuffle seed (so the same order comes back; today the seed is `cycles()`) |
| 8 | current track id |
| 9 | position, **exact source sample pairs** (for a cue track relative to its segment start, as `np.pos`) |
| 10 | volume, ReplayGain mode, tempo or varispeed index |
| 11 | settings that change playback and are not persisted elsewhere (to be listed in stage 1) |
| last | CRC-32 of the words before it |

Field list is final only after stage 1 has read the queue and settings code (queue restore, `cue_glue.c`, `track_start.c`); the interface in section 3.3 does not depend on it.

### 3.2 Write-through, not "build it on request"

The firmware keeps the record **current all the time** (every 250 ms while playing, at once on any change of track, queue, volume, tempo, pause or view), writing the inactive generation then flipping the sequence. The RTL then answers `00A0` immediately and the Pocket reads a record that is at most 250 ms old, with no wait for the CPU's main loop (which can stall for 20 ms or more, `PCM_RING_HW_DESIGN.md`). This is the structure `tau_save_ram.sv` already proves for the meter file ("Quit may come at any moment"). The cost: a record up to 250 ms behind the true position on a save; that is below what a listener can place, and a finer cadence (every pass) is a one-line change if the owner wants it exact to the millisecond.

If the measurements of stage 4 show the Pocket reads the blob while the CPU still runs and tears it often, the fallback is a handshake: `00A0` raises a "freeze" flag, the CPU writes a final generation and acknowledges (the engine of SpectrumDeck does this with `cdc_mailbox`). It is designed in, off by default.

### 3.3 RTL: `tau_sleep_ram.sv`

* One true dual-port RAM of 256 B (64 words; one M10K): bridge side (`clk_74a`) at region 4, CPU side (`clk_sys`) through MMIO index/data/status like `tau_save_ram.sv`.
* The `00A0` / `00A4` handshake in `clk_74a`: `supported = 1`, `addr = 0x4000_0000`, `size = 256`, `maxloadsize = 256` (first try; see 6 for the NES's `+0x1000`). `00A0`: `ack`, `busy`, `ok` at once (write-through); `00A4`: after the bridge has written the blob, set a `load_pending` flag the CPU reads, then `ok`. The engine never blocks on the CPU.
* Bridge read path follows the one-word-lag rule (KB-001, KB-008; the module header of `tau_save_ram.sv`): latch the address at the strobe, answer the next transaction.
* Counters for the Info page (sections 3.6 and 5): number of `00A0` queries, saves, loads, last result code, the last host command seen.
* Reuses, from the owner's SpectrumDeck, the CDC discipline only where a CPU handshake is needed (`cdc_mailbox.sv`, 60 lines, formally proven there); the SDRAM DMA of `sd_savestate_engine.sv` is not needed (1,070 lines, most of it for 128 KiB of RAM).

### 3.4 Firmware (`fw2/`)

* `fw2/cores/sleep_core.h` (pure, host-tested, mutants): encode, decode, CRC, generation choice, validation (magic, versions, `build_id`), and `sleep_snapshot()` / `sleep_plan()` between the record and the player's state.
* **Write-through**: in the main pass, when the state changed or 250 ms passed, `sleep_store()` writes the record through the MMIO window.
* **Apply**: at boot after the library is loaded, and whenever `load_pending` is set while running: validate; if it holds a record newer than the one in use and it matches the library, rebuild the queue (`library_build_queue` plus the stored seed), start the track at the exact pair (the absolute seek path of the scrub, `MPA_SEEK_ABS`, or `MPA_PLAY_MARK` for a cue or chapter start), restore volume, tempo, repeat, shuffle and view, fade in over about 300 ms. Playing or held as saved (default; an option "Wake paused" can follow). Any mismatch: ignore the record, boot as today (coarse resume).
* A record is never trusted over the library: if the track's file is missing, unreadable or shorter than the position, fall back to the start of that track, then to the coarse resume.

### 3.5 `core.json` and compatibility

* `sleep_supported: true` only on the build that passes the Pocket round trip (stage 5); the diagnostic and dev builds may enable it earlier.
* A new bitstream feature: bump `CORE_VERSION` and add a firmware/bitstream feature bit so a mismatched pair is refused (`check_fw_bitstream_pair.py`, the probe-vs-version rule in the owner's notes). A fit is needed (about 1 h 40).
* `tools/tau_compat.py`: the record layout version enters the manifest facts (like `persist_layout`), so Tau Omega can tell a card that carries a record it cannot read. Index and library formats are unchanged.

### 3.6 Diagnostics

Info page rows (Diagnostic Build): sleep saves, loads, rejects (why), record age at the last load, last host command. Registered as a diagnostic feature (`fw2/diag_features.json`, project rule 5), not a bare `#if`.

## 4. Edge cases

| Case | Behaviour |
|---|---|
| Library rebuilt or changed while asleep (card swapped in a PC) | `build_id` mismatch: record ignored, normal boot. |
| Card removed or a different card | Same; the track path is validated before use. |
| Sleep during a scrub | Resume at the playing position, not the scrub target (the target is a UI state, not a position). |
| Sleep on a cue track, a chapter, a book | The record stores the track id and the exact pair; cue segments and chapters come back through the same paths as normal play. |
| Shuffle | The same order returns (seed and queue position stored). |
| Sleep while paused | Wakes paused. |
| Very long sleep (battery empty, power off) | The Pocket decides; the coarse resume still works after a power-off. |
| Corrupt or half-written record | CRC fails, the other generation is used, else ignored. |
| Core quit normally | Persist-word resume as today; the sleep record is not used outside a `00A4` load or a boot with a fresh record flagged by the Pocket (open question 6.2). |

## 5. Plan

Order is the owner's; each stage ends with its gates and an `AUDIT_TRAIL.md` entry. Stages 1 to 3 need no fit and no Pocket.

1. **Record and firmware halves (host).** `sleep_core.h` plus tests and mutants (round trips, torn generations, CRC, version and library mismatch, every field); queue, seed and cue state capture and apply against fakes; field list frozen. Full `make test-host`.
2. **RTL engine and bench.** `tau_sleep_ram.sv` and a testbench against the template `core_bridge_cmd.v` handshake (`sim/tb_tau_save_ram.v` is the pattern: both clock domains, the one-word-lag read, back-to-back access, a mutation hook that must fail the bench); the CPU handshake variant under SymbiYosys if it is built.
3. **Integration bench.** Wire into `core_top.v`, MMIO map in `fw2/platform/mmio.h`, the real-CPU SoC bench (`sim/tb_save_soc.v` pattern): firmware writes, bridge reads, bridge writes, firmware applies. `test-rtl`.
4. **Fit and DEV build.** One `apdt quartus-fit` (owner's approval; "expect it done around HH:MM", about 1 h 40) with `sleep_supported: true` in the dev build and the diagnostic rows. Install through `tools/install_dev_core.py` (dry run first, owner's yes).
5. **Pocket ladder** (record every result with an evidence label):
   1. the host sends `00A0`: counters show the sequence and the blob read back decodes (via the report or the JTAG tool);
   2. sleep while playing, wake: position within 0.3 s of the pause instant, same track, state as saved;
   3. paused; 4. a cue track and a chapter book; 5. shuffle (the next track is the one that would have come); 6. library rebuilt between (record discarded, coarse resume); 7. sleep during a scrub; 8. repeated sleep and wake (ten times); 9. sleep, power off, power on;
   10. what the Pocket does around sleep (core reloaded or kept; Reset Enter; the order of `00A4` and boot): this settles section 6.
6. **Release.** `sleep_supported: true`; `tau-compat.json` and `omega_compat.json` updated together with the manifest facts; heap and gate checks (`check_heap_gap.py`: the record code is small, a few hundred bytes of text); CHANGELOG, user text (sleep needs no setup).

## 6. Open questions (unknown until stage 5.10)

1. **Does the Pocket reload the bitstream before it sends `00A4` on wake?** Neither the skill's notes nor SpectrumDeck's documents say. The design works either way (apply at boot and when `load_pending`), but the timing of the library load decides whether the apply can wait for it.
2. **How does boot know a wake from a fresh start?** If the Pocket gives no signal other than the `00A4` load, a record present at boot is only applied once `00A4` has delivered it; a stale record in the RAM after a power-off must not resume. Stage 5.10 measures it; until then the sequence number plus a "delivered by the bridge" flag in the engine is the guard.
3. `maxloadsize`: 256 or `256 + 0x1000` (the NES value). First try 256.
4. Whether the Pocket shows the Memories menu for a core with savestate support. Harmless if it does (a save state is 256 bytes and resumes the same way), but the owner may not want it; no known way to hide it.
5. Write cadence (250 ms, or every pass).
6. Default on wake: as saved (proposed) or always paused.

## 7. Provenance and licence

* The owner's **SpectrumDeck** (GPL-3.0 as a whole, which includes third-party GPL code) has working sleep. Project rule 7 forbids copying copyleft code into this Apache-2.0 repository. **Owner decision, 2026-12-18: SpectrumDeck is the owner's own project and full permission is given to reuse its code.** Checked on that basis: `src/fpga/core/sd_savestate_engine.sv` (3 commits) and `src/fpga/core/cdc_mailbox.sv` (2 commits) were written only by the owner, carry no third-party header, and so can be relicensed to Apache-2.0 by their copyright holder. `core_bridge_cmd.v` there is Analogue's template and is already in this tree. Nothing else from SpectrumDeck (the Z80 core, the paging and AY logic, the companion) is to be copied: those parts are not the owner's alone.
* Anything taken is added with an SPDX Apache-2.0 header and an entry in `docs/legal/PROVENANCE.md` naming the source file and this decision, in the same commit.
