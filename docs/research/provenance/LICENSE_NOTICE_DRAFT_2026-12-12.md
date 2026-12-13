# Draft: `LICENSE` and `NOTICE.md` after the break-away (plan step 9)

**Status: DRAFT for the owner to read. Nothing in `LICENSE`, `NOTICE.md`, `README.md` or any file header has been changed.** This is not legal advice; the wording of a copyright notice is the owner's decision (D-L02 already fixed the choices: Apache-2.0 for everything, holder **alfatreze**, third-party files keep their own licences).

Source of the licence text: `docs/research/drafts/LICENSE-Apache-2.0.draft.txt`, fetched verbatim from <https://www.apache.org/licenses/LICENSE-2.0.txt> on 2026-12-12 (202 lines). It would become `LICENSE` unchanged: Apache-2.0 keeps the holder's name out of the licence text itself (the "Appendix" boilerplate is a template for file headers, not part of the terms).

## 1. What the break-away changes about the facts

- The the previous author-attributed text in the tree is now small: the 183 Talos lines accepted in D-T30, a few interface declarations (ports, register addresses, key bits; counted but judged to be facts of the hardware interface), the APF-derived files (Analogue's, not the previous author's) and the vendored third-party files that the previous author's commits first added (VexRiscv, agg23, picojpeg; their authors are others). Steps 4 (SoC and `core_top.v`) and 7 (census tool) are still to do, so this is not final.
- Until the git history is rewritten (the last step, separate go-ahead) the history still carries the previous author's work and the previous author's MIT notice with it; published releases up to v0.7.5 stay MIT.
- Because Apache-2.0 section 4 needs a copy of the licence and the NOTICE attributions to travel with every redistributed copy, the first Apache release must also put `LICENSE` and `NOTICE.md` into the release zips (audit item F1 found none on 2026-11-25; not re-checked since).

## 2. Draft `NOTICE.md`, variant A (conservative, recommended while any derived line remains)

```text
Tau
Copyright 2026 alfatreze

Licensed under the Apache License, Version 2.0 (see LICENSE).

Tau began as a fork of the the previous author MP3 Player for Analogue Pocket
(https://github.com/harpmudd/the previous author.mp3player, MIT licence, Copyright (c) 2026
the previous author; fork point commit 7ef8f0fb84abd4ae5a6a187805fd910351ae57dc). Its code was replaced
during 2026-12 (docs/research/provenance/HARPMUDD_FULL_BREAK_PLAN_2026-12-12.md); the few remaining
portions that follow it keep the previous author's MIT notice, which is retained at
third_party/harpmudd/LICENSE-MIT.

This product includes third-party components under their own licences; those licences are
not changed by the Apache-2.0 licence of the rest:
  - VexRiscv (src/fpga/rtl/VexRiscv_Full.v): MIT, Copyright (c) 2016 Spinal HDL contributors
    (third_party/vexriscv/LICENSE)
  - agg23 analogue-pocket-utils files (data_loader.sv, sound_i2s.v, sync_fifo.v): MIT,
    Copyright (c) 2022 Adam Gastineau (third_party/agg23/LICENSE-analogue-pocket-utils)
  - minimp3 (lieff): CC0 1.0, the front end of the Mera decoder is derived from it
    (third_party/minimp3/)
  - picojpeg: public domain (Rich Geldreich, with changes from Chris Phoenix)
  - Space Grotesk: SIL Open Font License 1.1 (third_party/font/OFL-SpaceGrotesk.txt)
  - Tamzen 8x16 (fork of Tamsyn): own permissive licence (third_party/font/LICENSE-Tamzen)
  - Analogue Pocket Framework (APF) files and the openFPGA core template: Analogue's own
    notices embedded in each file (src/fpga/apf/, core_bridge_cmd.v)
  - Quartus-generated IP (PLLs, data-table RAMs): Intel licence terms in the file headers
```

## 3. Draft `NOTICE.md`, variant B (clean, only once nothing derived from the previous author remains)

Same as A, without the paragraph about the previous author and without `third_party/harpmudd/`. This is accurate only if the owner is satisfied that the census (step 7, with the allowlist of accepted lines) shows nothing that still "follows" the previous author's text, **and** the history rewrite is done; before that, variant A is the safer statement. Whether the 183 accepted lines and the declaration lines need the the previous author notice is a legal judgement the owner (or a lawyer) makes; D-T30 accepted them as sufficiently Tau's own, which supports B, A costs nothing.

## 4. Draft `README.md` licence sentence

```text
Tau is licensed under the Apache License 2.0 (LICENSE; attributions in NOTICE.md). Everything under
third_party/ and the files named in NOTICE.md keep their own licences, and the Apache licence here
relicenses none of them. Releases up to v0.7.5 were published under the MIT licence and stay so.
```

## 5. Draft file header (from `RELICENSING_HEADER_POLICY_2026-11-25.md`, short form)

```text
// Copyright 2026 alfatreze
// SPDX-License-Identifier: Apache-2.0
```

## 6. Order of work when the owner says go

1. Owner picks A or B (A until step 7 and the history rewrite are done).
2. Add `third_party/harpmudd/LICENSE-MIT` (variant A), replace `LICENSE` and `NOTICE.md`, change the `README.md` licence paragraph, update `docs/legal/ATTRIBUTIONS.md`.
3. Add the SPDX headers with the header checker of the relicensing plan; put `LICENSE` and `NOTICE.md` into the release zips (`tools/make_release.py`, audit F1) and extend `release/SHA256SUMS.txt` checks.
4. Decision D-L03 records the switch date; one audit entry; the next release is the first Apache-2.0 release.

## 7. Open items the owner may want to settle first

- Audit item A8 (a GPL-3.0 repository behind agg23's `data_loader.sv`) stays open for the Apache review (D-T31).
- Whether the "Tau began as a fork of ..." sentence should stay in variant A after the history rewrite (it would then no longer be visible in the repository's own history).
