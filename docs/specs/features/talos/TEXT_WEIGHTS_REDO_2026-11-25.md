# The text weight table, redone from first principles (2026-11-25, corrected 2026-11-26)

**Status:** the tables are derived and tested; **no RTL has changed**. They go into the Talos v2 contract (v0.2, rules C-CHAR-4 and C-CHAR-7) as data with the method (D-T20, D-T21, D-T23 Q2, D-T25 item 1). Tool: `tools/derive_text_weights.py` (new, MIT, written without reading any earlier fitting tool); test: `sim/test_derive_text_weights.py`. Audit B-1182 (correction).

## Correction (2026-11-26): the first version was wrong
**What was wrong.** The tool scored each candidate weight against a model of the engine that was not the engine. It expanded each RGB565 field to 8 bits by bit replication, mixed the 8-bit values, and truncated the result back to 565. The engine mixes the 5/6/5 field values themselves: `out = floor((fg * w + bg * (16 - w)) / 16)` per field, which is contract rule C-CHAR-3. The two arithmetics give different pixels in 31,620 of the 104,448 (field pair, weight) cases (30.3 %). So the "derived" dark table published on 2026-11-25 (`0 4 6 7 8 9 10 11 12 12 13 14 14 15 15 16`) was the best table for an arithmetic the engine does not have. Scored on the real arithmetic it is **worse** than the table the engine already uses (mean error 1.980 against 1.949), and D-T21's statement that it was better rested on this mistake. The error was found by the Talos v2 differential (B-1181: the engine's text output matches C-CHAR-3 exactly) and by the G1 model author (GAP-24).
**What changed.** `blend565` now calls `engine_mix565`, which is C-CHAR-3 on the fields. The test checks the tool's arithmetic against an independent implementation of C-CHAR-3 on every field pair and weight (the old tool fails that check in exactly the 31,620 cases; the corrected one passes). Confirmed on the oracle side: the 62 V-CHAR vectors run through the shipped engine show only the approved text-table difference (18 identical, 43 dark-table, 1 light-table parameter vector, 0 unapproved).

## What the table is
Each glyph pixel has a 4-bit coverage `c` (0..15). The engine turns it into a blend weight `w` (0..16) and mixes each colour field as above. Light text on a dark ground needs more weight than plain linear alpha, because a half-covered pixel emits half the foreground's light, and light adds linearly while the panel's encoding is not linear.

## How it is derived
For each `c` in 1..14, over the real theme palettes (36 weighted text-on-ground pairs from `themes/tau.json` and `themes/ocean.json` per polarity), pick the integer `w` that minimises the weighted sum of squared CIE L* differences between the physically ideal pixel (linear-light mix at `a = c/15`, encoded to 8-bit sRGB) and the engine's pixel (C-CHAR-3 on the fields, shown as the panel shows it: each field bit-replicated to 8 bits). Ends are exact (`w(0) = 0`, `w(15) = 16`) and the table is then made non-decreasing.

**Error metric** (used for every figure below): for each interior coverage `c` (1..14) and each pair, `e = |L*(engine pixel) - L*(ideal pixel)|`. Mean = the pair-weighted mean of `e` over all `(c, pair)`, every interior `c` counting equally; worst = the largest `e`. All figures are on the engine's real arithmetic.

## Result
| table | c = 0..15 | mean / worst \|dL*\| |
|---|---|---|
| **dark, v0.2 (refit)** | **0 4 6 7 8 9 10 11 12 13 13 14 15 15 16 16** | **1.898 / 6.45** |
| dark, in the shipped engine | 0 4 6 7 8 10 10 11 12 13 13 14 15 15 16 16 | 1.949 / 6.45 |
| dark, 2026-11-25 (withdrawn) | 0 4 6 7 8 9 10 11 12 12 13 14 14 15 15 16 | 1.980 / 6.45 |
| dark, linear alpha | 0 1 2 3 4 5 6 7 9 10 11 12 13 14 15 16 | 13.076 / 34.40 |
| **light, v0.2 (refit)** | **0 0 1 2 2 3 4 4 5 6 7 8 9 11 13 16** | **2.182 / 6.35** |
| light, in the shipped engine (B-316 fit) | 0 1 1 2 3 3 4 5 6 7 8 9 10 12 13 16 | 2.958 / 10.45 |
| light, 2026-11-25 (withdrawn alternative) | 0 1 1 2 3 3 4 5 5 6 7 8 9 11 13 16 | 2.334 / 6.35 |
| light, linear alpha | 0 1 2 3 4 5 6 7 9 10 11 12 13 14 15 16 | 11.177 / 25.86 |

`python3 tools/derive_text_weights.py --all` (and `--polarity light --all`) prints these rows. Reading:
* **Dark:** the refit differs from the shipped table at **one** level only (c = 5, one step lower) and improves the mean by 2.6 %; the worst case is unchanged. The change to the screens is therefore much smaller than the 2026-11-25 note said (four levels).
* **Light:** the refit differs from the shipped table at nine levels (c = 1, 4, 7, 8, 9, 10, 11, 12, 13, one step lower each), improves the mean by 26 % and the worst case from 10.45 to 6.35. D-T23 Q2 takes the derived light table in the same release as the dark one; because the corrected values differ from the alternative the owner saw, they are listed for the owner's confirmation (contract item O3).

## What Tau Reader's text work gave
Read-only. Reader has no weight table: it blends in firmware with a plain linear alpha (coverage expanded 4 to 8 bit) when it fills its glyph cache, and its glyph blitter draws opaque pre-coloured RGB565. Its linear blend is the measurable argument for a fitted table (about 13 mean error against 1.9). Reader's code is Apache-2.0 and nothing was copied.

## Shipping it
* The Talos v2 contract states the weights as data with this method; the clean-room author receives the numbers and the method, not old text.
* Applied to Tau Alpha and Gallery in the same release (D-T21), Gallery's text goldens recaptured together. Tau V and Reader do not use the engine's text path.
* A Pocket text check is needed when it reaches RTL; nothing is fitted now. The preview picture of 2026-11-25 (`img/text_weights_dark_preview_2026-11-25.png`) was rendered with the wrong arithmetic; rerun `--preview` before using a picture.
