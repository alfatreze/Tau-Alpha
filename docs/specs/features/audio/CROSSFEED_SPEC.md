# Headphone crossfeed (0.9 goal 9.1): draft spec

Status: **PARTLY BUILT** (branch `rtl-0.9`): RTL and benches (B-1410), Settings > Audio > Crossfeed and persistence (B-1447). Not in any bitstream yet: the next fit uses `tools/userslot_xfeed_qsf_append.txt`; until then the row reads N/A. Not done: fit, loopback measurement, listening. Scope: `RELEASE_0_9_SCOPE.md` section 3.1; written design: `CYMO_HEADPHONE_PLAN.md` section 4 (parked as D-H03; the owner has now put it in 0.9); host model `tools/lab/cymo_crossfeed_model.py` (B-621). RTL phase (E): shares one fit pair with the docked layout (`DOCKED_16_9_SPEC.md`). Defaults below are taken without owner input (D-R02 item 5).

## 1. Behaviour
Settings > Audio gets a row **Crossfeed: Off / Light / Medium / Strong** (default Off). It applies to every format (the stage sits after the decoders, so it is format independent) and costs no CPU. Mono sources pass bit-exact. Presets (defaults from the plan): Light 0.20, Medium 0.30, Strong 0.45 of the difference signal.

## 2. Design
A linear stage between the resampler (`tau_cymo_resamp`) and Halcyon (`tau_halcyon`) in `src/fpga/core/tau_soc.v`: difference form d = R - L, L' = L + c(d filtered), R' = R - c(d filtered), with a one-pole low-pass near 700 Hz and a short inter-aural delay (about 13 samples), c from the preset. The plan's estimates (about 10-15 clocks per sample of the 1,250 free, no DSP block) are **estimates**; the first RTL step measures them. A **capability bit** (a probe, not a `CORE_VERSION` bump, as for sleep) lets the firmware show the row only when the bitstream has it. Position: before Halcyon (so EQ and presets apply to the crossfed signal; to confirm by listening). One settings word holds the preset (persisted).

## 3. Work
RTL block and bench (mono bit-exact; known-signal crosstalk and phase; mutants), integration behind `TAU_CROSSFEED`, firmware row and persistence, loopback measurement with `tools/lab/cymo_loopback.py` against the model, a listening pass by the owner, a fit pair (two seeds, positive setup and hold slack; the macro bundle in `tools/release_*_qsf_append.txt`). Omega: nothing required (the setting lives in the core's own settings; Omega's settings editor may show the row, an optional cross-project item).

## 4. Tests and gates
RTL bench in `make test-rtl`; the host model comparison; heap gap unchanged (the row is data-driven: `menupages_core.h`); release suite gate (the capability bit probed, the row changes the output measurably on a loopback recording); two fit seeds. Evidence labels: BENCH for the bench, HARDWARE only after a Pocket run.

## 5. Risks
Timing slack (the sleep fit closed at +0.051 ns setup: this and the docked layout compete for the same budget; the fit decides whether both fit); "natural" presets are subjective (the owner's ears decide, so the presets are expected to change in testing).

## 6. Defaults taken
Off by default; three presets 0.20/0.30/0.45; before Halcyon; probe-based capability bit.
