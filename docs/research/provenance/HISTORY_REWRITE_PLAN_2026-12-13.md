# Git history: verified mirror and the rewrite plan (prepared 2026-12-13, nothing rewritten, nothing pushed)

**Evidence label: HOST-ONLY (read-only measurements of this repository and of the public GitHub repository).** This is the last item of the break-away plan (`HARPMUDD_FULL_BREAK_PLAN_2026-12-12.md` section 4). It needs the owner's separate, explicit go-ahead; this note only prepares it.

## 1. The fresh verified mirror (done)
`~/Tau-Archive/repo-mirror-2026-12-13.git`, a bare `git clone --mirror` of this repository at local `main` (251 MB, outside the repository). `git fsck --full` is clean (two dangling objects, normal); every branch and tag ref is identical to the source (34 tags, same object ids). It includes the 63 local commits that are not on `origin/main` yet. The older mirror `~/Tau-Archive/harpmudd-2026-12-12/repo-mirror.git` is kept too. Neither is read by any build or test.

## 2. Facts that decide the options
- 4,178 commits: Abel Santos 3,533, **the previous author 618** (2026-08-01 to the fork point `7ef8f0fb`, 2026-09-07), **"Claude" `<noreply@anthropic.com>` 27** (rule 9 says commits are the owner's only; the owner wants past commits cleaned only with explicit approval, so this is the moment to ask).
- 34 tags: `v1.0.0` to `v1.6.0` are the previous author's upstream tags; the Tau releases are `v0.7.0`, `v0.7.1`, `v0.7.5` and the earlier ones. The GitHub repository has 9 releases, 2 forks, 8 stars.
- **`alfatreze/Tau-Alpha` is already not a fork on GitHub** (`gh repo view`: `isFork` false, no parent). The "detach the fork" step is therefore already done; rule 8's note about the upstream parent may be out of date and could be re-checked.
- `docs/project/AUDIT_TRAIL.md` cites commits in about 60 places, and release notes, handoffs and Tau Omega's mirror cite hashes.
- The tree no longer holds the previous author text (census 0, `LICENSE` Apache-2.0). The old text lives only in history, the archive and the two mirrors.

## 3. Options (as in the break plan, with the facts above)
- **H1, keep the history (still the recommendation).** MIT allows it, the lineage stays honest, every hash in the audit trail, releases and other projects stays valid. The tree is clean. What it does not do: remove the previous author's MIT code and notice from the old commits (they carry their own notice, which is the correct state for MIT code).
- **H2, rewrite with `git filter-repo`** dropping paths (the removed legacy files, the oracle, the Helix tree) and optionally mailmap-ing the 27 "Claude" commits to the owner. Every commit hash from the first touched commit onward changes: audit-trail commit references, release tags, handoff hashes and other repositories' references break; every clone and worktree must be recreated; force-push to `main` and the tags is required; the 9 GitHub releases keep their zips but point at moved tags. It only removes whole paths; kept files that descend from the previous author lines keep their old blame lineage.
- **H3, a new repository from a snapshot.** Clean start, no inherited history, loses blame, bisect and the audit chain's commit links; releases and the 8 stars and 2 forks do not move.

## 4. If the owner chooses H2: the procedure (a checklist, nothing run)
1. Push or park the 63 local commits first (a rewrite on top of unpushed work doubles the risk); take a second mirror right before.
2. Work only in a fresh clone of the mirror (`git clone --mirror` then `git filter-repo --analyze` into the scratch area). `git-filter-repo` is **not installed** (`brew install git-filter-repo`).
3. Path list from `docs/research/provenance-2026-11-25/removal.patch` and the archive's `tree.tar.gz` manifest (`legacy-harpmudd/`, `sim/oracle/`, `third_party/libhelix-mp3/`, the the previous author documents in `docs/archive/`, the old Inter font files); optional `--mailmap` for the 27 commits; `--tag-rename` not needed.
4. Gates on the rewritten clone before anything leaves the machine: `make test-host` EXIT 0 from a clean checkout; `git log --format=%an | sort | uniq -c` shows only the intended authors; `git grep` for the removed strings is empty at every release tag; the tree at `main` is byte-identical to today's (`git diff main-old main-new` empty for the kept paths).
5. Audit trail: a translation table old hash to new hash (from `.git/filter-repo/commit-map`) stored in `docs/project/`, and a one-line note at the top of `AUDIT_TRAIL.md` that hashes before the rewrite are in that table.
6. Publish: `git push --force-with-lease` to a **new, private** repository first, check it, then (owner) rename or replace `alfatreze/Tau-Alpha`; re-create the 9 releases or re-attach their assets; tell Tau Omega, Tau V and Gallery to re-pin hashes (their handoff mirror in `docs/interop/`).
7. Keep both mirrors for 180 days (the archive's `EXPIRES` rule).

## 5. What I need from the owner (nothing is blocked on it)
Pick H1, H2 or H3, and whether the 27 "Claude"-authored commits are to be re-attributed (only possible with H2 or H3). Until then nothing is touched; the mirror above is the safety net for any choice.
