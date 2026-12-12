# Breaking away from HarpMudd: the remaining plan (proposal, 2026-12-12)

Status: PROPOSAL for the owner. Nothing here is started except what earlier decisions already did. It continues D-T20 (target: no HarpMudd-authored lines in anything that ships, third-party code stays with attribution), D-L01/D-L02 (Apache 2.0 intent, holder alfatreze) and the finished Talos replacement (`HARPMUDD_REPLACEMENT_PLAN_TALOS_2026-12-11.md`). It draws no legal conclusions: HarpMudd's work is MIT, so keeping their text with the notice is allowed; removal is the owner's ownership goal.

## 1. Where things stand (blame census 2026-12-12, B-1264)
Method: `git blame -w -M -C -C`, a lower bound (a line the owner later edited counts as the owner's). 306 files in src, fw, fw2, sim, tools, legacy-harpmudd, third_party and docs/archive still carry attributed lines.

| Group | Lines | Meaning for the plan |
|---|---|---|
| A. Third-party that HarpMudd committed (not their code) | third_party 32,767 (Helix, picojpeg, Inter, licence texts), VexRiscv_Full.v 6,657, Analogue APF template files (`src/fpga/apf/*`, `core_bridge_cmd.v`, `io_*`, `mf_*`, parts of `core_top.v`), agg23 files (`data_loader.sv`, `sound_i2s.v`, `sync_fifo.v`) | STAYS, with attribution. Fix the measure, not the code (step 7). |
| B. Quarantined | `legacy-harpmudd/` 9,320; `docs/archive` about 560 | Archive locally, delete from the tree (step 1). |
| C. Generated data | `font_rom.v` 3,070, `font_ram.v` 1,212 | Regenerate with a rewritten generator (step 5). |
| D. Shipped first-party RTL and constraints | `tau_soc.v` 508, `core_game.vh` 391, `core_top.v` 315 (mostly the APF shell), `pcm_fifo.v` 142, `tgt_cmd.v` 133, `ap_core.qsf` 761 (project file), `tau_gfx.sv` 24, constraints 13+20, `tau_talos.sv` 183 | Rewrite (steps 3, 4) or settle (step 6). |
| E. Firmware | `fw2` and `fw` headers: 42 lines in five files | Trivial rewrite (step 3). |
| F. Tools and tests | `tools/` 2,322 lines in 52 files (flac_verify, rv32sim, flac_ref, gen_eq_coeffs, flac_make_test, library_check, gen_font_rom ...); `sim/` testbenches about 700; `sim/common` 166 | Rewrite or retire (step 2). |
| G. Frozen reference | `sim/oracle/tau_talos1_oracle.sv` 665 | Retire after the Pocket proof (step 8). |

tau_talos.sv: 183 lines remain by blame (156 unchanged in place). They are not all generic: about 119 are statements. Blame cannot tell coincidence from influence; see step 6.

## 2. Local archive (before anything is deleted), outside git
Location (proposed): `~/Tau-Archive/harpmudd-2026-12-12/`, never inside the repository, not on a path git or the release scripts read. Contents: `repo-mirror.git` (a bare `git clone --mirror` of this repository at the moment of the break, which also keeps the whole history for comparison), `tree/` (tar.zst of `legacy-harpmudd/`, `sim/oracle/`, `docs/archive/` HarpMudd documents, the old `fw/` player files as they are today), `census.txt` (this census, by file), `SHA256SUMS`, and `EXPIRES` (a date). Retention (proposed): 180 days (2027-06-12), then purge on the owner's word. A small script `tools/harpmudd_archive.py create|verify|status|purge` (purge refuses before the date and asks first). The archive is a comparison aid; no build or test may depend on it.

## 3. Steps (each ends with the evidence label in `AUDIT_TRAIL.md`)
1. **Archive, then delete what does not ship** (no RTL, no fit): create and verify the archive; remove `legacy-harpmudd/`, the HarpMudd documents in `docs/archive/` and the comparison notes that quote their code (`HARPMUDD_COMPARISON_AND_REWRITE`, `HARPMUDD_UPSTREAM_1.5_REVIEW`: review for quoted text first); update PROVENANCE. Gate: `make test-host` EXIT 0 (nothing may reference the deleted paths). Effort: hours.
1b. **Archive and remove Helix** (owner, 2026-12-12; it is third-party, not HarpMudd's, but it is the same kind of cleanup and removes the RPSL/RCSL licence burden): the `MP3V2=0` build path in `fw2/build.sh` and its Helix sources, `third_party/libhelix-mp3/` (1.5 MB, nine copies of RCSL.txt), the Helix API shim in `fw2/decode/poly_hw.c` and the `TAU_POLY_FW` switches, and the tools that read Helix (`tools/helix_tree.py`, `tools/mp3_window_derive.py`, `gen_mp3_poly_rom.py` comments, `sim/helix_poly_reference.py`). The window ROM data no longer depends on Helix (B-1168, minimp3 CC0 plus the standard), so no RTL change and no fit. Re-baselines needed: `sim/test_p2_mp3v2_build.py` compares the Mera image with the Helix image's size and hash (the heap-gap restatement of the 20 % Mera gate, D-C17, then has no Helix reference: restate it against the shipped Mera numbers), and the places that use Helix as a reference decoder (`sim/test_mp3_poly_derive.py`, the `tools/mp3v2*` measurement scripts) must switch to the CC0 minimp3 reference or be archived. Gate: `make test-host` EXIT 0 and `fw2/build.sh` default image byte-identical to today's. Archive: the same local archive as section 2. Effort: about a day.
2. **Tools and testbenches** (no fit; parallel with 5): per file, retire (superseded by `fw2`/`sdk` tests), or rewrite by the cold-author method (author sees the tool's contract and its tests only). Gate: each replacement passes the existing tests, outputs identical on the stored vectors. Effort: 1 to 2 days of sessions.
3. **Small RTL and firmware headers**, one fit bundle: `tgt_cmd.v`, `pcm_fifo.v`, `tau_gfx.sv` wrapper, `core_constraints.sdc`, `mmio.h`, `pcm_ring_fw.inc`, `font_metrics.h`. Contract first, cold author, differential bench against the old file (as for Talos), then one two-seed fit. Gate: regression R1 to R10 (D-T21: ALM/M10K/DSP no higher, setup not below +0.655 ns, hold not below +0.078 ns). Effort: about 1 day plus a 1h45 fit per seed.
4. **SoC**: `tau_soc.v` and `core_game.vh` (and the Tau-specific parts of `core_top.v`, not Analogue's template). Largest step. Contract from `MMIO_ALLOCATION.md` and the firmware's register use, unit by unit as for Talos, register-map conformance bench, whole-SoC differential against the old file, then fit and a full Pocket regression (play, seek, meters, settings, save, cover, FLAC, Diagnostic Build). Effort: several days; two fits; owner tests on the Pocket. Do not start before step 3 closes (one change at a time on hardware).
5. **Generated data**: rewrite `gen_font_rom.py` clean, regenerate `font_rom.v` and `font_ram.v`; gate: byte-identical memory contents (`sim/test_font_atlases.py` and the font RTL tests). Blame resets with the new commit. No fit unless the files differ in layout.
6. **tau_talos.sv, the 183 left**: decide, do not start. Options: (a) accept: they are textually identical statements fixed by surviving code and behaviour, and the process (cold authors, blanked file) is the evidence; record it in PROVENANCE. (b) A second cold pass over exactly those runs with a fresh author and a different naming scheme for internal signals, then the gates. (b) risks making the code worse to change a count; I recommend (a) unless the owner's goal is a literal zero.
7. **Fix the measure**: add `tools/provenance_census.py` with a path allowlist (third-party files and Analogue/agg23 files are attributed to their real authors, not to HarpMudd), so "HarpMudd-authored lines remaining" is a number that can reach 0 and is checked in `make test-host`. Moves of third-party files under `third_party/` with `git mv` keep blame following them.
8. **Retire the old-engine oracle** (`sim/oracle/tau_talos1_oracle.sv`, 665 lines) and its gate `tb_tau_gfx_diff`: only after the Talos v2 engine has passed the two-seed fit and the Pocket tests (DEV 246/248 are the start) and the owner says so. The independent references stay: the two G1 models, `tools/host/blit_reference.py`, the contract vectors. Archive the oracle locally first.
9. **Notices and licence**: `LICENSE` and `NOTICE.md` currently name HarpMudd's copyright. After steps 1 to 8 the owner decides, with whatever legal view they want, what these say (D-L02: Apache-2.0 for everything, holder alfatreze, third-party files keep their own licences). I make the edit only on instruction.

Order: 1 then (2, 5, 7 in parallel, no fit) then 3 then 4, with 8 after the Pocket proof and 9 last. Honest total: about two weeks of sessions, dominated by step 4 and its Pocket regression; I give no date.

## 4. Git history (a separate decision, not part of the steps)
Removing files from the tree does not remove them from history. Options:
- **H1 keep the history** (recommended): the history is the honest lineage, MIT permits it, every release tag, audit entry (B-NNN refer to commits) and Tau V/Omega/Gallery reference stays valid. The tree is clean; the archive mirror is only a convenience copy.
- **H2 rewrite history** with `git filter-repo` dropping the paths: every commit hash changes, release tags and audit references break, every clone must be recreated, force-push required. Only removes the listed paths; lines of kept files still descend from their commits.
- **H3 new repository from a snapshot**: a clean start with no inherited history; loses blame, bisect and the audit chain's commit links; releases and the fork relationship need a plan.
Also: the GitHub repository is a fork of HarpMudd's (the default `gh` target is the upstream parent, rule 8). Detaching a fork is a GitHub support request or a new repository (H3). I do none of these without an explicit instruction and a fresh verified mirror first.

## 5. Related, not HarpMudd
`data_loader.sv` says it was ported from an opengateware file in a GPL-3.0 repository, while the file itself carries agg23's MIT header (audit A8, open question Q2). Rule 7 (no copyleft into this MIT project) says settle it before the Apache switch; the clean answer is to rewrite `data_loader.sv`, `sound_i2s.v` and `sync_fifo.v` from their contracts in step 3 as well, which also removes the agg23 attribution burden. Helix (RPSL) is no longer needed (owner, 2026-12-12): step 1b archives it.

## 6. Owner decisions needed
1. Archive location and retention (proposed `~/Tau-Archive/`, 180 days).
2. Step 6: accept the 183 Talos lines (a) or second pass (b).
3. Step 3: also rewrite the three agg23 files and `data_loader.sv`'s GPL question (recommended yes).
4. Git history: H1, H2 or H3, and whether to detach the fork.
5. Step 9 wording and any legal review.
6. Helix removal as in step 1b (it replaces the earlier question of keeping it).
7. Whether `core_top.v` (APF shell) is treated as Analogue's template (stays) or rewritten.
