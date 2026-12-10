# Session handoff 2026-12-10: Mera is the default MP3 decoder

Read this first, then `docs/CURRENT_STATUS.md` (top paragraph), `docs/ROADMAP.md` (the owner sets the order) and the audit entries B-1193 to B-1237. It covers 2026-11-26 to 2026-12-10 for the MP3 decoder; the earlier part is in `SESSION_HANDOFF_2026-11-26_AUDIO_FIXES_MP3_V2_TALOS_V2.md`.

## State in one paragraph
Mera (the own MP3 decoder v2, `fw2/decode/mp3v2/`) is the default: `fw2/build.sh` defaults to `MP3V2=1` (D-C19, B-1235). `MP3V2=0` builds Helix, byte-identical to a tree without Mera code; the owner wants it kept for comparison during extended testing (do not remove it). `main` is pushed (last commit `9b0d6658`, D-C20). Nothing is released since v0.7.5. On a Pocket (DEV 244 and 245, JTAG gates, B-1224 to B-1234): the six-gate suite ran 3.8 h clean, resyncs and errors are 0 at 1.00x and at 1.75x (10 tracks), natural gapless changes add no resync, the governor and `MP DEC MAX` rises are seeks and track changes. Mera load is about 25-26 % of the block budget (Helix 31.7 %).

## Decisions made this stretch (docs/DECISIONS.md)
D-C17 further speed-ups parked (the 20 % gate is to be restated by the owner; it is not met). D-C18 the model-cycle overhead of the stage counters is reported, not gated. D-C19 Mera default, Helix kept. D-C20 the FLAC-arena proposal parked (commit `9e748cc2` on branch `worktree-agent-a658534c28cb0c058`, not merged; keep that branch).

## What changed in code
End-of-file skips are no longer counted as resyncs (pending until a frame follows; B-1227, `fw2/cores/mp3_frames_core.h`, tests in `sim/test_p2_mp3v2.py`). `tools/dbg/mera_gates.py` has new gates `maxprobe`, `resyncwalk`, `acct`, `posw` (JTAG, DEV core with the debug port only). Notices: `NOTICE.md`, `docs/ATTRIBUTIONS.md`, `docs/PROVENANCE.md` carry minimp3 (B-1236).

## On the card (`/Volumes/Pock`)
Test cores TAU DEV 238, 239, 242 (clean reference) and 245 (latest, debug bitstream with the JTAG port). Firmware is separate from the bitstream. Cleanup of the older ones needs the owner's OK (rule: ask before any SD write; `tools/install_dev_core.py`).

## Open
- Owner: restate the 20 % gate; the listening pass and extended testing; review C4.
- Parked, recorded: similarity run, the upstream README/credit read (U5), `tools/mp3v2/upstream_watch.py` (not written); the speed-up levers in D-C17.
- `ACCT ERR/BAD` rises at about 3 of 9 natural ends after a seek near the end (LAST DELTA about -2,977 pairs = 67 ms): counted, not audible (B-1230, B-1232); cause not found.
- Unmerged: Talos contract v0.2 (branch `worktree-agent-a5d3a15fa02e9e312`), `sched-v-v1.2-rc1` (held for the owner's post-0.7 review, one uncommitted change in `../tau-alpha-sv12s2`), `diagrams-v060`, the issue-026 fix on `worktree-agent-ad49d8760a76029dd`.
- Planned, nothing applied: Apache 2.0 relicensing (D-L01), Talos v2, a release with Mera as default (needs the owner's OK on the version).
- Not run on a Pocket: the new default build as such (DEV 241-245 were built with `MP3V2=1` by flag, so the image is the tested one), the 1.75x run with seeks, a listening pass.

## Traps hit
First JTAG call after a gap can fail silently (the runner retries). The port's cycle counter wraps every ~64 s. `HW UNDER EV` rises on every pause (not a fault). A test started with the card still in the Mac produces nothing: check the card is in the Pocket and a track is playing (`pos 0 total 0` means not playing). The repo path has a space: the Makefile needs the symlinked toolchain dir (`RISCV_TOOLCHAIN_BIN`, `RV_BIN`).
