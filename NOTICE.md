# Tau provenance and third-party notices

Tau is a derivative work based on
[HarpMudd MP3 Player](https://github.com/harpmudd/HarpMudd.mp3player) v1.4.0.
Development began from upstream commit
`7ef8f0fb84abd4ae5a6a187805fd910351ae57dc`.

The repository preserves the complete upstream Git history. HarpMudd's original
copyright notice remains in `LICENSE`, alongside the notice for Tau's later
modifications. The MIT license applies to HarpMudd's MIT-licensed original work
and to Tau's own MIT-licensed additions; it does not replace licenses attached
to third-party components.

## Original project

- Project: HarpMudd MP3 Player for Analogue Pocket
- Author: HarpMudd
- Source: <https://github.com/harpmudd/HarpMudd.mp3player>
- Tau baseline: v1.4.0 / commit `7ef8f0fb84abd4ae5a6a187805fd910351ae57dc`
- License: MIT, preserved in `LICENSE`

## Tau

- Project direction, identity, artwork, packaging, documentation, and
  modifications after the baseline: alfatreze
- Source: <https://github.com/alfatreze/Tau-Alpha>
- License for Tau-authored code and documentation: MIT

## Components with separate terms

- The Helix MP3 decoder (RealNetworks, RPSL 1.0) is no longer part of this repository: it was removed on 2026-12-12 (decision D-T32), and with it the RPSL and RCSL
  licence texts and Tau's macro-gated modifications to it. It stays in git history (the old commits keep their own notices) and in the maintainer's archive. The hardware
  window unit's coefficient table (`src/fpga/core/tau_mp3_poly_rom.svh`) has not depended on Helix's data since B-1168: it is derived from the MPEG-1 synthesis window
  (`tools/mp3_window_derive.py`, data extracted from minimp3). Its two header comment lines still name Helix and are replaced when `src/fpga` is next edited. See `docs/ATTRIBUTIONS.md`.
- minimp3 (lieff, CC0 1.0 Universal): the MP3 decoder's front end (`fw2/decode/mp3v2/front_a.c`, `front_b.c`, `front_c.c`, the table data in `tables.h`) is derived from lieff/minimp3, commit
  `48e3a085f0e1a99446b34614e1e7f17f09dc2e82`, converted to fixed point. The pristine copy and its licence are in `third_party/minimp3/`. Credited as a courtesy; the dedication places no condition on use.
- VexRiscv (`src/fpga/rtl/VexRiscv_Full.v`, SpinalHDL-generated): MIT, Copyright (c) 2016
  Spinal HDL contributors (Charles Papon and contributors); the licence text is
  `third_party/vexriscv/LICENSE`.
- agg23's `data_loader.sv`, `sound_i2s.v`, `sync_fifo.v` (`src/fpga/core/`): MIT, Copyright (c)
  2022 Adam Gastineau; the licence text is `third_party/agg23/LICENSE-analogue-pocket-utils`.
- picojpeg: public domain per its file header (Rich Geldreich, with changes from Chris Phoenix).
- Space Grotesk (`third_party/font/SpaceGrotesk-*.ttf`): SIL Open Font License 1.1, Copyright 2020
  The Space Grotesk Project Authors, retained at `third_party/font/OFL-SpaceGrotesk.txt`.
- Tamzen 8x16 (fork of Tamsyn): Copyright 2011 Suraj N. Kurapati and 2010 Scott Fial, own
  permissive licence text retained at `third_party/font/LICENSE-Tamzen`.
- Quartus-generated IP (`mf_*` files, PLLs, data-table RAMs): Intel licence terms in the file
  headers.
- `src/fpga/core/core_top.v`, `core_bridge_cmd.v` and `src/fpga/core/core_constraints.sdc` descend from
  Analogue's openFPGA core template and from the HarpMudd core scaffold (HarpMudd.mpatrol,
  whose own LICENSE states GPL-2.0-or-later; see `docs/research/ATTRIBUTION_OPEN_QUESTIONS_2026-11-25.md`).
- Inter font and the generated font ROM derived from it: SIL Open Font License
  1.1, retained at `third_party/font/OFL.txt`.
- Analogue Pocket Framework files: their embedded Analogue APF license notices
  and Pocket EULA terms remain controlling for those files.
- Other vendored components retain their file-level MIT, ISC, or public-domain
  notices as listed in `docs/ATTRIBUTIONS.md` and `docs/research/ATTRIBUTION_AUDIT_2026-11-25.md`.

No endorsement by HarpMudd, RealNetworks, Rasmus Andersson, Analogue, or other
upstream contributors is implied.
