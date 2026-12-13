# Pocket test inventory (step 1 of the automated testing plan)

Status: DRAFT for the owner to confirm. Built 2026-12-06 from `docs/project/CURRENT_STATUS.md`, `docs/project/ROADMAP.md`, audit B-1171 to B-1203 and the project memory notes. Plan: `docs/specs/features/build-release/AUTOMATED_POCKET_TESTING_PLAN.md`.
Evidence: nothing in this file is Pocket-measured; "Source" says where each item comes from. Items marked CONFIRM are older notes I could not check against a later entry.

Automation column: **C** = decided by a counter over the JTAG bridge (plan step 6), **A** = decided by the audio loopback recording (plan step 7), **P** = needs the pad override to drive it (plan step 4), **M** = stays manual (visual or listening).

## 1. Ready to run now (cores on the card)
| ID | Test | Cores and files | Pass condition | Auto | Source |
|---|---|---|---|---|---|
| T1 | Mera against Helix on the pipelined window unit (SEQ 1) | DEV 236 (Helix) vs 237 (Mera), same MP3 files | `MP DEC AVG` (budget 26,122 us per 1152-pair block at 44.1 kHz), UNDER RING, DRY, HW UNDER EV/TK, GOV PANIC and ACCT ERR/BAD all 0; Mera average at or below Helix | C, P | B-1197, B-1200 |
| T2 | SEQ 2 against SEQ 1 | DEV 240 vs 237 (same firmware, bitstream only) | same rows as T1; `MP DEC AVG` should fall (window unit 535 against 1,015 clocks per slot) | C, P | B-1203 |
| T3 | Estimated total `~M:SS` for MP3s with no Xing/Info frame count | DEV 238 (Helix) and 239 (Mera) with `work/rate-test/untagged/` (9 files, lengths in its README) | the shown `~` total is within the README's real length (VBR file `stereo_44100hz_vbr_q4_90s_untagged` is EXPECTED to be wrong); tagged files show no `~`; Helix and Mera agree | M (text on screen; one photo, or read the numbers behind it) | B-1201, issue 026 |
| T4 | Mera decode correctness on hardware | DEV 237/239/240 against the 59-file library (or a chosen subset) | no audible or measured glitch; ACCT ERR/BAD 0; loopback recording matches the same file on DEV 236 within the measured noise floor | A, C | B-1197 |
| T5 | Mera robustness: the host reviews missed goals (heap gap, stack `sc[39]`, D$ misses) | a long soak on DEV 237/240 (all library files in sequence, tempo and speed changes) | no hang, no panic, no stack or heap trip, GOV PANIC 0 | C, P | B-1198 (host MODEL only) |
| T6 | `gfx_set_target` fence: draws are no longer lost when Now Playing redraws | any Player 2 build on `main` (all of 236-240) | Now Playing redraws complete on every track change; no missing icon, bar or text after many changes | M (visual), P to drive it | B-1185 (host only, "never seen on hardware") |

## 2. Closed (do not retest unless the code changes)
* Non-44.1 kHz output rate (B-1171) and mono through the window unit (B-1172): passed on a Pocket 2026-11-26 (B-1184, DEV 234 and 235); 22.05 kHz noise is parked (D-C05).

## 3. Open defects to watch (regression, not yet testable until fixed)
| ID | Item | Measured how | Source |
|---|---|---|---|
| W1 | HW GAIN ON-to-OFF click | A (loopback) | memory: Cymo recordings state, NOT fixed |
| W2 | Click at track change | A | memory: Cymo features state, NOT fixed |
| W3 | Tempo above 1.75x click | A | memory: Cymo tempo state, parked |
| W4 | 22.05 kHz noisy (resampler only runs at 44.1 kHz) | A | D-C05, parked |

## 4. Older items I could not confirm (CONFIRM with the owner)
* Meter-preset Pocket checks "listed in the status note above" (ROADMAP line 118, 2026-11-07).
* Recording sessions with a MONO plug, groups 9 and up (ROADMAP 15c, marked UNVERIFIED in the 2026-11-07 audit).
* Headphone-plan gates D-G01 to D-G05 (ROADMAP 15).
* Settings migration and meter packs (DEV 185 line): the state may already be closed; no later audit entry was read.

## 5. What the bridge and the pad override change
* T1, T2, T5: after step 6 these need no person; the script plays the same list on each core and writes one table.
* T4, W1 to W4: need the loopback recording (step 7); counters alone cannot tell how it sounds.
* T3, T6: stay mostly manual; the pad override only drives them, a photo or a person decides.
* The pad override is not needed to read counters; T1 and T2 can be run by hand with the counters read over JTAG (step 5) before step 4 exists.

## 6. Questions for the owner
1. Is this list complete, and are the items in section 4 still open?
2. Pass limits: "Mera at or below Helix" and the 0 counters are mine; is a percentage margin wanted?
3. Which file list for T1/T2/T5 (the 59-file library, or a fixed subset such as the rate-test and untagged sets)?
