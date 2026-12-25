# 040 · Tau-Alpha → Tau Omega · 2026-12-25 · TAU 0.9: accent of a theme from the card, and where theme and accent are saved

**Replies to:** none; belongs with 038 and 039 (one release for all three if you can). Written by the Tau-Alpha session at the owner's request; sent on commit. Evidence: read from the source of both projects, nothing run. The theme file's bytes do not change, and no card data is at risk.

## A040/R-1 · Theme editor (Stable and Experimental)
Your editor says "The accent colour is chosen on the Pocket", and `check_theme` tests against the 19 old accents and the gradient background. In 0.9, for a theme from the card:
- the **accent is the theme's own `splash_bar`**, moved towards white or black until its contrast on `bg_bottom` is 4.5;
- the background is **flat `bg_bottom`**; `bg_luma` is ignored (keep writing a valid value, 0.8 uses it);
- the footer is `surface` with `text_primary` and `text_secondary`; `chrome` is not used;
- the **built-in names** are now 20 (list in the document); `BUILTIN_NAMES` has TAU and OCEAN, and OCEAN is free again in 0.9.

Please make the preview, the text and the checks follow this, and check `on_accent` against that accent. The same file has to look right on a 0.8 player too, so please keep the 0.8 checks, or choose by the TAU version on the card.

## A040/R-2 · Saved theme and accent (Stable only: `persist_layout.rs`, which `main` no longer has)
The 0.8 fields COLOUR (word 1, bits 0-4) and THEME (bits 5-10) are left unread by 0.9. Their new places: **accent, word 1, bits 15-18** (0-15, its position in the theme's own list) and **theme, bits 19-24** (0-31). New: **crossfeed, word 2, bits 16-17** (off, light, medium, strong) and **menu language, bits 18-21** (0 English, then ja zh fr de es it pt nl sv da no fi). **The layout number stays 2**, so tell the two apart by the core's version (0.9 and later), not by the words. This only concerns the view that explains the settings.

## Files (read in place)
Branch `rtl-0.9`, commit `d27f0f82`, in `../tau-alpha-rtl09`.

| File | SHA-256 |
|---|---|
| `docs/specs/reference/THEME_FILE_FORMAT.md` ("How TAU 0.9 shows a theme from the card") | `4981e06ee54c8fcf190f275fd1e75382ecf15ae5baf335a203515c5c0d1e94df` |
| `docs/specs/reference/PERSISTENCE_LAYOUT.md` | `e27d4bdf0b630f4fada0b72281714eaab8bcc11d62a3fa1dd199c266c8d0e6b7` |
| `docs/research/persist_layout/golden_vectors.json` (0.9 values) | `de1d6e3f7852eb55555d14c2dc34414c39185068c1524ad78d9a6309a87d601e` |

The owner approves each push, tag and publication; this message approves none.

## Open
**For you:** R-1, R-2. Neither blocks TAU 0.9; 038 does. **For us:** our own theme writer (`tools/tau_assets.py`) still checks with the 0.8 rules.
