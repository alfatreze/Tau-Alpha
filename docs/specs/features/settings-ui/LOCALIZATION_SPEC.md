# Localization (0.9 goal 9.6): draft spec

Status: **DRAFT, not built.** 2026-12-20 (revised the same day: Japanese and Chinese added). Scope: `RELEASE_0_9_SCOPE.md` section 3.6. Defaults below are taken without owner input (D-R02 item 5) and adjusted in testing. Phase D, after the themes rework (layout first, strings after).

## 1. Scope line (revised 2026-12-20: Japanese and Chinese added by the owner, D-R03)
- **Stage 1, Latin-1 languages:** English (source), French, German, Spanish, Italian, Portuguese, Dutch, Swedish, Danish, Norwegian, Finnish. These fit today's font (191 glyphs, 0x20-0x7E and 0xA0-0xFF).
- **Stage 2, Japanese and Chinese (owner request):** the UI in Japanese, Simplified Chinese and, if the glyph budget allows, Traditional Chinese. **These do not fit today's font memory and need a hardware decision, see section 1a.** Cyrillic, Greek, Korean and right-to-left scripts stay out of 0.9.
- Tag text (track titles, artists) stays as Omega folds it unless the owner also wants native CJK tags (a separate, much larger job: section 1a, item 4).

## 1a. CJK: what the font and the device allow (findings from the source, nothing built)
1. **Glyph storage.** A glyph is a 16 x 16 cell of 4-bit coverage = 128 bytes = 32 words; 191 Latin glyphs fill about 24 M10K (`FONT_SPEC.md` section 3.1). The device (5CEBA4F23C8) has 308 M10K and the sleep fit already uses 284 (about 92%). **A CJK UI font in on-chip memory is not possible**: about 300 glyphs (kana plus the few hundred kanji or hanzi a UI needs) would take about 38 more blocks, 1,000 glyphs about 125. Even a small set does not fit next to the rest of the design.
2. **Rejected before:** drawing glyph rows straight from PSRAM or SDRAM in the engine's hot loop (`FONT_SPEC.md`, option C: arbitration and timing risk, B-109, B-150). It is the cleanest answer for large glyph sets, so it must be re-evaluated, not assumed away.
3. **Candidate paths, to be chosen after a feasibility step:**
   - **P1: glyph cache in the off-screen stash plus blits.** The CPU renders the CJK glyphs a screen needs (from a font file in PSRAM, 1-bit or 4-bit) into the shared off-screen stash (rows 360 and below, where the album-art plane already lives) and the engine copies them with its existing blit ops. No new RTL if the blit can use the stash as a source for a coloured mask (to verify: today's blits copy pixels, so colour per use needs either one cache per text colour or a tinted blit; a tinted blit is a small RTL change). Cost: CPU time and stash rows (the stash map in `fw2/gfx/gfx.h` lists which rows are taken).
   - **P2: the engine fetches rows from PSRAM** (option C re-opened), with a small row cache; one new bus client; a fit pair and timing risk.
   - **P3: a subset font in the existing RAM, swapped per screen** by the CPU (the font RAM is CPU-writable). Only about 190 glyphs at a time, so a screen of mixed kana and kanji does not fit; works for short fixed UI strings only. Weakest option.
   Recommendation: **a feasibility step first** (a measured prototype of P1: one screen of Japanese text drawn from a PSRAM font through the stash and blits; time per glyph, stash rows used, CPU load while music streams), then choose. Estimated effort of any path is large; it is the biggest single item of the localization goal.
4. **Native CJK in tags and file names** (not only UI): the library names pass through Omega's Latin-1 folding today; showing real Japanese titles needs the same glyph path plus UTF-8 sorting and a font that covers the whole of what a library holds (thousands of kanji). Out of this spec: a UI-only CJK language is stage 2; CJK tags would be stage 3 and a separate owner decision.
5. **Font source (owner, D-R04, 2026-12-20: Noto Sans CJK for now; mocks in `img/localization_jp_mocks_2026-12-20.png`) and licence (rule 7: no copyleft code, and fonts have licences too).** Noto Sans CJK is SIL OFL 1.1: embedding and subsetting are allowed, but the licence text must ship and the provenance entry is still to be written; the rest of this item lists the alternatives that were considered. A 16-pixel bitmap CJK font is needed (readable at 16 x 16): candidates are GNU Unifont (dual licensed; its OFL option is usable), Misaki (8 x 8 kana, free) and Shinonome-type bitmap fonts, or a rendering of an OFL outline font (Noto Sans CJK: OFL) at 16 px with hinting. Each candidate's licence and the provenance entry (`docs/legal/PROVENANCE.md`) must be checked before use; **no font is chosen or copied by this spec.**
6. **Text layout:** CJK glyphs are full-width (16 px advance) and wrap anywhere; line breaking rules (no break before a closing mark) are a small table; the UI strings are shorter in CJK than in English, which helps the row budget. Japanese needs the kana and a few hundred kanji for a UI; Simplified and Traditional Chinese share some hanzi but differ in many, so each is its own font subset.

## 1b. Research result (2026-12-20, a subagent's shallow web search; sizes marked ~ are estimates, licences NOT verified by us)
Ranked options after the research, all without new block RAM:
1. **Host-built glyph pack plus CPU raster into the stash (refines P1).** The sync tool (Omega or the plugin) subsets Noto Sans CJK per language to the UI strings plus every character in the library's tags, rasterizes at 16 x 16 and writes a pack on the card; the firmware keeps an LRU of expanded glyphs in SDRAM, rasterizes missing ones into the off-screen stash and the engine blits them. ~600 to 900 UI glyphs; a whole library of ~3,000 distinct characters is ~100 to 400 KB depending on storage format. This path would also give native CJK in tags (stage 3) for free, because the pack is built from the library.
2. **Store 1-bit or 2-bit glyphs, expand to 4-bit when filling the stash** (32 B per glyph at 1 bit: ~4x smaller than 4-bit). Noto has little bitmap hinting, so 1-bit at 12 to 14 px gets uneven strokes; 16 px is the safe size (mock B vs A).
3. **Reuse the lv_font_conv compact format** (per-glyph cmap, 1-4 bpp, optional compression; the tool is MIT, so a writer can be modelled on it under rule 7): ~40-60% of raw.
4. **Hybrid:** kana plus digits in the existing font RAM (about 170 kana fit), kanji through the stash; cuts stash traffic. A font-RAM reload at runtime may hiccup.
5. **A bitmap-native font instead of downscaled Noto** for the UI pack: Ark Pixel (10/12/16 px, SC/TC/JP, OFL 1.1) is the permissive candidate; GNU Unifont and WenQuanYi are copyleft-family and are avoided (rule 7); Misaki is 8 x 8 only; Shinonome's licence is unconfirmed.
6. **Engine fetch from SDRAM (P2):** large RTL change, high fit risk, no visible gain once the CPU stash path works. Not recommended.
Minimum sizes quoted by the research: 16 px for reliable kanji, 12 to 14 px only for common kanji; Traditional Chinese needs 16 px. Other facts: no shaping for JP and ZH; full-width punctuation and kinsoku line breaking are needed; Japanese, Simplified and Traditional need their own Noto region subsets. **Recommendation (the subagent's, ours to confirm after the prototype):** path 1 with 1-bit or 2-bit storage, no RTL; a feasibility prototype first; evaluate Ark Pixel as the UI-pack alternative.

## 1c. Measured pack sizes (host, 2026-12-20, `tools/tau_glyphpack.py`, B-1407)
Glyphs rendered from Noto Sans CJK at 16 x 16 and packed with the 20-byte-per-pack header and an 8-byte table entry per glyph (40, 72 and 136 bytes per glyph at 1, 2 and 4 bits). zlib is a stand-in for the compression a firmware reader would use (an RLE or LZ variant would land nearby; not measured).

| Set | Glyphs | 1 bit | 2 bits | 4 bits |
|---|---|---|---|---|
| The strings of the Japanese mocks (library, Now Playing, Settings) | 183 | 7.3 KB (zlib 2.8) | 13.2 KB (4.5) | 24.9 KB (7.7) |
| All kana plus about 4,500 kanji (JIS level 1 and part of level 2) | 4,551 | 182 KB (81) | 328 KB (149) | 619 KB (272) |

Reading: a full Japanese UI (a few hundred glyphs) is **tens of kilobytes**; a pack for every character a large Japanese library could use is **under 200 KB at 1 bit** (about 80 KB compressed). The pack is data in PSRAM or on the card, so it costs no block RAM. Not measured: the time to draw a glyph from the pack into the stash, the CPU load while music streams, and how 1-bit Noto looks at 16 px on the real engine (the mocks suggest crisp but slightly uneven strokes).

## 2. Design
1. **String ids:** every UI string becomes an id into a table. A generated header (`tools/gen_strings.py` from a master `strings/en.tsv`) keeps English in the firmware as the fallback, so a missing translation shows English, never nothing.
2. **Language files:** a `LANG` section in `tau-assets.bin` (the `THEM`/`METR` style: header, count, offset table, strings), loaded into PSRAM when selected in Settings. One selected language at a time; the choice persists in a settings word.
3. **Layout:** a text width helper, truncation with an ellipsis, optional two-line rows where there is room. A **pseudo-locale test build** (accented letters, 40% longer text) finds every overflow before a human translator does; the host test renders every view with it and flags text wider than its box.
4. **Numbers, time and sorting:** decimal and date formats per language where they differ (small table); sort order follows the folded keys Omega already writes.
5. **Help and About** pages are long text: they go through the same table, with a per-language word-wrap pass (the font has no wrap today: added as a helper).
Estimated several hundred strings today (`menupages_core.h`, `about_core.h`, `help_core.h`, the views); the exact count is measured by the extraction script (*unknown*).

## 3. Work
Extraction (mechanical but large), the generator, the loader and selector, the overflow tooling and pseudo-locale, translations (the owner or contributors; a translation file is plain TSV so contributors need no code), Omega distribution (installs `LANG` into `tau-assets.bin`, backup first, all operations in Omega: choose, update, remove languages).

## 4. Tests and gates
Host: an id-completeness test (every id has an English string; no unused ids), a placeholder test (`%d`, `%s` count equals English in every language), the pseudo-locale overflow test, the loader against a damaged file (CRC), mutants. Pocket proof: switch language, power-cycle, screenshots of the longest views. Heap: the table lives in PSRAM; the code is cold (heap margin, scope constraint 3: to measure).

## 5. Risks
The extraction touches every view (merge conflicts with parallel work: do it in a quiet window); long German and Finnish words overflow rows; translators need context (each id carries a comment line).

## 6. Defaults taken
Stage 1 languages as listed; contributors translate TSV files; English fallback; a language file distributed through Omega. Japanese and Chinese are stage 2 and start with the feasibility step of section 1a; the release gate for 0.9 is: stage 1 shipped, stage 2 shipped only if the feasibility step passes and the fit closes (the owner decides at that point whether 0.9 waits for it).
