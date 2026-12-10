# Talos v2 contract v0.2: oracle-side notes

> **ORACLE SIDE. Never give this file to the clean-room RTL author or to the cold G1 model author** (`TALOS_ENGINE_V2_CLEANROOM_PROCESS.md` sections 3 and 8; conformance plan section 10 checklist). It names what the model must change, which would anchor a cold re-check.

## STATUS
*(updated at every commit; the last update is the final state)*
* **Update 2026-12-10:** this work is merged into `main`. Owner items O1 to O3 were approved on 2026-12-10 (D-T26); O4 to O6 are open. Section 4's finding was fixed on 2026-11-26 (B-1185: `gfx_set_target` fences when the target changes; host test red then green; not observed on a Pocket); the sections below describe the state before that fix. The "Branch" line below is history.
* **Branch** `worktree-agent-a5d3a15fa02e9e312`, fast-forwarded to main `0bc07e9c` before work; not pushed, not merged. Audit entry **B-1182** (other branches use up to B-1181; renumber at merge if needed).
* **Done (committed):** text-weights tool and test corrected (red then green); contract v0.2 (`TALOS_ENGINE_V2_CONTRACT.md`, change log, 100 rules, section 11 resolutions); conformance plan v0.2; `TEXT_WEIGHTS_REDO_2026-11-25.md` rewritten with a correction section; this note; audit entry B-1182.
* **Not done (by design or out of scope):** the G1 model is NOT edited (a cold author rebuilds it from v0.2; section 2 lists what the rebuild must show); the differential is not re-run with a v0.2 model; `canvas.py`/`tau_fb.js` clamp fixes not made; `docs/MMIO_ALLOCATION.md` "8 bits" sentence not fixed; `fw2` fences before `gfx_set_target` not added (owner decision, section 4); nothing on a Pocket, no fit, no RTL.
* **Gates run:** `sim/test_derive_text_weights.py` 21 checks PASS (the old arithmetic fails the C-CHAR-3 check in 31,620 of 104,448 cases: red before the fix); V-CHAR differential on the shipped engine (`run_diff.py --sets V-CHAR`): 62 vectors, 18 IDENTICAL, 43 IMP-TEXT-DARK, 1 PARAM-Q2, 0 UNAPPROVED. Doc links: **0 new broken links, 0 new missing paths** (baseline 112 / 450). **Model fast test (`tools/talos_v2_model/test_model.py --fast`): FAILS (exit 1, StopIteration in `test_weights`)**, by design of this change: its data check reads the v0.1 table rows from the contract and from `TEXT_WEIGHTS_REDO_2026-11-25.md` ("new (derived)", "current (inherited)", two `TEXT_W_LIGHT` rows) and compares them with the model's v0.1 constants; v0.2 replaced those rows. An edit of `test_model.py` to make that check version-aware was refused by the session's permission classifier (the brief says the model is not edited), so the check stays red until the cold G1 rebuild from v0.2 (or an owner-approved one-function change of `test_weights`). Full `make -k test-host`: see the final report block.
* **What a fresh session does next:** (1) if the final report block below says a gate failed or did not finish, re-run it: `python3 tools/check_doc_links.py --baseline docs/research/provenance-2026-11-25/doc_links_baseline.json --hard-only`, `python3 tools/talos_v2_model/test_model.py --fast`, `make test-host` (about 45 min, after `eval "$(python3 tools/toolchain.py export)"`); (2) hand the owner items of section 3 to the owner; (3) after approval, start the cold G1 rebuild from contract v0.2 (author must not see this note, the v0.1 model, the gap list or the differential results), then the oracle side re-runs `make talos-v2-diff` and checks section 2's expectations; (4) then X1.

