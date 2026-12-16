> STATUS: HISTORICAL-REFERENCE. Retired code of the old player, kept for reference. Nothing here is built, tested or shipped.

# The old player's `fw/` leftovers (archived 2026-12-16, B-1312)

When the old player (`fw/player.c` and its `.inc` files) was retired (D-T20, D-T32), 43 files stayed in `fw/`. Stage B of the
code cleanup sorted them by the real include graph of the Player 2 build (`fw2/build.sh`) and of the host tests in `make test-host`:

- **Used by the Player 2 firmware** (21 files): moved into `fw2/` with `git mv` (pure logic to `fw2/cores/`, the window unit and
  FLAC LPC drivers to `fw2/decode/`, the Halcyon loader to `fw2/aout/`, the generated `diag_features.h` to `fw2/generated/`, its
  register `fw/diag_features.json` to `fw2/diag_macros.json`).
- **Used only by live host tests** (`meters_gen.h`, `meter_gen_enum.h`, written by `tools/gen_meters.py`): moved to `fw2/generated/`.
- **Byte-identical copies** of `fw2/cores/` files (`lame_tag.h`, `library_core.h`, `mp3_trim.h`, `timg_core.h`): deleted.
- **Used by nothing live**: archived here, with the tests and tools that only exercised them.

## What is here

| File | What it was |
|---|---|
| `fw/meter.h`, `fw/theme.h` | The old player's meter input struct and theme roles. Diverged forks of `fw2/ui/meter.h` and `fw2/ui/theme.h` with the same names; their last user, `sim/test_layered_wave_golden.py`, now compiles against the `fw2/ui/` headers, so one name means one thing |
| `fw/meter_gen_names.h`, `fw/meter_gen_order.h` | `set_viz[]` and `viz_order[]` of the old Settings page; `tools/gen_meters.py` no longer writes them |
| `fw/meter_thumbs.h`, `tools/gen_meter_thumbs.py` | The old METER list previews (Player 2's are `fw2/generated/meter_thumbs.h`, from `tools/player2/gen_meters_p2.py`) |
| `fw/pixgrid.h`, `tools/pixgrid_check.py` | The patterns of the old Diagnostics PIXEL GRID TEST page and its screenshot checker |
| `fw/pcm_ring_hw.h`, `fw/pcm_ring_state.h`, `fw/pcm_ring_fw.inc`, `sim/pcm_ring_gp_harness.c`, `sim/test_pcm_ring_hw.py` | The old player's CPU side of the hardware PCM ring reader (`src/fpga/core/tau_pcm_ring.sv`; Player 2 drives it from `fw2/aout/aout.c`) |
| `fw/gain_handover.h`, `sim/test_gain_handover.py` | Which side applied the gain (firmware or the hardware gain stage) and the click-free handover between them |
| `fw/headroom.h` | Decode headroom and the tempo speed it allows (Cymo C0a; no user, no test) |
| `fw/helios_rect.h`, `tools/helios_rect_harness.c`, `sim/test_helios_rect.py` | Rectangle-minus-hole geometry of the old Helios drawing (Player 2: `fw2/cores/helios_core.h`) |
| `fw/rc_lut.h`, `tools/rc_lut_harness.c`, `sim/test_rc_lut.py` | The old corner-cut look-up table load (B11) |
| `fw/meter_policy.h`, `sim/test_meter_policy.py` | The redraw throttle of the old heavy full-repaint meter |
| `fw/start_gesture.h`, `sim/test_start_gesture.py` | The old Start-button gesture (Settings on release) |
| `fw/track_details.h`, `sim/test_track_details_fw.py` | The text of the old track details page |
| `sim/tb_psram_fw.v`, `sim/check_psram_fw_record.py` | The bench of the retired `test-rtl-psram-fw` target: it needed the old player's `psram-diag-sim` ROM (`fw/psram_diag.c`, `fw/build.sh`), which has no Player 2 counterpart. The real CPU on the PSRAM controller stays covered by `test-rtl-psram-ifetch` and `test-rtl-pcm-ring-soc` |

None of the archived tests was in `make test-host` or `make test-rtl` when it was archived, so no Makefile test line was removed for
them; the only Makefile change is the retired `test-rtl-psram-fw` target (a note in the Makefile says where its bench went). The
paths inside these files still name their old locations (`fw/`, `sim/`, `tools/host/`); they would need those paths back to run.
