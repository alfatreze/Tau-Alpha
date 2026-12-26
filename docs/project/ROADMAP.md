# Roadmap: the one ordered list of what is next

**Refreshed 2026-12-20 (Claude), after v0.8.0.** The order is **proposed**; the owner sets it. Items marked *(owner)* need a decision before work starts. This is the only document that says what comes next; every other plan or spec is a design, not an order.

Where things stand: `docs/project/CURRENT_STATUS.md`. Evidence and history: `docs/project/AUDIT_TRAIL.md` (B-NNN). Decisions: `docs/project/DECISIONS.md`. Open defects: `docs/project/issues/`.

## 0a. Release 0.9.0 (2026-12-26): what is left

| # | Item | Who |
|---|---|---|
| 1 | The Pocket checks listed in `CURRENT_STATUS.md` | **done** (owner, 2026-12-26) |
| 2 | Pocket Sync plugin 0.6.0: merge and release | **released** 2026-12-26 |
| 3 | Merge `rtl-0.9` into `main`, build the release from the merge, install it on the card, a last look | merged, built and installed (B-1530); no look recorded |
| 4 | Publish v0.9.0, compare the assets with `SHA256SUMS.txt` (rule 8); tell Tau Omega (pack ABI 1.4) | **done** 2026-12-26 (B-1532, message 044) |
| 5 | Publish the SDK and the meters repositories for pack ABI 1.4 | owner's word, then Claude |
| 6 | Upload `docs/images/social-preview-1280x640.png` in the GitHub settings | owner |

## 0. What is true today (2026-12-20)

- **Released: TAU v0.8.0 (stable, 2026-12-20, Apache-2.0)**, https://github.com/alfatreze/Tau-Alpha/releases/tag/v0.8.0, tag at `1c70cd44`; four assets checked against `SHA256SUMS.txt` (B-1397, B-1399). It holds Mera (the only MP3 decoder), scrub seek, cue sheets and chapters, the VBR seek table (`TSEK`), sleep with exact resume, the Talos v2 engine and the rewritten SoC, the platform name "Tau Alpha - Music Player" (the shortname stays `TAU`). Bitstream: the sleep-bundle fit, seed 1, setup +0.051 ns, hold +0.105 ns (B-1380); a second seed was waived by the owner (B-1381). `min_omega` is 0.6.8 (D-M32).
- **On the Pocket card (`Pock`):** TAU 0.8.0 (stable, tested by the owner: the longer platform name shows) and TAU Preview 0.8.0-rc.1 (can be removed); `TAU Diagnostics` is 0.8.0 (B-1400); the shared media has the VBR test playlist and the six `CUE ...` test albums. All DEV cores were removed (JTAG runs need a DEV build again).
- **Omega:** Tau Omega 0.6.8 (Stable) writes and validates `TSEK`, accepts `NOTICE.md` in zips and does not match the platform by name (message 036 answered). The Pocket Sync plugin (0.4.0) still pins Omega's `tau-core` at `7fe6a22`, so its Rebuild drops `TSEK` until the pin moves to 0.6.8.
- **GitHub:** `main` only; the 5 old branches and the 11 tags without a release are deleted (a mirror of the old history is in `~/Tau-Archive/repo-mirror-2026-12-13.git`, B-1399). The 9 tags that carry old releases (v0.3.0 to v0.7.5) are still on the old history, see item 1.

## 1. Now (ready, no owner decision needed unless marked)

| # | Item | Gate / next action | Reference |
|---|---|---|---|
| 1 | ~~The 9 old releases and their tags~~ **Owner decision 2026-12-20: keep them, do not delete the tags** (D-L06 closed) | | B-1400 |
| 2 | **Pocket Sync plugin 0.5.0:** the pin is done (`tau-core` 0.6.8, commit `cabe89b` in `tau-alpha-pocket-sync`, tests pass, B-1400); left: try Rebuild on a real card with a TSEK index, push and release | The owner's other repository | B-1400 |
| 3 | **Upload `docs/images/social-preview-1280x640.png`** in the repository's GitHub settings *(owner)* | Only the owner can | B-1392 |
| 4 | ~~Install `TAU Diagnostics` 0.8.0 on the card~~ **Done (B-1400).** | | B-1400 |
| 5 | **Listening and Pocket proof still open:** cue C and D, chapters (H1) and the CHAPTERS page, K (1,000 tracks), the SEEK STEP list, scrub on 20 files in a row, the boot time of the larger index (Info page) | Owner, or a JTAG walk with a DEV build | B-1379, B-1386 |
| 6 | **Small defects:** `fw2/build.sh DIAG=0` and `DIAG=1` print identical sizes (argument handling; the script is not executable, run it with `bash`); `tools/check_audit_trail.py` prints a stale count; the `talos-v2-diff` Makefile target should create its output directory; `tools/check_heap_gap.py` reads other build outputs than the one just built (the numbers did not change after a rebuild, B-1389) | Host-only fixes | B-1389 |
| 7 | **The intermittent single under-run and `acct_bad` blips** (a different track in each coverage walk, on every core; cause unknown, SD timing first suspect) | Needs a measurement plan; the walk is `tools/dbg/coverage_walk.py` | B-1375, B-1377, B-1386, B-1387 |
| 8 | **Held headers and strings:** SPDX headers on the wasm-hashed files and the byte-copied files (needs a wasm rebuild) | Batch with the next firmware build | B-1359 |