* **Full `make -k test-host` (2026-11-26, SDKROOT MacOSX26.5): exit 2.** Every command of the `test-host` recipe passed up to its last one; the last one, `tools/talos_v2_model/test_model.py --fast`, failed (the StopIteration explained above). Nothing else failed.
* **Final report (as returned to the caller):** contract v0.2 has 100 rules: 41 PINNED, 30 MATCH, 17 FREE, 9 CHANGE, 2 OPT-IN, 1 REQUIREMENT. One proposal remains, capability bit 24 (owner item O2); 23 rules are new. The 32 gaps were resolved as follows: 23 by a contract text change, 3 by a plan change, 2 by a stated decision, and 4 left free on purpose. The 5 contradictions, the 12 old-design passages and the 7 uncheckable requirements are all answered in contract section 11. New text tables: dark `0 4 6 7 8 9 10 11 12 13 13 14 15 15 16 16` (mean/worst dL* 1.898/6.45 against 1.949/6.45 shipped); light `0 0 1 2 2 3 4 4 5 6 7 8 9 11 13 16` (2.182/6.35 against 2.958/10.45). Shipped `fw2` can trigger the set_target race, from `gfx_frame_begin` and `gfx_compose_begin`, because no fence comes before either target write (found by reading the code only). Owner items O1 to O6. **A fresh session must next:** get the owner to decide whether the model fast test's v0.1 doc cross-check may be made version-aware or must stay red until the cold rebuild, then take steps (2) to (4) above.

## 1. Text weights (deliverable 3)
Tool fixed (`engine_mix565` = C-CHAR-3 on the fields); refit reproduced independently of the comparator: dark `0 4 6 7 8 9 10 11 12 13 13 14 15 15 16 16` (= the comparator's), light `0 0 1 2 2 3 4 4 5 6 7 8 9 11 13 16` (= the comparator's). Mean / worst |dL*| on the engine: dark refit 1.898 / 6.45, shipped 1.949 / 6.45, v0.1 1.980 / 6.45; light refit 2.182 / 6.35, in use 2.958 / 10.45, v0.1 2.334 / 6.35. Metric defined in the tool, the contract (3.4) and the redo note.

