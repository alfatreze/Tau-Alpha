# Localization (0.9 goal 9.6): draft spec

Status: **DRAFT, not built.** 2026-12-20. Scope: `RELEASE_0_9_SCOPE.md` section 3.6. Defaults below are taken without owner input (D-R02 item 5) and adjusted in testing. Phase D, after the themes rework (layout first, strings after).

## 1. Scope line (default)
**Latin-1 languages only** for 0.9: English (source), French, German, Spanish, Italian, Portuguese, Dutch, Swedish, Danish, Norwegian, Finnish (accents within 0x20-0x7E and 0xA0-0xFF; some Nordic and Finnish letters are in Latin-1). Cyrillic, Greek, CJK and right-to-left scripts are **out**: the on-chip font memory (about 24 M10K for 191 glyphs) cannot hold them and a PSRAM glyph fetch was rejected for timing (`FONT_SPEC.md:25`); a separate decision for 0.10. Tag text stays as Omega folds it.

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
The language list above; contributors translate TSV files; English fallback; a language file distributed through Omega.
