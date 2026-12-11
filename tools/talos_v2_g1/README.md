# Talos engine v2: the two cold G1 models and their comparison

Two behavioural models of the Talos engine, each written from the contract text alone by an independent author (2026-12-11), then fixed to contract v0.3 (D-T27). Imported together on purpose: where they agree, two independent readings agree (not proof, since two authors can misread alike); where they differ, the contract needs a sentence.

- `a/model/`, `b/model/`: `talos_v2_model.py`, its vector generator `gen_vectors.py`, and `test_model.py` (A 35 tests, B 32 tests with 1 skip; both read `docs/features/TALOS_ENGINE_V2_CONTRACT.md` for rule coverage). Both test files run in `make test-host`.
- `compare/`: drives both models with one neutral stimulus format: the two authors' vectors translated (`translate.py`), plus directed and seeded random streams (`gen_stimulus.py`, master seed 0x7A1C0) and the C-DBUF-4 row probe. `make talos-v2-g1-compare` (about 3 minutes) writes everything under `work/talos_v2_g1/` (gitignored) and ends with the cluster table. A clean state: the remaining differences are FREE races or contract-conforming traffic only.
- The older single model in `tools/talos_v2_model/` is the oracle side (v0.1, built from the old engines). Do not show it to an author who is meant to work cold.

The union of both authors' vectors (A 349, B 442 plus B's v0.3 vectors) runs through both models via `translate.py`; no model code was merged, so the cross-check stays independent. Evidence and history: `docs/features/TALOS_ENGINE_V2_V03_VECTOR_FOLLOWUPS_2026-12-11.md`, `docs/features/TALOS_ENGINE_V2_CONTRACT_V03_DRAFT.md`.
