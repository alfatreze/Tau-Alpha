# Replacing only the HarpMudd-attributed lines of the Talos engine (plan, 2026-12-11)

**STATUS 2026-12-11 (evening): DONE in simulation.** All nine units are replaced (U2 B-1250, U6 B-1251, U4 B-1252, U5 B-1253, U3 B-1254, U1 B-1255, U7 to U9 B-1256), the D-T28 tables are applied (B-1257). Remaining from the gates below: the fits (batching was not needed: one fit of the final tree, the unit commits allow a bisect) and the owner's Pocket smoke test. Order actually used: U2, U6, U4, U5, U3, U1, U7+U8+U9 together. For U7 and U8 the authors iterated on a probe that printed only compiler errors and the first three behaviour differences (honour-based separation, no original text opened).

Owner decision (2026-12-11, in session): replace only what is HarpMudd's, keep the owner's own code, and review the owner's earlier work for integration and optimization while doing it. This supersedes, for `tau_talos.sv`, the full clean-room rewrite of D-T20 item 3 / D-T21 (the contract, G1 model and vectors built for that stay: they are the behaviour spec and the regression check for the units below). Not applied yet; nothing in the engine has changed.

## Facts (read-only measurement, 2026-12-11)
Method: `git blame -w -M -C -C` on the current file, HarpMudd as attributed author. A **lower bound** (a line the owner edited later counts as the owner's). `tau_talos.sv`: 1,850 lines, 564 HarpMudd-attributed (30 %), **of which about 360 are code and about 204 are comments or blank lines** (the same 360 as the older manifest `harpmudd_manifest.csv`). The runs are interleaved with the owner's lines (102 exact runs, 53 regions with a 6-line gap). Other files: `docs/research/` scratch table `work/reviews/harpmudd_regions.md` (tau_soc.v 26 %, core_game.vh 35 %, pcm_fifo.v 72 %, tgt_cmd.v 93 %, core_top.v 96 %, constraints 28 %).

## Units of `tau_talos.sv` (original line numbers; map in `tools/talos_harpmudd_units.json`)
| Unit | What | HarpMudd lines | of which code |
|---|---|---|---|
| U1 | port list and header | 99 | 31 |
| U2 | scale and extent tables | 30 | 20 |
| U3 | command queue, status, counters | 56 | 39 |
| U4 | font memory, ROM wiring, glyph array | 33 | 8 |
| U5 | fill line buffer and misc state | 38 | 24 |
| U6 | 4 bpp coverage sampling and gamma | 58 | 27 |
| U7 | dispatch guards and the `astate` machine | 171 | 145 |
| U8 | copy, blend, glyph fetch, compose datapath | 76 | 64 |
| U9 | module end | 3 | 2 |

## Method
1. **Separation.** `tools/blank_author_lines.py FILE --author HarpMudd --units tools/talos_harpmudd_units.json -o OUT` writes the file with each HarpMudd run replaced by one marker (with its unit name). The replacement author gets only that view, the behavioural contract v0.2 and the G1 vectors; never HarpMudd's text. Residual: blame is a lower bound, so owner-attributed lines can still carry HarpMudd structure; this is recorded, not claimed away.
2. **Replace unit by unit**, smallest and least coupled first (U2, U6, U3, U4, U5, U1, U8, U7, U9); one unit per commit.
3. **Gates per unit** (host, in order): the unit's G1 vectors; `tb_tau_gfx_diff` against the frozen oracle; `make test-host`; then fits in batches (rule 3: say duration and finish time; `apdt`), then a Pocket smoke on a DEV core by the owner.
4. **Review in parallel** (owner request): the integration and optimization review of the engine (`work/reviews/talos_integration_review_2026-12-11.md`, read-only) feeds each unit: findings inside a unit's lines are fixed by its replacement.
5. After the engine: the same method for `tau_soc.v`, `core_game.vh`, `pcm_fifo.v`, `tgt_cmd.v`, `core_top.v`, the constraints (the last three are mostly HarpMudd's and are plain rewrites).

## Not decided here
Whether the changed units get the Gallery features and the six improvements of D-T24 in the same pass (the contract's capability bits, D-T26 O1 to O3 are approved) or after; the order of the other files; legal questions (none drawn).
