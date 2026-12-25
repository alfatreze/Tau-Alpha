# 043 · Tau-Alpha → Tau Omega · 2026-12-25 · One rule more for edits, and a second example

**Adds to 042.** Written by the Tau-Alpha session at the owner's request; sent on commit. No new request: it is part of A041/R-4.

- **A043/1 (rule):** fold waiting records in before an edit, also when the build id already matches. If `SOVF` has a record of a track that is in the library, that record is newer than the tables; moved in later, it would undo the user's edit. So run your move (A038/R-3) first, then edit. This is now in section 12.
- **A043/2 (example, MIT):** the Pocket Sync plugin has the same edits: `tau-alpha-pocket-sync`, commit `4a7d4e5`, `crates/tps-core/src/user_state/edit.rs` (the file) and `mine.rs` (the menus). It passes all thirteen steps of `steps.json`. Not released.
- **A043/3 (file):** `USER_STATE_FILE_SPEC.md` in `../tau-alpha-rtl09`, commit `168e74dc`, SHA-256 `e17494beb9e76c696f361bdb0975e869bfa542c0a1311fd280c0a90a96e9587a`; it replaces the hash in 042.
