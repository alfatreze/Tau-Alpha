# Talos v2 contract v0.2: oracle-side notes (ORACLE SIDE, not for the RTL author)

## STATUS
* Branch `worktree-agent-a5d3a15fa02e9e312` (fast-forwarded to main `0bc07e9c`), not pushed, not merged. Audit B-1182.
* Done: text-weights tool and test corrected (red then green).
* In progress: contract v0.2, conformance plan v0.2, this note, the redo note, audit entry.
* Gates: `sim/test_derive_text_weights.py` passes (21 checks); old arithmetic fails the C-CHAR-3 check (31,620 of 104,448 cases). V-CHAR differential on the shipped engine: 62 vectors, 18 IDENTICAL, 43 IMP-TEXT-DARK, 1 PARAM-Q2, 0 UNAPPROVED. Not yet run: doc links, model fast test, full `make test-host`.
