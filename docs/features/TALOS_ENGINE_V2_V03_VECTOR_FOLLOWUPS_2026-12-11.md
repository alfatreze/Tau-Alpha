# Talos engine v2: vector follow-ups after contract v0.3 (2026-12-11)

Follows D-T27 and `TALOS_ENGINE_V2_CONTRACT_V03_DRAFT.md`. Scratch trees (gitignored): model A `work/talos-g1-cold`, model B `work/talos-g1-cold-b`, comparison `work/talos-g1-compare` (stimulus ids below are from there).

## Done

| Item | Result |
|---|---|
| `canvas.py` (SDK model) lacked the BAR `lit` clamp and the SBLIT height clamp (C-BAR-1, C-SBLIT-2) | Fixed in `sdk/sdk/conformance/canvas.py` (also its box validator) and in the lab twin `tools/meters/preview/tau_fb.js`. New `sim/test_canvas_clamps.py` (red on the old file with 3 failures, green now), in `make test-host`. `test_meter_wasm_golden`, `test_sound_map_twin` and `test_sdk_conformance` still pass. |
| Six vectors said to compare FREE results (comparator finding) | Five are model A's `rst_during_rect/blit/char/sblit` and `dbuf_change_while_tall_rect_queued`. **Checked: they already carry `crc32 = null` and observe only the command after the reset (or nothing).** The comparator's finding for these five was therefore an artefact of how its adapter compared memory, not a defect in the vectors (INFERENCE: I did not re-run its adapter). No change. The sixth, model B's `V-STAT/free-count`, did depend on B's step unit: its two checkpoints after `step 1` and `step 3` are removed (the idle wait remains). B regenerated: 442 vectors, `test_model.py` OK. |

## Model fixes (done, scratch trees, same day)

Two agents fixed the models from the v0.3 text (agent B was told not to read A's source). Model A: RRECT/CORNERS take the buffer once per row (`_rrect`); its new test is red on the old code. Model B: fill requests survive an engine reset, `VID_MODE[1]` reads pending until the latching vblank, the snapshot applies only when a source word is also a destination word, and requests split where the address wraps (new tests red on the pre-fix copy, 4 of 4); one B vector changed (`V-RST/fill-outputs-kept`), five new ones added. Test totals: A 35 tests, B 32 tests (1 existing skip), 0 failures.

## Comparator rerun after the fixes (3,300 stimuli, same seeds)

| | before | after |
|---|---|---|
| identical | 2,720 | 2,759 |
| traffic only | 131 | 118 |
| differ in state | 158 | 138 |
| rejected by both (elaboration) | 285 | 285 |

- Clusters P1, F1, F2, F4 and T3 are **gone**. The C-DBUF-4 row-split probe reports no split for either model on every command (RRECT, CORNERS, RECT, BAR, CHAR, COPY and the rest).
- Left: F3 (14, FREE), X (125, 120 tagged FREE) and the traffic-only T1a, T1b, T2 (all contract-conforming).
- The 5 non-FREE state differences are model A's `rst_during_rect/blit/char/sblit` and `dbuf_change_while_tall_rect_queued`. Their memory is FREE in A's own vectors (`crc32` null); the comparator's adapter compares it anyway. They are an adapter artefact, so there are **no unexplained state differences**. (The adapter could be taught to honour A's FREE marks; not done.)

## Still open

- Import one model, or both as a cross-check pair, into `tools/talos_v2_model/` (owner's choice). Until then the models are scratch.
- Vectors from the five reproducers exist only in B's generator (`v_v03`); A has no matching vectors. A shared-format set is the import step.
- B's `V-RST/full-queue` note still says the contract is silent about fills at reset (stale text, vector unchanged).
