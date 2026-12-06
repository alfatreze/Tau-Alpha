# Automated Pocket testing over JTAG: what is needed

Status: PLAN ONLY, nothing built or decided. The owner orders the work (`docs/ROADMAP.md`).
Evidence labels: `host` = simulated or measured on the Mac, `est` = estimate, `doc` = from `docs/JTAG_DEBUG_ACCESS.md`. Nothing here is Pocket-measured.

## 1. Goal
Run the Pocket tests that are pending today without a person reading counters off the screen: load a build, play a fixed file list, read the counters, record the audio, and write a pass/fail table into the audit trail.

## 2. What exists and what is missing
| Need | Today | Missing |
|---|---|---|
| Load a bitstream without the card | Yes: `quartus_pgm` on the VM over USB-Blaster (`doc` section 2, 5-10 s). It does NOT update the card's firmware (B-188/B-189). | A script that does it, and a rule for which firmware is on the card |
| Install a firmware/core | Yes: `tools/install_dev_core.py` (needs the owner's approval) | - |
| Read firmware counters (`MP DEC AVG`, UNDER RING, DRY, HW UNDER, GOV PANIC, ACCT ERR/BAD) | Only by reading the Report page (photo, `tools/decode_tau_suite.py`) | A JTAG-to-Avalon master in a Diagnostic Build, or a JTAG UART log |
| Start playback and walk a file list | A person presses buttons | A firmware autorun test mode (registered diag feature) |
| Hear clicks, dropouts, level | Audient EVO 4 loopback and `tools/lab/cymo_loopback.py`, `cymo_isp.py` (I cannot hear; I measure) | Only the glue: record while the autorun plays |
| Read the screen | Photo decoded by `pocket_decode_screenshot_report` (a screenshot while playing adds a ~4 s SD stall) | Not needed once counters come over JTAG |

The screen and buttons are not reachable over JTAG (`doc` section 3). The plan therefore replaces them with a firmware test mode plus register reads.

## 3. Work packages (cheapest first; stop at the first failed gate)
1. **Inventory (host, no RTL).** One table of every pending test, with the counter that decides it and its pass limit. Section 4 is the first draft; the owner confirms it.
2. **Cable and chain check (no code).** Confirm USB-Blaster passthrough into the VM, `jtagconfig -n` sees the 5CEBA4 device with a core running. Needs the Pocket opened (T6 screwdriver, rear cover) and the owner at the machine.
3. **Reload script.** Wrap `quartus_pgm -m jtag` for a given `.sof` (pulled with `apdt quartus-fit pull`, which fetches `ap_core.sof` only with the right `--extra-file`; check) and report the result. Gate: a reload of DEV 240's bitstream boots and plays.
4. **Autorun test mode (firmware, host-proven first).** A Diagnostic Build feature: on boot, play a list from a small file on the card for a fixed time each, then hold. Registered in `fw2/diag_features.json` (rule 5), measured against the 192 KB link and the heap floor (rules 5 and 6); drop other features if the floor is hit, never lower it.
5. **Debug bridge in the Diagnostic Build.** `altera_jtag_avalon_master` on a slow side path, behind its own macro so release builds stay probe-free (`doc` section 4). It reads the existing MMIO counters (window unit slots and busy, stats block `TAU_STATS`, PCM ring under-runs) and the firmware's counter block in RAM. Gate: a synthesis-only map shows it fits (ALMs are at 84.0%, 2,970 free with SEQ 2 as default); then one real fit on the VM with `apdt quartus-fit start`, two seeds if hold is thin (it is +0.072 to +0.088 ns on SEQ 2).
6. **Reader script (`system-console`).** Read the counters after a run, compute `MP DEC AVG` against the 26,122 us block budget, compare with limits, write a table. Gate: reads on DEV 240 equal the Report page values within rounding.
7. **Audio capture glue.** Start the EVO 4 recording when the autorun starts, stop at the end, run the existing click/dropout/level analysis, add the result to the same table.
8. **Orchestrator.** One command per test core: reload or install, run, read, record, table. Uses `apdt` for everything it covers (global rule 2026-12-05) and reports issues found.

Effort (`est`): steps 1-3 one session, 4 two sessions, 5 two sessions plus one fit (about 1h40 on the shared VM, state the finish time at launch), 6-8 two sessions. First useful result after step 6.

## 4. Draft inventory of pending tests (to be confirmed in step 1)
Source: `docs/CURRENT_STATUS.md` (2026-11-26 update), audit B-1200 to B-1203, memory notes. Everything is "not yet run on a Pocket" unless stated.
| Test | Cores / files | Decides on | Automatable after |
|---|---|---|---|
| Mera against Helix on the pipelined window unit | DEV 236 (Helix) vs 237 (Mera), same files | `MP DEC AVG`, UNDER RING, DRY, HW UNDER EV/TK, GOV PANIC, ACCT ERR/BAD = 0 | step 6 |
| SEQ 2 against SEQ 1 | DEV 240 vs 237 (same firmware, only the bitstream differs) | same rows; the window share should fall | step 6 |
| Estimated total `~M:SS` for untagged MP3s | DEV 238 (Helix) and 239 (Mera) with `work/rate-test/untagged/` (9 files, VBR file expected to show a wrong `~` total) | what the Info/Library page shows; Mera and Helix agree | firmware text over JTAG is not available: needs the autorun to log the displayed value, or a photo (step 4 option) |
| Audio quality after changes (clicks at track change, HW GAIN ON-to-OFF click, tempo above 1.75x) | the open Cymo items | clicks and dropouts in the loopback recording | step 7 |
| Settings migration, meter packs | DEV 185 line of work | not automatable by counters; stays manual | - |
Anything else the owner lists is added in step 1; items that are only visual stay manual.

## 5. Decisions needed from the owner
* Open the Pocket and wire the USB-Blaster to the FPGA JTAG header, and be present for the first chain check (step 2).
* Whether the debug bridge may take ALMs in the Diagnostic Build, and how many (limit proposed: stay under 90% of ALMs, rule `est`).
* Whether the firmware autorun mode may cost heap in the Diagnostic Build, within the floor.
* The pass limits in section 4 (mine are placeholders).

## 6. Risks
* The cable is not permanent: the rear cover has to come off and the UTM USB passthrough must be reconnected after each VM restart.
* A JTAG reload looks like a spontaneous reboot to the owner (`doc` section 2).
* The bridge adds fabric on a design already at 84% ALMs with a thin hold margin; a new fit can change the timing of unrelated paths.
* Loading a bitstream by JTAG does not change the firmware on the card (B-188/B-189): the test must always state which ROM was on the card.
* Counters measure the decoder load, not how it sounds; the loopback recording covers sound.

## 7. Not in scope
* Pressing the Pocket's buttons or reading its screen over JTAG.
* SignalTap (planned in `doc` section 5, never built; only if a counter cannot answer the question).
* Any change to the shipped release.
