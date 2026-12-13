# Talos engine v2 contract: v0.3 clarifications (DRAFT for owner review)

Date 2026-12-11. Source: the differential run of the two cold G1 models, `work/talos-g1-compare/COMPARE.md` (3,294 stimuli, 10 clusters; the run is host-only and neither model is the engine). Each item gives the contract place, the finding, the proposed sentence, and whether the owner must choose. Nothing here is in the contract until the owner approves it; v0.2 stays the text authors work from.

## A. Needs an owner choice (the contract is silent or ambiguous)

**1. Fill request pending at engine reset (C-RST-1, C-RST-4, C-FILL-3). Cluster F1.** A keeps the request and serves it after memory returns; B drops it.
- Option 1 (recommended, keeps C-FILL-3 simple): "The engine reset does not discard fill requests: a request seen before or during the reset and not yet served is served, and reported, once memory is available after `reset` falls."
- Option 2: "A fill request not yet served at engine reset is discarded without a report; C-FILL-3 applies to requests seen after `reset` falls."
- Check before choosing: whether the shipped RTL clears the request flop at reset (it decides what the replacement must match).

**2. `VID_MODE` bit [1] and `view_en` (2.2.3, viewer builds). Cluster F2.** A reads 1 while a mode request waits for the vblank; B always reads 0.
- Option 1 (recommended): "`VID_MODE[1]` (pending) reads 1 from a write of `VID_MODE[0]` that differs from the latched mode until the vertical-blank edge that latches it. `view_en` follows `VID_MODE[0]` in engine-only benches."
- Option 2: take `VID_MODE` reads out of the engine vectors until the second-step viewer contract defines them.

**3. Meaning of "overlapping" in C-OVL-2. Cluster F4.** For a BLIT with `FEAT_OVERLAP` and blend whose destination rows overlap each other (`DST_STRIDE` < w) but not the source, A gives the `FEAT_OVERLAP`=0 result and B the snapshot.
- Proposed: "In C-OVL-2, *overlapping* means that some source word of the command is also a destination word of the same command. A command whose destination rows overlap each other (`DST_STRIDE` < w) is outside the C-OVL-1 domain; with `FEAT_OVERLAP` = 1 its result equals that with `FEAT_OVERLAP` = 0 when its source does not overlap its destination."
- Alternative: declare that case FREE. Either is acceptable; the word needs a definition.

## B. Clarifications that follow from pinned rules (low risk, recommend approving)

**4. RRECT and CORNERS buffer choice (C-DBUF-4, C-RRECT-2). Cluster P1.** Model A takes the CPU buffer once per pass (fill rows, then corner spans), so after an unfenced `DBUF_CPU` change a row's fill and its corners can land in different buffers. That breaks the PINNED "a row is never split". Model B is right.
- Proposed: "For RRECT and CORNERS, a row is every word the command writes in that row, fill and corner words together. The CPU buffer is taken once for that row, before its first write, and every word of the row uses it. C-RRECT-2 frees the order of the corner words, not the buffer choice."
- Add a vector: RRECT and CORNERS with a racing change, checking no row is split (not a compare against one engine's timing).

**5. Rows that cross a wrap (C-MEM-1, C-GEN-2, C-BLIT-1). Cluster T3.** A splits the memory request at word 2^19 or 2^25; B issues one request whose words wrap, which a real engine cannot do.
- Proposed: "A request covers consecutive word addresses only. A row that crosses word 2^19 (frame offset) or 2^25 (blit class) is split at the crossing, and the words after the split continue at the wrapped address."
- Also state whether a BLIT row crossing 2^25 is in the legal domain: C-BLIT-1 does not exclude it, but the SBLIT domain does ("without wrapping 2^25"). Recommended: in domain for BLIT.

**6. Timing is FREE, say so once (C-ORD-5, C-RST-2, C-DBUF-4). Cluster X (132 stimuli, 126 already tagged FREE).**
- Proposed: "When a sticky field, `TEXT_MODE` or `DBUF_CPU` changes while a command runs, the engine may use the old or the new value for any row that has not started. A conformance vector counts steps only in units it defines; memory after a reset during a command is FREE (C-RST-2) in every vector set."
- Six vectors compare FREE results exactly (A: `rst_during_rect/blit/char/sblit`, `dbuf_change_while_tall_rect_queued`; B: `V-STAT/free-count` checkpoint 3). They must be rewritten or marked FREE before they gate any engine.

**7. SBLIT/DSBLIT read order versus the free read pattern (C-ORD-1 and C-SBLIT-5 / C-DSB-3).** Both authors flagged an apparent clash; both models behave the same (every source word of an output row is read before that row is written, row by row).
- Proposed sentence under C-SBLIT-5 and C-DSB-3: "The read pattern is free only within one output row; C-ORD-1 (all source words of the row before the first destination write of the row) still holds."

## C. No change needed (record only)

- F3 (BLIT with `FEAT_OVERLAP` outside the C-OVL-1 domain): both conform. Optional sentence: "outside the domain an engine may give the snapshot or the top-down result."
- T1 (keyed BLIT pre-read or skip), T2 (repeated corner spans): both conform to C-BLIT-7 FREE and C-RRECT-2 FREE. Optional note under 7.3: a key-only pre-read is allowed (2wh); corner spans may be written more than once within the 4 x cuts ceiling.

## D. Defects outside the contract text

- `canvas.py` (the SDK model) lacks the BAR `lit` clamp and the SBLIT row clamp that the contract says are corrected (model B's report). Not a contract change; a fix to the oracle-side model, to be made before it is used as a reference.
- Neither cold author flagged F4 or T3; both reached agreement on COPY, RRECT/CORNERS column 0, double fill requests, font registers, VIEW decode and queue depth (the agreement is evidence, not proof: two authors can misread alike).

## E. After approval

1. Owner decides items 1 to 3 (and confirms 4 to 7).
2. Edit the contract to v0.3 with the approved sentences; list them in `TALOS_ENGINE_V2_CONTRACT_V02_NOTES.md` style notes (D-T26 follow-up).
3. Repair the six FREE-result vectors; add the P1 and wrap vectors; merge the better of the two cold models (or both, as a cross-check pair) into `tools/talos_v2_model/`.
4. Only then use the vectors as the gate for the first the previous author replacement unit.
