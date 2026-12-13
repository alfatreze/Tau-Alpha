# MP3 window unit in Clash: exploration plan

Status: PLAN ONLY. Nothing started, nothing decided. The owner orders the work (`docs/project/ROADMAP.md`).
Evidence labels: `est` = estimate, `host`/`quartus` = measured. Nothing here is Pocket-measured.

## 1. Question
Can a Clash (Haskell to Verilog) reimplementation of `src/fpga/core/tau_mp3_poly.sv` reach a smaller or faster window unit than the hand-written `SEQ` 1 / `SEQ` 2, so that the CPU share of MP3 decoding drops further?

## 2. Starting point (measured, from this project)
* `SEQ` 0: 4,691 clocks per stereo slot. `SEQ` 1 (pipelined, default): 1,015. `SEQ` 2 (two multipliers): 535 (not fitted).
* Fit of `SEQ` 1 against `SEQ` 0 (`quartus`): ALMs +1,322 (15,664 to 16,986 of 18,480, 91.9%), regs +246, M10K 281 to 282, DSP 23, setup slack +0.656 ns unchanged.
* Limit is resources (ALMs, DSPs), not the idea of more parallelism. Predicted decode load with the fast unit: Mera about 22-23%, Helix about 20% (`est`, not re-run in the model).

## 3. What Clash could and could not give
* Gives: cheap sweeps of pipeline depth, multiplier count, banking and sequencer width as type-level parameters; a typed description with a Haskell spec model beside it.
* Does not give: speed by itself. Any gain comes from architecture, and the same architecture written in SystemVerilog would fit the same.
* Honest prior: the hand-written unit is only 296 lines. The likely outcome is "equal", with the value being the sweep. Treat a clear win as unlikely until a fit shows it.

## 4. Reuse from the Clash project (`../Dethrace-Clash`, read-only from here)
* Cabal/Clash setup and the Verilog-to-Quartus path (already proven on the Pocket).
* Test ladder shape: Haskell spec model, property tests, cosim against RTL.
* Any fixed-point multiply-accumulate or arbiter blocks in `rtl/` and `spec/`.
* Rule: the work lives in a tree of its own; tau-alpha stays the consumer of a generated `.v` plus a register-map contract. No Haskell dependency enters the tau-alpha build. Generated Verilog is checked in with provenance (`docs/legal/PROVENANCE.md`); no copyleft code copied in (rule 7).

## 5. Steps (cheapest first; stop at the first failed rung)
1. **Contract (host, no RTL).** Freeze the unit's interface from `tau_mp3_poly.sv` and `tau_soc.v`: register map, status bit 2 (pipelined), push/pop behaviour, mono 64 words per slot, timing the firmware relies on. Output: a one-page contract.
2. **Oracle.** Reuse the existing bit-exact references: the Python model in `tools/mp3v2/` and `make test-rtl-mp3-poly-pipeline`. Add a Haskell spec model only if it is a straight port of the same arithmetic, and diff the two.
3. **Clash block, `SEQ` 1 equivalent.** Same clocks per slot, same outputs. Gate: the existing RTL bench passes unchanged on the Clash Verilog.
4. **Sweep (host synthesis estimate).** Vary multiplier count, depth and sequencer width; use a quick Quartus map (not a full fit) for ALM/DSP/M10K numbers.
5. **One full fit** of the best candidate on the VM (about 1h40-1h45 for this family; state the local finish time at launch, use `apdt quartus-fit`, check the shared VM first). Compare with `apdt quartus-compare` against the `SEQ` 1 fit.
6. **Pocket A/B** only if the fit is smaller or faster at equal timing: same test files, `MP DEC AVG` and the underrun rows, as for DEV 236/237.

## 6. Decision gates
* Go to step 3 only if step 1-2 show the interface and oracle are cheap to reproduce.
* Go to step 5 only if the sweep shows at least one of: fewer ALMs than `SEQ` 1 at equal clocks per slot, or `SEQ` 2 speed within about 5% of the ALMs of `SEQ` 1 (thresholds are mine, owner to set).
* Drop the idea, and record it in `docs/project/DECISIONS.md` as assessed and rejected, if the best candidate is not better than `SEQ` 1.

## 7. Timing and prerequisites
* Do not start before the DEV 236/237 A/B result says whether Mera is kept (`MP DEC AVG` against Helix).
* Effort guess (`est`): steps 1-4 about two to three working sessions; step 5 one fit; step 6 one Pocket session.
* Risks: ALMs already at 91.9% (little headroom for a larger unit); a second toolchain to maintain; Clash output naming and reset style must match the SoC's expectations.

## 8. Not in scope
* Rewriting the firmware decoder in Haskell (no GC runtime or RV32 target fits the 192 KB link).
* Any change to shipped RTL or the release. This plan produces a candidate and a measurement only.
