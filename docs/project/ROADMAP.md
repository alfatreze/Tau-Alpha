# Roadmap: the one ordered list of what is next

**Refreshed 2026-12-13 (Claude).** The order is **proposed**; the owner sets it. Items marked *(owner)* need a decision before work starts. This is the only document that says what comes next; every other plan or spec is a design reference for one item here and must not carry its own "next" list (section 7). The previous roadmap (rows 0 to 21, written for the retired old player and the 0.5 to 0.7 era) is kept for its detail at `docs/archive/superseded/ROADMAP_2026-11-07_HISTORY.md`.

Where things stand: `docs/project/CURRENT_STATUS.md`. Evidence and history: `docs/project/AUDIT_TRAIL.md` (B-NNN). Decisions: `docs/project/DECISIONS.md`. Open defects: `docs/project/issues/`.

## 0. What is true today (2026-12-13)

- **Released:** v0.7.5 (2026-11-23, MIT). Nothing released since.
- **On `main`, not released:** Mera is the only MP3 decoder (Helix removed, D-T32); the Talos v2 graphics engine and the rewritten SoC blocks (`core_top`, settings, target, sync, B-1275 to B-1301) in the bitstream `cf9b7112` (step 3 + 4 fit, seed 1: 15,605 ALMs, setup +0.428 ns, hold +0.072 ns); input names relabelled (D-T39); **Apache-2.0** with `LICENSE` and `NOTICE.md` in both release zips and SPDX headers on Tau's own sources (D-L03, D-L04); the docs reorganised (`docs/DOC_MAP.md`).
- **On the Pocket card (`Pock`):** TAU DEV 242, 251, 252 (normal build) and 253 (Diagnostic Build), plus Gallery. DEV 252 was tested by the owner: no glitches, settings save across a restart (B-1301). DEV 253 is the same bitstream with Diagnostic firmware; the owner ran Check on it and reports **Meter Sweep is gone from the Diagnostic Build** (it was a feature of the retired old player; Player 2 never had it, see item 12).
- **The repository** has one root commit (D-L05); the old history is private (`tau-alpha-old`, `~/Tau-Archive/`). GitHub still shows the old branches, tags and releases until the 0.8 cleanup (item 4).

## 1. Now (ready, no owner decision needed)

| # | Item | Gate / next action | Reference |
|---|---|---|---|
| 1 | **Seed 2 of the step 3 + 4 fit** (queued on the shared VM behind other projects' jobs, started from `tau-alpha-old`) | When it finishes: pull, `apdt quartus-report` and `quartus-compare` against seed 1 (`work/fit_b1295_s1`), log it, then delete the `break-step4` worktree (owner's OK). Two seeds are the rule for any timing claim | B-1295, B-1300 |
| 2 | **Record the DEV 253 Check result** | The owner sends the shot; decode it, compare the counters with DEV 252 (SLOT OPEN FAIL, HW UNDER EV, DRY), log it | B-1301 |
| 3 | ~~**Documentation refresh**~~ **Done (B-1316):** `TECHNICAL_SPEC`, `USER_GUIDE`, `HELIOS` rewritten from `fw2/` and the RTL; `DIAGNOSTICS` and `MEDIA_AND_TOOLS` corrected (no Meter Sweep) | Unverified (no Pocket run): the meter names exactly as the card's `tau-packs.bin` lists them (taken from `fw2/generated/meter_registry.h`). Found in passing: Settings > PLAYBACK > SEEK STEP is stored but nothing uses it; the library has no letter jump (`lib_jump` has no caller); stale names in comments (`mp3_soc.v` in `fw2/platform/mmio.h`, `mp3_fb.sv` in `fw2/cores/helios_core.h`) | B-1316 |
| 4 | **Small defects:** `fw2/build.sh DIAG=0` and `DIAG=1` print identical sizes (argument handling looks wrong); `tools/check_audit_trail.py` prints a stale count; the `talos-v2-diff` Makefile target should create its build directory | Each is a small host-only change with its test | handoff 2026-12-11, item 5 |
| 5 | **Tau Omega zip-reader check:** release zips now carry `LICENSE` and `NOTICE.md` at their root; confirm Omega tolerates them before the first Apache release | One message to Omega (interop ledger) | B-1304 |
| 6 | **Held headers and strings, batched with the next fit or firmware build:** SPDX headers on `src/fpga/**` (needs a fit), on the 26 files hashed into the wasm modules (needs a wasm rebuild) and on the 34 byte-copied into `sdk/`; the About page credit lines that still say MIT (needs a firmware build); two stray comments that still name the previous player (`fw2/ui/meter.h`, `mf_pllbase_0002.v`, `clk66_qsf_append.txt`) | Do together so one fit and one firmware build cover them; the registry `docs/legal/licence_registry.json` lists every hold with its reason | D-L04, B-1305 |

## 2. Release 0.8 (proposed, version and scope are the owner's) *(owner)*

Candidate contents: Mera as the default decoder (D-C19), the Talos v2 engine and SoC rewrites, Apache-2.0, the items of row 6, the relabelled inputs. Needs, in order:
1. The owner's listening pass and extended testing of Mera, and a decision on the 20 % load gate (Mera is at about 26 %; D-C17 parked further speed-ups) *(owner)*.
2. Seed 2 closed (item 1); DEV 253 is recorded (B-1309); the required rows of section 2a done, including the second code review (C9).
3. The version number and scope *(owner)*; the version bump in `core.json`, README, CHANGELOG and firmware; `--previous` the v0.7.5 zip.
4. `tools/make_release.py --player2` builds both zips (normal and Diagnostic Build), `tau-compat.json` and `SHA256SUMS.txt`; `min_omega` must name a published Omega version (rule: never a number no released Omega satisfies). **Cue release (Omega's note of 2026-12-17, Omega 0.6.6): the release must be a version above 0.7.5, `min_omega` 0.6.6 and `requires_omega.library_index_version` 2 (what Omega writes; `tools/tau_library.py` VERSION stays 1 for libraries without cue). Before bumping, prove that Omega 0.6.6 really writes a version 2 index for a cue or chaptered album: on 2026-12-17 its sync of the Maazel FLAC + `.cue` album copied the sheet but the card's `tau-library.tdb` came out as version 1 with the album as one plain track.**
5. The owner's approval to publish; after publishing, compare the assets with `release/SHA256SUMS.txt` (rule 8).
6. **Then the GitHub cleanup (owner decision 2026-12-13: only when 0.8 releases):** delete the 5 other branches (`diagrams-v060`, `halcyon-tab-data`, `meter-builder`, `sched-v-v1.2-rc1`, `test/720`) and the 30 tags, re-create the releases that are wanted on the new history (tags on the new commit), and ask GitHub support about the forks and pull-request refs. The old history stays reachable until then.

## 2b. Release 0.9: goals (owner, 2026-12-18; logged only, no scope, order or spec yet) *(owner)*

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
| 9.9 | **Docked mode with a 16:9 layout** (owner, 2026-12-18) | A second Now Playing / browse layout for the dock's HDMI output at 16:9; needs `video.json` scaler/resolution entries, a layout switch on dock detection, and the Pocket's own screen unchanged; the core already declares `dock.supported` |

## 2a. Re-architecture close-out (Player 2): the acceptance list for 0.8 *(owner sets the order)*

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
