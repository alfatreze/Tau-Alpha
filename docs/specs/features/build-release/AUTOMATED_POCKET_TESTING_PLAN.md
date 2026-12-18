# Automated Pocket testing over JTAG: what is needed

Status: the debug port, the pad override, the watch and the Mera gate suite exist (B-1205 onward); the release suite `tools/dbg/release_suite.py` (B-1359) puts every release gate in one table with one report (`python3 tools/dbg/release_suite.py list|run|reload`; host-tested in `sim/test_release_suite.py`, not yet run on a Pocket); the debug-port bitstream for the sleep build is `tools/sleep_dbg_qsf_append.txt`. Original status: PLAN ONLY, nothing built or decided. The owner orders the work (`docs/project/ROADMAP.md`).
Evidence labels: `host` = simulated or measured on the Mac, `est` = estimate, `doc` = from `docs/project/JTAG_DEBUG_ACCESS.md`. Nothing here is Pocket-measured.

## 1. Goal
Run the Pocket tests that are pending today without a person reading counters off the screen: load a build, play a fixed file list, read the counters, record the audio, and write a pass/fail table into the audit trail.

## 2. What exists and what is missing
| Need | Today | Missing |
|---|---|---|
| Load a bitstream without the card | Yes: `quartus_pgm` on the VM over USB-Blaster (`doc` section 2, 5-10 s). It does NOT update the card's firmware (B-188/B-189). | A script that does it, and a rule for which firmware is on the card |
| Install a firmware/core | Yes: `tools/install_dev_core.py` (needs the owner's approval) | - |
| Read firmware counters (`MP DEC AVG`, UNDER RING, DRY, HW UNDER, GOV PANIC, ACCT ERR/BAD) | Only by reading the Report page (photo, `tools/decode_tau_suite.py`) | A JTAG-to-Avalon master in a Diagnostic Build, or a JTAG UART log |
| Start playback and walk a file list | A person presses buttons | A debug register whose bits are OR-ed into the firmware's input register (`R_INPUT`, `tau_soc.v:1602`), written from the Mac |
| Hear clicks, dropouts, level | Audient EVO 4 loopback and `tools/lab/cymo_loopback.py`, `cymo_isp.py` (I cannot hear; I measure) | Only the glue: record while the autorun plays |
| Read the screen | Photo decoded by `pocket_decode_screenshot_report` (a screenshot while playing adds a ~4 s SD stall) | Not needed once counters come over JTAG |

The screen and buttons are not reachable over JTAG (`doc` section 3). The plan therefore replaces the buttons with a **pad-override register** and the screen with **register reads**, both through one JTAG-to-Avalon master. The firmware needs no new feature.

## 3. Work packages (cheapest first; stop at the first failed gate)
1. **Inventory (host, no RTL).** One table of every pending test, with the counter that decides it and its pass limit. Section 4 is the first draft; the owner confirms it.
2. **Cable and chain check (no code).** Confirm USB-Blaster passthrough into the VM, `jtagconfig -n` sees the 5CEBA4 device with a core running. Needs the Pocket opened (T6 screwdriver, rear cover) and the owner at the machine.
3. **Reload script.** Wrap `quartus_pgm -m jtag` for a given `.sof` (pulled with `apdt quartus-fit pull`, which fetches `ap_core.sof` only with the right `--extra-file`; check) and report the result. Gate: a reload of DEV 240's bitstream boots and plays.
4. **Pad-override register (RTL, host-proven first).** A debug register in `tau_soc.v`, behind its own macro (off in release builds and in the normal bitstream): its 16 key bits are OR-ed into `key_s1` before `R_INPUT`, same bit layout (0 up, 1 down, 2 left, 3 right, 4 A, 5 B, 6 X, 7 Y, 14 select, 15 start). Host test: a bench writes the register and checks `R_INPUT` and that a clear returns to the real pad; a mutant (override ignored, bits shifted) must be caught. Registered like any diagnostic-only code (rules 5 and 6); no firmware change.
5. **Debug bridge in the Diagnostic Build.** `altera_jtag_avalon_master` on a slow side path, behind the same macro (`doc` section 4), reaching the pad-override register and the existing MMIO counters (window unit slots and busy, stats block `TAU_STATS`, PCM ring under-runs) and the firmware's counter block in RAM. Gate: a synthesis-only map shows it fits (ALMs are at 84.0%, 2,970 free with SEQ 2 as default); then one real fit on the VM with `apdt quartus-fit start`, two seeds if hold is thin (it is +0.072 to +0.088 ns on SEQ 2). Fallback if the register cannot be added: write the firmware's own state variables over the master (fragile, addresses move with every build).
6. **Driver and reader scripts (`system-console`).** A press function (write bits, hold N ms, clear) with named buttons and a menu-walk script, plus a reader that gets the counters after a run, computes `MP DEC AVG` against the 26,122 us block budget, compares with limits and writes a table. Gate: a scripted walk plays a track on DEV 240, and the counter reads equal the Report page values within rounding. Presses written from the Mac have jitter of several milliseconds: fine for navigation, not for timing tests.
7. **Audio capture glue.** Start the EVO 4 recording when the autorun starts, stop at the end, run the existing click/dropout/level analysis, add the result to the same table.
8. **Orchestrator.** One command per test core: reload or install, walk the menu, play, read, record, table. Uses `apdt` for everything it covers (global rule 2026-12-05) and reports issues found.

Effort (`est`): steps 1-3 one session, 4 one session, 5 two sessions plus one fit (about 1h40 on the shared VM, state the finish time at launch), 6-8 two sessions. First useful result after step 6.

## 4. Draft inventory of pending tests (to be confirmed in step 1)
The step-1 result is `docs/specs/features/build-release/POCKET_TEST_INVENTORY_2026-12-06.md` (draft, owner to confirm); the table below is the earlier short version.
Source: `docs/project/CURRENT_STATUS.md` (2026-11-26 update), audit B-1200 to B-1203, memory notes. Everything is "not yet run on a Pocket" unless stated.
| Test | Cores / files | Decides on | Automatable after |
|---|---|---|---|
| Mera against Helix on the pipelined window unit | DEV 236 (Helix) vs 237 (Mera), same files | `MP DEC AVG`, UNDER RING, DRY, HW UNDER EV/TK, GOV PANIC, ACCT ERR/BAD = 0 | step 6 |
| SEQ 2 against SEQ 1 | DEV 240 vs 237 (same firmware, only the bitstream differs) | same rows; the window share should fall | step 6 |
| Estimated total `~M:SS` for untagged MP3s | DEV 238 (Helix) and 239 (Mera) with `work/rate-test/untagged/` (9 files, VBR file expected to show a wrong `~` total) | what the Info/Library page shows; Mera and Helix agree | the displayed text is not readable over JTAG: read the numbers behind it (estimate and file length counters) or take one photo |
| Audio quality after changes (clicks at track change, HW GAIN ON-to-OFF click, tempo above 1.75x) | the open Cymo items | clicks and dropouts in the loopback recording | step 7 |
| Settings migration, meter packs | DEV 185 line of work | not automatable by counters; stays manual | - |
Anything else the owner lists is added in step 1; items that are only visual stay manual.

## 5. Decisions needed from the owner
* Open the Pocket and wire the USB-Blaster to the FPGA JTAG header, and be present for the first chain check (step 2).
* Whether the debug bridge may take ALMs in the Diagnostic Build, and how many (limit proposed: stay under 90% of ALMs, rule `est`).
* That the pad override may exist in the Diagnostic Build bitstream (it is a debug input path; macro-gated, never in a release).
* The pass limits in section 4 (mine are placeholders).

## 6. Risks
* The cable is not permanent: the rear cover has to come off and the UTM USB passthrough must be reconnected after each VM restart.
* A JTAG reload looks like a spontaneous reboot to the owner (`doc` section 2).
* The bridge adds fabric on a design already at 84% ALMs with a thin hold margin; a new fit can change the timing of unrelated paths.
* Loading a bitstream by JTAG does not change the firmware on the card (B-188/B-189): the test must always state which ROM was on the card.
* Counters measure the decoder load, not how it sounds; the loopback recording covers sound.

## 7. Not in scope
* Reading the Pocket's screen over JTAG (buttons are covered by the pad override).
* Patching the running code, and a firmware autorun mode (considered and replaced by the pad override).
* SignalTap (planned in `doc` section 5, never built; only if a counter cannot answer the question).
* Any change to the shipped release.