## 2. Changes the cold G1 model author's rebuild must show (do not make them in the v0.1 model)
Expected differences of a model written from v0.2 against `tools/talos_v2_model/talos_v2_model.py` (v0.1):
1. `reset()` keeps `fill_seen` and `fill_done_line` (C-RST-4).
2. `fill(n)`: the buffer-1 offset only for `n` < 360 (C-FILL-1).
3. Text tables: default `TEXT_W_DARK` and `TEXT_W_LIGHT` = the v0.2 rows; the shipped dark and light rows used only for the classes (C-CHAR-4, C-CHAR-7).
4. C-DBUF-1: the row's first word decides (v0.1 model already computes this; comment).
5. C-Q-2: held vs dispatched (the v0.1 model treats "stall" as nothing dispatched; the v0.2 model must also express a dispatched-and-waiting command: 256 in the engine).
6. C-DBUF-4: a `DBUF_CPU` change while busy redirects whole rows (the v0.1 model flags it nondeterministic; acceptable if the vector class is TIMING/OOD and rows are checked whole).
7. New behaviour: `cmd_rev` (C-REV-2), `FEAT_WIDE` (C-WIDE-1), `FEAT_OVERLAP` snapshot result (C-OVL-1), capability bits 22..24 (C-CAP-1), `FB_GO` bit 23 decode (C-IF-6).
8. C-FILL-3: two close requests both served (the v0.1 model is transaction level: it serves every fill already; the bench side needs the fill-order monitor).
9. Elaboration rules C-PAR-2 (VIEW needs `FILL_WORDS` 400, at most 2,048), C-PAR-3 (weights <= 16), C-SOC-1 (no engine error for VID40).
10. Vectors: V-DSB strides 512 and 1,023; marks in both buffers for V-FILL/V-DBUF; compared fills after `wait_idle`; the new sets V-WIDE, V-OVL, V-REV, V-CAP; the CRC as defined in plan 2.1 (the v0.1 model's CRC already matches: `zlib.crc32` over little-endian words).
11. Comments to v0.2 wording for GAP-05, -07, -08, -13, -16 (no result change).

## 3. Owner-approval items (also contract section 9)
* **O1 parameter names:** `FEAT_WIDE` (capability bit 22), `FEAT_OVERLAP` (bit 23), default 0, in no named set until their cost is measured.
* **O2 capability bit 24** = "`cmd_rev` honoured", 1 in every v2 build. D-T23 put the capability bits at `[21:17]` (plus 22, 23 reserved), so bit 24 is beyond what was decided; it also changes `R_GFX_STATUS` in the TAU set (no reader of bits 30:17 exists).
* **O3 the light table:** the corrected refit differs from the shipped light table at nine levels (the withdrawn alternative differed at six); D-T23 Q2 took "the derived table": confirm the corrected one.
* **O4 SBLIT burst target** 4.0 realistic cycles per output pixel (requirement: the no-regression ceiling 16.9).
* **O5 stale fill requests** (C-FILL-3): ask the scan-out contract owner whether a request older than one scanline may be dropped and counted.
* **O6 bit 23 semantics:** row order only (addresses unchanged), BLIT/COPY/CBLIT only, other opcodes ignore it.
* Also for the owner (not contract): the `fw2` fences of section 4; the stale `MMIO_ALLOCATION.md` decode sentence.

## 4. The set_target finding (D-T25 item 3): can shipped `fw2` trigger it?
**Answer: yes** (by static reading; no hardware observation). The engine takes `dbuf_cpu_buf` per row; `gfx_set_target` (`fw2/gfx/gfx.c`) does `wait_fifo()` (waits only for a free queue slot) then writes `R_DBUF_CPU`. Call sites:

| Call site | Fence before the target write? | Can queued commands be redirected? |
|---|---|---|
| `gfx_frame_begin` (to the idle buffer) | **no** (the fence inside `set_bases` for the copy that follows comes after the write) | **yes**: rects and text drawn into the displayed buffer just before (incremental drawing between frames) may land in the idle buffer, where the full-screen copy queued next overwrites them: they are lost from the screen until redrawn |
| `gfx_compose_begin` (to the idle buffer), called from `meters_tick` (`fw2/ui/meters.c`) | **no** | **yes**: Now Playing draws time text, the progress bar and icons (`fw2/ui/nowplaying.c`) and then calls `meters_tick`; anything still queued outside the meter box lands in the idle buffer and is missing from the screen until redrawn (inside the box the box copy overwrites it) |
| `gfx_frame_end`, hold path and normal path | yes (`fence_why(1)` first) | no |
| `gfx_compose_present` (back to the displayed buffer) | yes (`fence_why(4)`, `fence_why(5)`) | no |
| `gfx_recover` (writes `R_DBUF_CPU` directly) | waits for idle (up to 50 ms) | no, unless the 50 ms wait times out |
Packs cannot trigger it (they do not set the target). `fw2/ui/theme.c` writes `TEXT_MODE` without a fence (cosmetic: a full repaint follows). Whether it is visible in practice depends on the queue being non-empty at those two moments; not observed or measured on a Pocket. Fix (owner decision, firmware): a `fence_why` in `gfx_set_target` when the value changes, or in the two begin functions.

## 5. Remaining unknowns
* DSBLIT and CORNERS realistic-path ceilings (Gallery's engine not run on the realistic path).
* The cost and resources of `FEAT_WIDE`, `FEAT_OVERLAP` and the SBLIT burst (map probes after RTL).
* Whether the scan-out contract allows dropping stale fill requests (O5).
* A port-level realistic cost bench for the package does not exist yet (the oracle bench reads an internal signal).
* `text_light` sampling granularity inside a CHAR is not established (only that it is read while a command executes); the contract leaves it FREE (C-ORD-5) and requires a fence.
* The full pack-stream replay through the realistic bench (plan 7.6) is not built.
