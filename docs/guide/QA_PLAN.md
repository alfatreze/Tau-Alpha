# QA plan

The current plan for how Tau Alpha is tested: which checks exist, when each runs, and what is hardware-verified versus host-only. Rewritten 2026-12-12 from the current `Makefile`, `tools/`, `sim/`, `docs/project/PROJECT_RULES.md`, `docs/project/CURRENT_STATUS.md` and the audit trail only (cold-author rewrite, D-T32 break-away). Facts carry a source; anything not re-checked is marked **unverified**.

Evidence labels used in `docs/project/AUDIT_TRAIL.md` and here: **HOST** (simulated or measured on the Mac), **RTL-SIM** (Icarus or Verilator), **FIT** (Quartus result), **HARDWARE** (a Pocket result). A claim of "verified" without HARDWARE means host-only. Rule: every finished change gets a `B-NNN` entry in `docs/project/AUDIT_TRAIL.md` saying what was and was not run on a Pocket (`docs/project/PROJECT_RULES.md`); `tools/check_audit_trail.py` checks the log's format.

## 1. The levels

| Level | Command | What it covers | When it runs |
|---|---|---|---|
| Document and repo checks | inside `make test-host` | doc links (`tools/check_doc_links.py` against `docs/research/doc_links_baseline.json`), audit-trail format, `CLAUDE.md` rules, generated files up to date (`gen_meters.py --check`, `gen_themes.py --check`, `gen_diag_features.py --check`, ...), dependency rule between firmware modules (`tools/check_deps.py`), meter dependencies, fit bundle manifest | before every commit |
| Host tests | `make test-host` (serial reference) or `python3 tools/run_host_tests.py` (same recipe lines on a worker pool, build lines as barriers) | about 230 Python test scripts in `sim/` (`sim/test_*.py`) plus C harnesses: firmware cores, decoders, meters, library, settings, tools, packaging | before every commit that touches firmware, tools or docs links; the full run takes minutes |
| Firmware build gates | inside `make test-host` | `fw2/build.sh` is built and the heap gap and meter budget are checked (`tools/check_heap_gap.py` against the ratchet `tools/heap_gap_baseline.json`, `tools/player2/meter_budget.py`), the pack ABI (`tools/player2/check_packs_abi.py`), the Player 2 baseline (`tools/player2/baseline.py --check`) | every `make test-host` |
| RTL simulation | `make test-rtl` (about 75 targets, each an Icarus testbench in `sim/tb_*.v`, most with mutants that must fail) | the Verilog units: gfx and Talos engine, scanout, PCM ring, gain stage, Halcyon, Cymo resampler and feed, MP3 window unit, FLAC LPC unit, SDRAM path, PSRAM, audio statistics, save RAM, watchdog, debug port, CDC blocks | when `src/fpga/` or the models change; always before a fit |
| RTL lint | `make rtl-lint` (Verilator) | per-module lint of the units listed in the Makefile | with RTL changes |
| Whole-engine comparisons | `make test-rtl-talos-v2-diff`, `make talos-v2-diff`, `make talos-v2-model-full`, `make talos-v2-g1-compare` | the Talos engine against its contract models and the frozen original; the full runs take minutes and are not in `make test-host` (`Makefile` comments) | on Talos changes |
| Fit | `apdt quartus-fit start\|run\|status\|wait\|pull` with `--qsf-append tools/release_075_qsf_append.txt --seed N` | timing closure and resource use on Cyclone V; reports with `apdt quartus-report`, `quartus-compare`; checks `apdt lint`, `verify-bitstream` | for every bitstream that goes on a card; two seeds for RTL changes (recent audit entries record two-seed fits); the shipped family lands near 1 h 40 to 1 h 45 (`docs/project/PROJECT_RULES.md` rule 3). `tools/vm_fit.py` is retired for new fits |
| Card install checks | `tools/install_dev_core.py` (dry run, then `--yes` after approval, `--card /Volumes/Pock`), `apdt check-card`, `make card-check` (`tools/library_check.py`) | the install procedure of `docs/project/CARD_INSTALL_PROCEDURE.md` (backup, clear catalog, SHA-256 verify, eject); its own test is `sim/test_install_dev_core.py` | each card write, only with the owner's approval |
| Pocket tests | see section 3 | everything that only real hardware can show: audio, video, SD, timing, power | after a fit and an install, owner or JTAG automation |
| Release checks | `tools/make_release.py` (normal build and Diagnostic Build zips), then compare the published assets with `release/SHA256SUMS.txt` (written by `make_release.py`; not in the tree) | package contents and checksums (`tools/check_tau_package.py`, `sim/test_release_*.py`) | each release (`docs/project/PROJECT_RULES.md` rule 8) |

## 2. Host-test areas

`sim/test_*.py` by area (counts are approximate, from file names; **unverified** as exact numbers):

