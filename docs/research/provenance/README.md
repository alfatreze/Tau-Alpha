# Provenance census data (break-away plan step 7, D-T32)

`tools/provenance_census.py` counts the lines `git blame -w -M` still credits to the previous author and sorts them:

- **allowlisted** (`allowlist.json`): the file belongs to someone else (vendored code, Analogue's framework, agg23's modules, generated IP and data), the real author is named per path pattern.
- **template** (`template_line_hashes.json`): the line equals a line of Analogue's openFPGA core template (commit `da3a021b`, D-T35). Only hashes of normalised lines are stored, never the text.
- **trivial**: blank, punctuation-only or bare structure keyword lines (`end`, `);`, `endmodule`).
- **accepted** (`accepted_lines.json`): lines the owner accepted (D-T30 for `tau_talos.sv`; D-T36 and D-T37 are added when step 4 is merged). Per file, a multiset of line hashes.
- **remaining**: everything else; the number to bring to 0. `census_baseline.json` is a ratchet: `make test-host` fails if any file has more remaining lines than recorded.

Refresh after a rewrite: `python3 tools/provenance_census.py --update-baseline` (the number may only go down). To accept lines: `--accept PATH`, after the owner's decision is recorded in `docs/project/DECISIONS.md`. To see what is left in a file: `--list PATH`.
