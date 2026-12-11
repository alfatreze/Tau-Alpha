# Talos engine v2: vector follow-ups after contract v0.3 (2026-12-11)

Follows D-T27 and `TALOS_ENGINE_V2_CONTRACT_V03_DRAFT.md`. Scratch trees (gitignored): model A `work/talos-g1-cold`, model B `work/talos-g1-cold-b`, comparison `work/talos-g1-compare` (stimulus ids below are from there).

## Done

| Item | Result |
|---|---|
| `canvas.py` (SDK model) lacked the BAR `lit` clamp and the SBLIT height clamp (C-BAR-1, C-SBLIT-2) | Fixed in `sdk/sdk/conformance/canvas.py` (also its box validator) and in the lab twin `tools/meters/preview/tau_fb.js`. New `sim/test_canvas_clamps.py` (red on the old file with 3 failures, green now), in `make test-host`. `test_meter_wasm_golden`, `test_sound_map_twin` and `test_sdk_conformance` still pass. |
| Six vectors said to compare FREE results (comparator finding) | Five are model A's `rst_during_rect/blit/char/sblit` and `dbuf_change_while_tall_rect_queued`. **Checked: they already carry `crc32 = null` and observe only the command after the reset (or nothing).** The comparator's finding for these five was therefore an artefact of how its adapter compared memory, not a defect in the vectors (INFERENCE: I did not re-run its adapter). No change. The sixth, model B's `V-STAT/free-count`, did depend on B's step unit: its two checkpoints after `step 1` and `step 3` are removed (the idle wait remains). B regenerated: 442 vectors, `test_model.py` OK. |

## Not done yet (needs the models to follow v0.3; both models are cold-author scratch trees)

Under v0.3 each model is wrong somewhere. The expected result of each reproducer in `work/talos-g1-compare/repro/` is:

| Cluster | Reproducer | v0.3 expected | A | B |
|---|---|---|---|---|
| P1 RRECT/CORNERS buffer per row | `own:dbuf_race/RRECT/n1`, probe `dbuf_row_probe.py` | no row split (B's reading) | **fails** (splits after 22 / 14 / 6 steps) | ok |
| F1 fill pending at reset | `own:dir/fill_pending_at_reset` | served after reset (D-T27) | ok | **fails** (drops it) |
| F2 `VID_MODE[1]` | `own:dir/vid_mode_pending` | read 0x6 before the vblank | ok | **fails** (0x4) |
| F4 overlapping dst rows + blend | `own:dir/ovl_dst_rows_overlap_blend` | the `FEAT_OVERLAP` = 0 result | ok | **fails** (snapshot) |
| T3 row crossing 2^19 / 2^25 | `own:dir/rect_row_crosses_2p19`, `blit_row_crosses_2p25` | request split at the crossing | ok | **fails** (one wrapping request) |

Next: fix those in the two scratch models (A: P1; B: F1, F2, F4, T3), add the five reproducers as vectors in the shared format, rerun the comparator for 0 state differences outside FREE, and only then import one model (or both as a cross-check pair) into `tools/talos_v2_model/`. The import choice is the owner's.
