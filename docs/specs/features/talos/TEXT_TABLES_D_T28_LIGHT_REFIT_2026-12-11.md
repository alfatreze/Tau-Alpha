# Text weight tables after D-T28: the light-table refit, two metrics (2026-12-11)

D-T28 (owner, 2026-12-11) accepted the contract's derived tables and they are in the engine (B-1257). This note answers the owner's request to refit the light table against the shipped themes. Nothing in the engine was changed by it: a fit is running on the D-T28 tables (job `fit-1797010588-wr-b1257-s1`), so a table change would restart it.

## What the tables do
They map a glyph pixel's 4-bit coverage (0..15) to a blend weight (0..16 of 16) between text and ground colour (C-CHAR-3). They only change text drawn from anti-aliased atlases. Tamzen, the default font, is a bitmap font with coverage 0 and 15 only, so it is **pixel-identical** with either table. Space Grotesk SemiBold: 237 pixels differ on a dark ground (coverage 5 only), 3,030 on a light ground (slightly lighter, thinner edges). Picture: `docs/specs/features/font_preview/text_tables_old_new.png` (made by `tools/text_tables_preview.py`, Tau theme colours, 3x zoom, old above new).

## Result of the refit: two tools, two metrics, two answers
| Light table | Contract metric (`tools/derive_text_weights.py`: CIE L* error, 36 weighted text-on-ground pairs of `tau.json` and `ocean.json`) | Theme metric (`tools/gen_themes.py`: linear-light error in RGB565 values, luma weighted, all 12 accents over the ground ramps, both themes) |
|---|---|---|
| OLD `0 1 1 2 3 3 4 5 6 7 8 9 10 12 13 16` | mean 2.96, worst 10.45 | RMS 0.0229 (Tau), 0.0226 (Ocean) |
| NEW (D-T28) `0 0 1 2 2 3 4 4 5 6 7 8 9 11 13 16` | **mean 2.18, worst 6.35** | RMS 0.0323 (Tau), 0.0325 (Ocean): about 40 % worse |
| plain linear weights | mean 11.18, worst 25.86 | 0.056 (light) |

* **Refitting with the contract's own tool on the current theme files gives exactly the D-T28 table** (it is the tool's output), so by that metric the table is already refitted.
* **The theme metric's own best light table is the OLD one** (`gen_themes.py` prints it). It also counts the coloured accent text on the light ramps, which the contract's 36 pairs (primary and secondary text on the grounds) do not.
* Dark: the new table is slightly better on both metrics (theme RMS 0.0185 / 0.0174 against 0.0192 / 0.0182; contract metric mean 1.90).

So the light table trades neutral text (better with the new table) against coloured accent text on light grounds (better with the old). That is a visual judgement; the Pocket look at light-ground Space Grotesk text decides it.

## Options (owner)
1. **Keep D-T28 as built** (recommended until the Pocket look; no change, the fit stays valid).
2. **Go back to the old light table** (dark stays new): one RTL line set, one more fit.
3. **A third table fitted on both pair sets** (neutral and accent text together, one objective). It needs a small tool change (`derive_text_weights.py` would take the accent pairs), the oracle copy and the same tool tables updated again, and a fit.