## 2. Release 0.9 and after

**Done for 0.8:** the owner's listening pass and Pocket tests, the second code review's required rows, the version, the build, the publication. The 0.9 goals are in section 2b; nothing there is started. The Mera 20 % load gate (Mera at about 26 %, D-C17) stays a *(owner)* judgement; the owner called Mera "faster" for the 0.8 banner without a Helix measurement (B-1392).

## 2b. Release 0.9: goals (owner, 2026-12-18; D-R01 2026-12-20: all nine in scope, spec writing first, no code yet) *(owner)*

Spec status: `USER_STATE_FILE_SPEC.md` (P0.1) drafted 2026-12-20; all nine drafts exist (B-1402, B-1403, D-R02): playback (`UPNEXT_QUEUE_SPEC.md`, `FAVORITES_SPEC.md`, `PLAYLISTS_EDIT_SPEC.md`, `PLAY_STATISTICS_SPEC.md`), `settings-ui/` (`THEME_ACCENT_UNIFIED_SPEC.md`, `LOCALIZATION_SPEC.md`), `audio/CROSSFEED_SPEC.md`, `graphics/DOCKED_16_9_SPEC.md`, `meters/LYRICS_METER_SPEC.md`, plus the groundwork `build-release/USER_STATE_FILE_SPEC.md`. Next: the owner reads and approves them, then phase A (groundwork) starts in the order of `RELEASE_0_9_SCOPE.md` section 4.

Goals listed by the owner. Nothing here is started, and none is promised for 0.8. Each one needs a spec (`docs/specs/features/`) and the owner's order before work begins. The full scope (what exists, design, work, risks, dependencies, proposed order, owner decisions) is `docs/specs/features/build-release/RELEASE_0_9_SCOPE.md`.
| # | Goal | Notes (mine, for the later spec) |
|---|---|---|
| 9.1 | **Crossfeed** | Headphone crossfeed on the audio path (DSP block in the gain/EQ chain or Cymo); a capability bit and a Settings row; listening test needed |
| 9.2 | **Favorites** | A per-track flag kept in the library or a sidecar; a Favorites view and a queue source |
| 9.3 | **Edit and create playlists in the player** | Needs a writable playlist store on the card and an edit UI (the player writes only the save file and sidecars today) |
| 9.4 | **Temporary Now Playing playlist for on-the-fly playing** (Winamp-inspired) | An ad-hoc queue you add tracks to while browsing (enqueue, play next); related to 9.3, can ship first |
| 9.5 | **Track statistics and play metrics** | Play counts, last played, skips, listening time; storage and privacy (the card only); feeds 9.2 and smart views |
| 9.6 | **Localization** | String tables, font coverage beyond Latin-1 (the font RAM is Latin-1 today), layout for longer text |
| 9.7 | **Lyrics meter** | Show lyrics (embedded tags or a sidecar such as `.lrc`) as a meter view; needs a tag reader and timing |
| 9.8 | **Rework themes and accent into one cohesive whole** | Replaces today's separate theme roles and accent; see `docs/specs/features/settings-ui/THEME_SPEC.md` and `THEME_FILE_FORMAT.md`; touches Tau Omega's theme files |
| 9.9 | **Docked mode with a 16:9 layout** (owner, 2026-12-18) | A second Now Playing / browse layout for the dock's HDMI output at 16:9; needs `video.json` scaler/resolution entries, a layout switch on dock detection, and the Pocket's own screen unchanged; the core already declares `dock.supported`. **Built and working on a Pocket and a Dock (TAU DEV 282 and 283, B-1517, B-1521), the default build on branch `rtl-0.9`; not released** |

## 2a. Re-architecture close-out (Player 2): the acceptance list used for 0.8 (rows not done stay open) *(owner sets the order)*