| Area | Names | Notes |
|---|---|---|
| Player 2 firmware cores (`fw2/cores/*_core.h`) | `test_p2_*.py` (about 100) | timeline, stream reader, governor, counters, settings, meters, library, views, audio output, build splits (`test_p2_diag_split.py` checks `fw2/diag_features.json`), instruction cache model |
| FLAC | `test_p2_flac2*.py`, `test_flac_lpc_*.py` | see `docs/specs/features/flac/FLAC.md` section 7 |
| MP3 (Mera) | `test_mp3*.py`, `test_mera_gates.py`, `test_mera_stages.py` | decoder against the CC0 conformance material, frames, trim, window unit model; the retired Helix tests are gone (B-1265) |
| Audio engine | `test_cymo_*.py`, `test_halcyon_*.py`, `test_tempo*.py`, `test_pcm_*.py` | models proved equal to the firmware and RTL |
| Meters and packs | `test_meter_*.py`, `test_sound_map*.py`, `test_layered_wave*.py`, `test_waterfall*.py`, `test_vu*.py`, SDK tests | every shipped meter needs a WebAssembly module (`sim/test_meter_wasm_coverage.py`, decision D-M15) |
| Tools and packaging | `test_install_dev_core.py`, `test_release_*.py`, `test_library_*.py`, `test_name_*.py`, `test_check_*.py` | |

Mutation testing is the norm: the C sources and testbenches carry `BUG=n` switches, and a test passes only if the right mutants fail. Rules for test authors (red first, then green; model the RTL as built; identify the core of a screenshot) are in `docs/project/PROJECT_RULES.md` and `docs/project/DEVELOPMENT_WORKFLOW.md`.

## 3. Pocket tests

Nothing in section 1 replaces a Pocket run. Two ways exist.

**By a person.** The Diagnostic Build (`fw2/build.sh DIAG=1`, the default) has the Info page (counters), the Check page (audio window, track changes, six rates, FIFO stalls), the support Report page and Settings > Diagnostics. Results are photographed or screenshotted (note: a screenshot while a track plays stalls the SD for about 4 seconds and adds one dropout); `tools/decode_tau_suite.py` and `tools/decode_tau_diag_log.py` decode report codes and persisted results. `docs/tests/TEST_SCRIPT_*.md` are one-off scripts of past builds (history); `docs/archive/finished/TEST_SUITE_SPEC.md` is a design for an on-device runner (design only). Meter-pack and external-meter test notes are in `docs/features/meters/EXTERNAL_METERS_P*_TEST.md`.

**By JTAG automation.** A Diagnostic Build with the debug port (`docs/project/JTAG_DEBUG_ACCESS.md`) lets `tools/dbg/pocket_dbg.py` press buttons through a pad override and read firmware counters. `tools/dbg/release_suite.py` runs every release gate in one table (Mera gates, sleep and wake with prompts, manual rows) and writes the pass/fail report; `tools/dbg/mera_gates.py` is the Mera MP3 gate suite (baseline, tempo, seek, album walk, 60-minute soak, final window) with logs under `work/gates/`; `python3 tools/dbg/mera_gates.py report --from-log LOG` replays saved logs without a Pocket. The plan for wider automation is `docs/specs/features/build-release/AUTOMATED_POCKET_TESTING_PLAN.md` (a plan; **unverified** how much exists beyond the gate suite).

Test cores are installed as `TAU DEV NN` (numbers keep increasing; remove superseded ones, never one the owner is testing). A hardware result is only logged as HARDWARE after it ran on a Pocket; settings are per core folder, so a migration is not verified until it ran on the target core.

## 4. What is hardware-verified and what is host-only (as of 2026-12-12)

Source: `docs/project/CURRENT_STATUS.md` and the audit trail; read the newest handoff in `docs/project/handoffs/` before relying on this table.

| Area | State |
|---|---|
| Mera MP3 decoder, window unit | HARDWARE on DEV 244/245 over JTAG: gate suite clean, 0 resyncs at 1.00x and 1.75x (B-1227, B-1229, B-1234). Load about 25 to 26 percent; the 20 percent gate is not met (D-C17). Helix removal (B-1265) changed only the About credit; Pocket run of that image: **unverified** |
| Non-44.1 kHz output rate, mono MP3 | HARDWARE 2026-11-26 on DEV 234/235 (B-1184) |
| FLAC | HARDWARE: 16 and 24-bit playback, gapless tone (B-780, B-785). The rest in `docs/specs/features/flac/FLAC.md` section 6 |
| Talos engine replacement (`src/fpga/core/tau_talos.sv`) | HOST/RTL-SIM only: differential tests pass (B-1250 to B-1257); the fit was running at last status; no Pocket run |
| Lazy flip firmware fixes 1 and 2 (B-1243) | on `main`, unmeasured on hardware |
| Meter settings per core, SDRAM path, PSRAM, watchdog, packs | HARDWARE in earlier audit entries (for example B-929, B-940/941, v0.7.5 release B-1154); see the audit trail for the exact core numbers |
| v0.7.5 | the last published release; `main` is past it and nothing newer is released |

## 5. Gates before a commit, a card write and a release

1. Commit: `make test-host` (or `tools/run_host_tests.py`) green; `git branch --show-current` checked; only your own files staged; audit entry added.
2. Card write: dry run of `tools/install_dev_core.py`, owner approval, `--card /Volumes/Pock`, SHA-256 verified, eject.
3. New bitstream: `make test-rtl` for the touched units, a fit with `apdt` (two seeds for RTL changes), `apdt verify-bitstream` and `apdt check-card`, then the owner's Pocket test.
4. Diagnostic-only code is registered in `fw2/diag_features.json` (rule 5); the heap gap never drops below `tools/heap_gap_baseline.json` (rule 6).
5. Release: two zips (normal and Diagnostic Build) from `tools/make_release.py`; after publishing, compare the assets with `release/SHA256SUMS.txt`.
