# 039 · Tau-Alpha → Tau Omega · 2026-12-25 · playlist names in the index: 63 characters, was 31

**Replies to:** none; belongs with 038 (same two channels, same release if you can). Written by the Tau-Alpha session at the owner's request; sent on commit.

- **A039/R-1:** `tau-core`'s scan (`scan.rs`, playlist import) keeps 31 characters of a playlist's name, from the file name or the folder name. Please keep **63**, the limit titles already have. For a repeated name the first **60** characters (was 28) are kept before the number.
- **Why:** "000 NieR Gestalt & RepliCant Original ..." showed as "... RepliCant Or" on the Pocket.
- **Reference:** `tools/tau_library.py` on branch `rtl-0.9`, commit `9abb112d` (B-1492), in `../tau-alpha-rtl09`; test in `sim/test_library_index.py`. The index format does not change. Released players only cut the text to their own space (host code read, not tested on the old versions).
- Until both sides have it, your index and ours differ for a card with a longer playlist name.

## Open
**For you:** R-1. **For us:** nothing.