Player 2 (`docs/specs/reference/PLAYER_V2_SPEC.md`) is the application re-architecture. Stages S0 to S8 are built and S2 to S8 have run on a Pocket; S9 (retire, release) closes with 0.8. Review of 2026-12-13 (B-1310): structure is modular (`tools/check_deps.py` OK, 54 pure cores), but not yet clean. **Owner decision 2026-12-13 (D-T40): the 0.8 build seeds a NEW, more modular template repository for Tau Gallery, Tau V, Tau Reader and future apps (hardware-neutral core, per-app layers behind interfaces). This repository stays the Tau Alpha product, so C5 to C8 rank higher than usual and become the extraction map. Order: C1 to C4, the second code review (C9), then a read-only audit of the three sibling apps, then the template's scope, name and licence (owner).** **0.8 ships when the REQUIRED rows are done and the proof rows are either run or accepted by the owner.**

**Code cleanup (from the 2026-12-13 review; firmware edits need a build and a wasm rebuild, batch with the next firmware build):**
| # | Item | For 0.8 |
|---|---|---|
| C1 | Licence strings: About page (`about_core.h` MIT lines), "Own code (Tau Alpha, MIT)" comments in `mp3v2/dct32_core.h`, `imdct_tables.h`, `dct32.h`; SPDX headers on the 35 `fw2/` and 10 `fw/` files without one; lint so it stays true | DONE (B-1311) |
| C2 | Dead doc paths in code comments (31 of 39 cited paths); a link check for code comments; rewrite `fw2/README.md` ("work in progress") | DONE (B-1311) |
| C3 | `fw/`: move the 20 live headers into `fw2/`, delete the 4 byte-identical duplicates, archive the unused ones with their tests, fix `Makefile:839` (`fw/build.sh` is gone), reconcile the diverged `meter.h` and `theme.h` forks | DONE (B-1312) |
| C4 | One `cores/bytes_core.h` (CRC-32, little- and big-endian readers) replacing the hand-written copies | DONE (B-1312) |
| C5 | Split `ui/meters.c`, `cores/flac2_core.h`, `transport/mp3play.c` (one `P2_FLAC` flag), `diagnostics/info_counters.c` | DONE (B-1313) |
| C6 | Hidden coupling: `extern`s into owners' headers, `check_deps.py` to cover `fw/` includes, one `linker_syms.h`; setters for `assets_boot`, `th_changed`, `mp3play_accept_all` | DONE (B-1314) |
| C7 | Test-only `#if BUG` mutation hooks out of shipping sources (inject from the harness) | DONE (B-1313) |
| C8 | Comments that narrate history, magic numbers in the MP3 pump, 687 lines over 200 characters | DONE (B-1311, B-1314) |
| C9 | **A second full code review once C1 to C4 (and any optional rows done) are finished**, by a cold reviewer who does not read our notes; its list is the last gate. DONE: its findings were fixed in stage C3 (B-1315): project-history ids and `docs/` paths out of `fw2/` comments; the PSRAM aliases and `fence.i` behind `platform/psram_alias.h`; no weak-symbol stubs in shipping code (the host harness supplies them); one `#if P2_DIAG` block of diagnostic includes in `main_player.c`; `ui/ui_consts.h` (none sentinels, Now Playing layout); generators emit the SPDX header (exemptions dropped); no hand-written `fw2/` line over 250 characters | DONE (B-1315) |

