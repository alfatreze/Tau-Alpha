# Themes and accent as one system (0.9 goal 9.8): draft spec

Status: **DRAFT, not built.** 2026-12-20. Scope: `RELEASE_0_9_SCOPE.md` section 3.8; today's design: `THEME_SPEC.md`, `THEME_FILE_FORMAT.md`. Defaults below are taken without owner input (D-R02 item 5) and adjusted in testing.

## 1. Behaviour
One **style** replaces today's three independent settings (theme, polarity, accent colour). A style is a theme file that defines both polarities (light and dark) and its **accent family**: a small set of accents (default 6) with derived roles (subdued, pressed, on-accent text, chart ramp). The listener picks a style, a polarity (Dark, Light, Auto if the host gives one) and one of that style's accents. The seek bar's subdued tone becomes a theme role instead of a computed blend (`np_blend565`). The settings page shows the style name, a polarity toggle and the accent swatches; the old "any of 19 Analogue colours" pick stays as an extra "Custom" accent per style (default: yes, because it exists today and removing it would be a loss; contrast is enforced).
**Migration:** the saved v0.8 words (`th_theme`, `th_pol`, `th_pal`) map to the nearest style plus the same polarity plus the same accent, so nobody's look changes on update; a host test runs the migration over every saved combination.

## 2. Design
- Theme file format v2 (a version byte; the reader still reads v1, which maps to a one-accent style). Roles stay append-only (`fw2/ui/theme.h`, 21 roles today); the new roles (subdued, pressed, on-accent, chart ramp) are appended.
- **Contrast is checked twice:** at export in Tau Omega and at load in firmware (`tc_accent` generalised): an accent below the minimum contrast against its background is darkened or lightened, never rejected. A host test sweeps every built-in style x polarity x accent for the minimum contrast ratio (default 4.5:1 for text roles, 3:1 for graphics).
- Built-in styles are regenerated from one source (`themes/*.json` through `tools/gen_themes.py`) so the firmware and Omega cannot drift; up to four more styles load from `tau-assets.bin` (`THEM`, `METR`).
- Persistence: the existing words (`SF_COLOUR/SF_THEME/SF_POLARITY/SF_FONT`, `fw2/ui/appearance.c`) are reused for the new meaning with a version bit; the stale line in `THEME_FILE_FORMAT.md` ("nothing is persisted") is fixed in the same change.
- **Design pass first** (Figma, the owner's design intent: how many styles, which accents): the spec's numbers are defaults until then. No RTL.

## 3. Omega (all operations)
Theme exporter v2 (Figma variables to RGB565 with both polarities and accents), the contrast report, a preview of a style on a Pocket-sized frame, install and remove of style files, backup before replacing `tau-assets.bin`. Cross-project task; the message to Omega is sent when the owner approves the spec.

## 4. Tests and gates
Host: the contrast sweep; the v1 to v2 reader test; the migration test from every saved v0.8 combination; the mapping from a style to roles for every polarity; mutants on the contrast and migration logic. Pocket proof: switch style, polarity and accent, power-cycle, screenshots (a screenshot stalls the SD ~4 s: pause before shooting). Audit entry with its evidence label.

## 5. Risks
Design churn; a migration that surprises a user (mitigated by the test); touches Omega's files (a cross-project dependency; `min_omega` follows).

## 6. Defaults taken
6 accents per style; keep the free 19-colour pick as "Custom"; contrast 4.5:1 text, 3:1 graphics; Auto polarity only if the host supplies it (else Dark/Light).

## 7. Theme set (owner direction 2026-12-23; proposal, not built)
Owner: each theme has its own number of accents; TAU (neutral) covers the main Pocket colours without near repeats; one low-contrast grey; about one theme per dominant colour; gold, silver and Supreme should be fun; check how colours affect the meters; the redesign may break the old saved colour mapping (this replaces the migration promise of section 1).
Data, rules and mocks: `tools/theme_set_mocks.py`, `img/theme_set_2026-12-23_1.png` to `_3.png`. 20 themes: from the 28 Analogue edition colours, the two Supreme ones and two inspired by the 1989 Game Boy screen (DMG, crisp; CLASSIC GB, olive and low contrast on purpose, with lower floors of its own; owner, 2026-12-23) (edition names from analogue.co and Wikipedia; no official hex values exist, the colours here are our own).
Rules the generator enforces per theme and mode (it exits 1 otherwise): text, footer text and accents at least 4.5:1; accents distinct from each other, from the text colour (except TAU's mono, YELLOW's black and CLASSIC GB), and readable on the surface colour and under their own on-accent text; active and inactive footer icons distinct; VU zones a lightness step apart; sung lyric line at least 1.6:1 against the dim lines; no two themes alike; GREY text at most 6.6:1. GREY (greys only) and CLASSIC GB (greens only) are monochrome, including zones and clip; they and SUPREME have some lower floors, listed in the script. Not checked: colour blindness, font edge weighting, album art.

Firmware work this needs (from the 2026-12-23 review; none built):
- Footer colour roles (background, text, dim, active): `TR_CHROME` is defined but never drawn today.
- Lyrics: the sung line in primary text with an accent marker (`meter_lyrics.c` draws it in the accent today).
- A dark window behind fixed colour maps (waterfall INFERNO/RAINBOW/ICE, VU STANDARD) on anything but black; Chladni EMBER/OCEAN already paint their own field.
- Per accent: on-accent, clip and footer-active colours; a variable, paired accent list per theme.
- Every other role (base, pill, error, faint, splash, full-screen seek) still needs a value per theme.
- The theme menu stops at 8 entries (`settings_view.c`); theme file format v2 (accents); a one-time conversion of the saved theme index; `gen_themes.py` and its test.
- Font edge weighting is one bit per mode (`theme.c`): dark text on accent rows or on a light footer in dark mode needs a look on the Pocket.
Decided by the owner, 2026-12-23 (D-R06): the free pick of 19 colours is dropped; the name SUPREME is kept (a common English word; no logo is used); YELLOW's first accent is a rich black in light mode (its dark pair stays yellow).

Sections 1, 2 and 6 above say the free 19-colour pick is kept as "Custom" and that saved settings keep their look: both are superseded by this section and D-R06.

## On-device theme editor (built, not yet run on a Pocket)

Settings > Appearance > MY THEMES. Up to eight user themes, each a copy of another theme, then edited: name, background, text, footer, footer text, accents (add, remove, reorder, up to 11) and the three meter colours, separately for dark and light.

- Picker: a 12 x 9 grid in OKLab (a grey row, then twelve hues at eight lightnesses). X opens REFINE: lightness down the rows, purest to grey across, L/R turn the hue.
- Colours are drawn exactly as picked. When one is hard to read the picker offers a readable version of the same hue (Y).
- Saved as section `UTHM` of `tau-user.bin` (version, count, then `tg_theme_t` records). Theme indices run built-in, user, card; deleting a user theme moves the indices after it.
- Code: `fw2/cores/thememaker_core.h`, `fw2/ui/themeedit_view.c`, `sim/test_p2_thememaker.py`.
