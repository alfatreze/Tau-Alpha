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