Structural template work (storage and audio interfaces, one feature-configuration header, the app's own `main` skeleton) belongs to the new template repository of D-T40, not to this one.

**Proof still missing against the spec's own gates (run on a Pocket, or the owner accepts without):**
clock within 0.1 s at a track swap; gapless level and phase analysis of an MP3 pair and a FLAC pair, and the mixed-pair fallback; press-to-sound and input latency; hard-FLAC CPU idle (target at least 20 %); upgrade from each released version; fallbacks (cold image missing, corrupt tag, truncated file, card pulled); the Check profiles. Planned and never built (decide: build or park): cross-rate gapless, FLAC tempo, the Figma UI redesign, the LTO measurement.

## 3. Needs an owner call first *(owner)*

| # | Item | Why it needs a decision | Reference |
|---|---|---|---|
| 7 | **Mera**: restate the 20 % load gate; the listening pass; review C4; why `ACCT ERR/BAD` rises at about 3 of 9 natural track ends after a seek near the end (counted, not audible) | A judgement call and listening, not engineering | D-C17, D-C19, B-1232 |
| 8 | **Firmware fix 3** (the whole-screen copy at frame begin) | Needs a per-view proof that every pixel is painted; fixes 1 and 2 (the lazy flip) are in and unmeasured on hardware | B-1243, handoff 2026-12-11 |
| 9 | **`sched-v-v1.2-rc1`** (SDRAM scheduler review, `tau-alpha-old`'s worktree `tau-alpha-sv12s2`) | Held for the owner's post-0.7 review; it lives only in the old repository's history and has to be ported or dropped now that the public history is a fresh root | D-T08, D-T09 |
| 10 | **Parked branches in `tau-alpha-old`:** `diagrams-v060`, the issue-026 fix (`worktree-agent-ad49d8760a76029dd`), the FLAC arena proposal | Port the ones wanted into the new repository, drop the rest | worktree list |
| 11 | **Tau Omega open asks:** `required: false` on `owned` files, capability keys `persist_layout` and `packs_abi` in `requires_omega`, a rehearsal manifest for the release, one capture with tag 28 | Omega decides its side | `docs/interop/LEDGER.md` |
| 12 | **Diagnostics parity in Player 2:** Meter Sweep, Decode Sweep, Meter Trace and the stress and soak pages are not back (the owner asked for the audio ones only on 2026-10-16; Check, Info, Blit Check, the SDRAM soak and the save probe exist). Should any come back, and which? | Meter Sweep was the way to compare meter draw cost like for like; the replacement may be a different design | `docs/guide/DIAGNOSTICS.md`, D-M-series |

## 4. Later and parked (the owner reopens any of these)

- **Meters:** more than seven meters (list scrolling, more pack slots), "views inside one pack", Omega-chosen bundles; hardware meter helpers (beat detector, L/R correlation, Chladni field evaluator; `HARDWARE_METER_IDEAS`); public preset gallery (D-M12); a picker list for many presets; heavy HEAT MAP, FINE GRID and DUST at fullscreen.
- **Graphics:** blit ideas held on purpose (B13 gradient bar, B19 flip flags, B10 RLE blit); the asynchronous present and a Helios input layer; the now-playing redesign (Figma node 194:1630); the cover-art effectiveness work over time (`TIM1` is frozen).
- **Audio:** Cymo headphone plan items and the DSP review phase 2 (crossfeed, widening, bass boost, multiband, loudness matching; D-H03); recordings groups 9 and up with a 32 ohm resistor for G-LOAD; 22.05 kHz resampler noise (D-C05); FLAC tempo (not supported); Mera speed-ups (D-C17); the MP3 ring shrink and meter scratch (RAM headroom, `docs/logs/audits/RAM_BSS_AUDIT.md`).
- **Library and text:** library items waiting for RAM and the migration-across-versions question; CJK and UTF-8 fonts, Shift-JIS tags; tracker/MOD support; PSRAM art (waits for the blit-engine comparison).
- **Code health:** firmware modularization (`FIRMWARE_MODULARIZATION_PLAN`, after the key features land); the older open issues `docs/project/issues/` 003, 004, 005, 010, 011, 012, 014, 016, 017, 023, 024 (each carries its own status line).
- **Per-mark hints for VBR MP3 cue and chapters:** parked (D-C22); design on branch `worktree-agent-a047545f96ccc6dc1`, about six sessions, six open questions.
- **Winamp on-device Configure page:** parked, may be replaced by Tau Omega authoring; do not extend.
- **Resolution 720: last** by owner decision; everything earlier stays resolution-agnostic.

## 5. Standing decisions (still in force; ask before reversing)

Licence is **Apache-2.0 since the 0.8 line** (D-L03; releases up to v0.7.5 stay MIT); GPL RTL may be studied, never copied (rule 7); the public history is one root commit (D-L05); Helix is removed, Mera is the only decoder (D-T32, D-C19); no FFT (hardware octave and spectrum bank), no 3D GPU (2.5D on the 2D engine); 720 is last; Talos = the blit engine, Helios = the UI library over it; two seeds for every timing claim; hot-to-cold calls need a `COLD_READY()` gate; card installs go through `tools/install_dev_core.py`; fits go through `apdt`; Tau and Tau Omega never share literal files; commits are the owner's only (rule 9). The full register is `docs/project/DECISIONS.md` (D-M01..D-M30, D-I01..D-I05, D-T01..D-T40, D-C01..D-C19, D-L01..D-L05).

## 6. Sibling project (Tau Omega)

Owns card management, Check and QR decode, screenshots and preset authoring. Its own order is in its repository (`docs/STATUS_HANDOFF.md`). Items here that create work there: the release zip's new root files (item 5), new persist ids or data slots, the TIM1 container, meter presets and `tau-assets.bin`; log them in `docs/project/CROSS_PROJECT_INTERFACE.md`.

## 7. Rules for keeping this true (several sessions and accounts write here)

1. **Only this file orders work.** A spec may say "status: built / not built" for its own design, never "next".
2. **One editor for this file** (the session doing the consolidation). Other sessions add ideas at the bottom under "Proposed" with their name and date; the owner accepts or rejects them.
3. Every session logs to `docs/project/AUDIT_TRAIL.md` (check the last id first) and updates the single latest handoff, not a new parallel one.
4. When a fact changes (card contents, release, an open defect), update `docs/project/CURRENT_STATUS.md` in the same turn.
5. Commit only your own files (hunk-stage mixed files); see `CLAUDE.md` section 3.

## Proposed (other sessions add here)

(empty; the older proposals are in `docs/archive/superseded/ROADMAP_2026-11-07_HISTORY.md`)
