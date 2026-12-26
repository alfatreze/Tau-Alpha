# SPDX-License-Identifier: Apache-2.0
# Copyright 2026 alfatreze
.PHONY: test-rtl-sleep-ctl test-rtl-sleep-soc test-rtl-save-ram test-rtl-save-soc test-rtl-wdog test-rtl-wdog-soc test-rtl-i2s-diag-soc test-rtl-rtc-cdc test-rtl-rtc-soc test-rtl-sdr-stat-win test-rtl-sdr-stat-soc test-rtl-gfx-move test-rtl-gfx-fill test-rtl-scanout-trace test-rtl-gfx-cblit test-rtl-gfx-status-soc test-rtl-gfx-t3 new-meter test-rtl-audio-stats test-rtl-audio-stats-mutation test-rtl-stats-soc test-rtl-font-ram test-rtl-font-soc test-rtl-audio-pair test-rtl-halcyon-soc test-rtl-halcyon test-rtl-halcyon-mutation test-rtl-gain-stage test-rtl-gain-stage-mutation test-rtl-gain-boost test-rtl-gain-boost-mutation test-rtl-clut-wr test-rtl-clut-wr-mutation test-rtl-psram-ifetch check check-firmware check-fpga firmware fpga test test-host test-rtl rtl-lint test-rtl-fb test-rtl-tgt test-rtl-sdram-decode test-rtl-sdram-wb-adapter test-rtl-sdram-bridge-mux test-rtl-sdram-phase2-path test-rtl-sdram-cpu-window-probe test-rtl-sdram-cpu-return-probe test-rtl-sdram-adapter-return-probe test-rtl-sdram-mux-return-probe test-rtl-cdc-gray-ctr test-rtl-cdc-sync1 test-rtl-vs-counter test-rtl-spec-bank test-rtl-wave-meter test-rtl-mp3-poly test-rtl-mp3-poly-mutation test-rtl-mp3-poly-pipeline test-rtl-cymo-resamp test-rtl-cymo-resamp-mutation test-rtl-cymo-feed test-rtl-cymo-feed-mutation test-rtl-gray-bus test-rtl-fb-mutation test-rtl-pcm-prime card-check test-rtl-scanout-wide test-rtl-scanout-modes test-rtl-gfx-wide test-rtl-gfx-draw640 test-rtl-wide-regs-soc test-rtl-dock-probe test-rtl-bridge-docked

PYTHON ?= python3
# Build tools (tools/toolchain.py, B-985): the RISC-V compiler is found the same way for every script (RISCV_TOOLCHAIN_BIN, this tree, the main checkout when this is a git worktree, PATH), and a macOS
# whose default SDK cannot link (MacOSX.sdk -> 27.2, 2026-11) gets a working SDKROOT for every native compile of the host tests. Both are lazy: a target that needs neither never runs the probe.
RV_BIN = $(shell $(PYTHON) tools/toolchain.py bin)
HOST_SDKROOT := $(shell $(PYTHON) tools/toolchain.py sdkroot 2>/dev/null)
ifneq ($(HOST_SDKROOT),)
export SDKROOT := $(HOST_SDKROOT)
endif
.PHONY: check-env
check-env:
	$(PYTHON) tools/check_env.py

QUARTUS_SH ?= quartus_sh
IVERILOG ?= iverilog
VVP ?= vvp
VERILATOR ?= verilator
RTL_BUILD_DIR ?= build/rtl
VERILATOR_LINT_FLAGS ?= --lint-only --timing -Wall -Wno-fatal

check:
	bash tools/check_build_env.sh all

check-firmware:
	bash tools/check_build_env.sh firmware

check-fpga:
	bash tools/check_build_env.sh fpga

firmware:
	bash fw2/build.sh

fpga:
	cd src/fpga && $(QUARTUS_SH) --flow compile ap_core.qpf

test: test-host test-rtl

# a new Player 2 meter as a working pack-only meter (tools/player2/new_meter.py): make new-meter KEY=sparks [TAG=SPK] [LABEL="SPARKS"]
new-meter:
	@test -n "$(KEY)" || { echo 'usage: make new-meter KEY=sparks [TAG=SPK] [LABEL="SPARKS"]'; exit 2; }
	$(PYTHON) tools/player2/new_meter.py $(KEY) $(if $(TAG),--tag $(TAG)) $(if $(LABEL),--label "$(LABEL)")

# same recipe as test-host on a worker pool (about 2 min instead of 6); test-host stays the serial reference
.PHONY: test-host-fast
test-host-fast:
	$(PYTHON) tools/run_host_tests.py

test-host:
	$(PYTHON) tools/triad/test_director.py
	$(PYTHON) tools/check_splash_asset.py
	$(PYTHON) tools/check_tau_package.py
	$(PYTHON) tools/check_claude_md.py
	$(PYTHON) sim/test_check_claude_md.py
	$(PYTHON) sim/test_check_doc_links.py
	$(PYTHON) sim/test_mera_gates.py
	$(PYTHON) sim/test_derive_text_weights.py
	$(PYTHON) tools/check_doc_links.py --baseline docs/research/doc_links_baseline.json --hard-only
	$(PYTHON) tools/check_doc_links.py --code
	$(PYTHON) tools/gen_doc_index.py --check
	$(PYTHON) tools/check_licence_headers.py
	$(PYTHON) sim/test_licence_headers.py
	$(PYTHON) tools/check_audit_trail.py
	$(PYTHON) tools/gen_meters.py --check
	$(PYTHON) tools/gen_layered_wave_tables.py --check
	$(PYTHON) tools/check_meter_deps.py
	$(PYTHON) sim/test_meter_core.py --check
	$(PYTHON) sim/test_cymo_loopback.py
	$(PYTHON) sim/test_cymo_isp.py
	$(PYTHON) sim/test_cymo_crossfeed.py
	$(PYTHON) sim/test_cymo_tplimit.py
	$(PYTHON) sim/test_halcyon_assets.py
	$(PYTHON) sim/test_assets_load.py
	$(PYTHON) sim/test_bytes_core.py
	$(PYTHON) sim/test_halcyon_core.py
	$(PYTHON) sim/test_halcyon_hw.py
	$(PYTHON) sim/test_halcyon_prst.py
	$(PYTHON) sim/test_halcyon_curve.py
	$(PYTHON) tools/make_halcyon_test_assets.py selftest
	$(PYTHON) sim/test_halcyon_lab.py
	$(PYTHON) sim/test_cymo_out_model.py
	$(PYTHON) sim/test_sound_i2s_full16.py
	$(PYTHON) sim/test_halcyon_model.py
	$(PYTHON) sim/test_eq_coeff_precision.py
	$(PYTHON) sim/test_halcyon_generator.py
	$(PYTHON) sim/test_cymo_gain_model.py
	@if command -v node >/dev/null 2>&1; then $(PYTHON) tools/meters/preview/build.py --check && node tools/meters/preview/test.js </dev/null && $(PYTHON) sim/test_p2_meter_golden.py && $(PYTHON) sim/test_layered_wave_golden.py && $(PYTHON) sim/test_layered_wave_wasm.py && $(PYTHON) sim/test_meter_trace.py && $(PYTHON) sim/test_sound_map_twin.py; else echo "node not found: meter preview and golden-frame tests skipped"; fi
	$(PYTHON) tools/gen_themes.py --check
	$(PYTHON) tools/theme_set.py --check
	$(PYTHON) sim/test_library_check_limits.py
	$(PYTHON) sim/test_check_heap_gap.py
	$(PYTHON) sim/test_canvas_clamps.py
	$(PYTHON) tools/talos_v2_g1/a/model/test_model.py
	$(PYTHON) tools/talos_v2_g1/b/model/test_model.py
	$(PYTHON) sim/test_psram_decode.py
	$(PYTHON) sim/test_library_index.py
	$(PYTHON) sim/test_cue.py
	$(PYTHON) sim/test_cue_test_media.py
	$(PYTHON) sim/test_mp3_seek_measure.py
	$(PYTHON) sim/test_mp3_landing.py
	$(PYTHON) sim/test_mp3_seek_table.py
	$(PYTHON) sim/test_glyphpack.py
	$(PYTHON) sim/test_dev_core_marker.py
	$(PYTHON) sim/test_library_fw.py
	$(PYTHON) sim/test_track_details.py
	$(PYTHON) sim/test_replaygain.py
	$(PYTHON) sim/test_sdram_map_fw2.py
	$(PYTHON) sim/test_p2_blit_check.py
	$(PYTHON) sim/test_report_capacity.py
	$(PYTHON) sim/test_p2_marquee.py
	$(PYTHON) sim/test_p2_about.py
	$(PYTHON) sim/test_p2_diag_split.py
	$(PYTHON) sim/test_meter_ids.py
	$(PYTHON) sim/test_lab_drop.py
	$(PYTHON) sim/test_lab_host.py
	$(PYTHON) sim/test_name_test_library.py
	$(PYTHON) sim/test_cold_fw.py
	$(PYTHON) sim/test_suite.py
	$(PYTHON) sim/test_install_dev_core.py
	$(PYTHON) sim/test_check_qsf_files.py
	$(PYTHON) sim/test_tau_compat.py
	$(PYTHON) sim/test_tau_compat_sources.py
	$(PYTHON) sim/test_tau_compat_oldrepo.py
	$(PYTHON) sim/test_tau_image.py
	$(PYTHON) sim/test_art_source.py
	$(PYTHON) sim/test_mp3_poly_derive.py
	$(PYTHON) sim/test_mp3_v2_oracle.py
	$(PYTHON) sim/test_mp3_v2_window_abi.py
	$(PYTHON) sim/test_mp3_v2_scan_library.py
	$(PYTHON) sim/test_mp3v2_tables.py
	$(PYTHON) sim/test_mp3v2_ref_backend.py
	$(PYTHON) sim/test_mp3v2_front_a.py
	$(PYTHON) sim/test_mp3v2_front_b.py
	$(PYTHON) sim/test_mp3v2_front_c.py
	$(PYTHON) sim/test_mp3v2_stream_builder.py
	$(PYTHON) sim/test_mp3v2_api_header.py

	$(PYTHON) sim/test_mp3v2_fixed_model.py
	$(PYTHON) sim/test_mp3v2_imdct.py
	$(PYTHON) sim/test_mp3v2_backend_unit.py
	$(PYTHON) sim/test_mp3v2_decode.py
	$(PYTHON) sim/test_mp3v2_fuzz.py
	$(PYTHON) sim/test_p2_mp3v2.py
	$(PYTHON) sim/test_p2_mp3v2_build.py
	$(PYTHON) sim/test_mp3v2_cycle_model.py
	$(PYTHON) sim/test_mp3v2_unit_busy.py
	$(PYTHON) sim/test_soc_cycles.py
	$(PYTHON) sim/test_mera_stages.py
	$(PYTHON) sim/test_mp3v2_stack.py
	$(PYTHON) sim/test_chladni_core.py
	$(PYTHON) sim/test_vu_master.py
	$(PYTHON) sim/test_pcm_push.py
	$(PYTHON) sim/test_tpg.py
	$(PYTHON) sim/test_tpg_fw.py
	$(PYTHON) sim/test_pcm_burst.py
	$(PYTHON) sim/test_p2_timeline.py
	$(PYTHON) sim/test_p2_governor.py
	$(PYTHON) sim/test_p2_counters.py
	$(PYTHON) sim/test_p2_aout.py
	$(PYTHON) sim/test_p2_aout_rate.py
	$(PYTHON) sim/test_p2_gfx_fence.py
	$(PYTHON) sim/test_p2_monoclock.py
	$(PYTHON) sim/test_p2_rtc.py
	$(PYTHON) sim/test_p2_save_probe.py
	$(PYTHON) sim/test_p2_mset_file.py
	$(PYTHON) sim/test_p2_mset_backend.py
	$(PYTHON) sim/test_p2_mset_vectors.py
	$(PYTHON) sim/test_p2_ustate_file.py
	$(PYTHON) sim/test_p2_ustate_rebase.py
	$(PYTHON) sim/test_p2_stats.py
	$(PYTHON) sim/test_p2_upnext.py
	$(PYTHON) sim/test_p2_xfeed.py
	$(PYTHON) sim/test_p2_trackkey.py
	$(PYTHON) sim/test_p2_keyboard.py
	$(PYTHON) sim/test_p2_uplist.py
	$(PYTHON) sim/test_p2_playlists.py
	$(PYTHON) sim/test_p2_lyrics.py
	$(PYTHON) sim/test_p2_psram_map.py
	$(PYTHON) sim/test_p2_report.py
	$(PYTHON) sim/test_p2_stream.py
	$(PYTHON) sim/test_p2_stream_idle.py
	$(PYTHON) sim/test_stream_take_fast.py
	$(PYTHON) sim/test_p2_winamp.py
	$(PYTHON) sim/test_p2_scope.py
	$(PYTHON) sim/test_p2_vu.py
	$(PYTHON) sim/test_p2_chladni.py
	$(PYTHON) sim/test_p2_lw.py
	$(PYTHON) tools/player2/gen_meters_p2.py --check
	$(PYTHON) sim/test_p2_mpre.py
	$(PYTHON) sim/test_mutants_integrity.py
	$(PYTHON) sim/test_p2_ramp.py
	$(PYTHON) sim/test_p2_meter_stats.py
	$(PYTHON) sim/test_p2_meter_cmd_budget.py
	$(PYTHON) sim/test_p2_gfx_touch.py
	$(PYTHON) sim/test_p2_waterfall_blit.py
	$(PYTHON) sim/test_p2_waterfall_palette.py
	$(PYTHON) sim/test_p2_waterfall_flow.py
	$(PYTHON) sim/test_p2_lastplayed.py
	$(PYTHON) sim/test_p2_sleep.py
	$(PYTHON) sim/test_p2_sleep_io.py
	$(PYTHON) sim/test_release_suite.py
	$(PYTHON) sim/test_coverage_walk.py
	$(PYTHON) sim/test_cue_walk.py
	$(PYTHON) sim/test_p2_boot_order.py
	$(PYTHON) sim/test_p2_wdog.py
	$(PYTHON) sim/test_p2_meter_window.py
	$(PYTHON) sim/test_p2_meter_registry.py
	$(PYTHON) sim/test_p2_packfile.py
	$(PYTHON) sim/test_make_synthetic_meter_bin.py
	$(PYTHON) sim/test_meter_package.py
	$(PYTHON) sim/test_sdk_sync.py
	$(PYTHON) sim/test_sdk_snippets.py
	$(PYTHON) sim/test_sdk_conformance.py
	$(PYTHON) sim/test_sdk_toolchain.py
	$(PYTHON) sim/test_sdk_export.py
	$(PYTHON) sim/test_release_slots.py
	$(PYTHON) sim/test_p2_tau_mm.py
	$(PYTHON) sim/test_p2_hang_pack.py
	$(PYTHON) sim/test_p2_meter_desc.py
	$(PYTHON) sim/test_p2_meter_helpers.py
	$(PYTHON) sim/test_p2_audio_stats.py
	$(PYTHON) sim/test_p2_new_meter.py
	$(PYTHON) sim/test_p2_meter_pack.py
	$(PYTHON) sim/test_p2_meter_thumb.py
	$(PYTHON) sim/test_p2_waterfall.py
	$(PYTHON) sim/test_p2_settings_service.py
	$(PYTHON) sim/test_p2_settings_boot.py
	$(PYTHON) sim/test_persist_layout.py
	$(PYTHON) sim/test_tau_packs_info.py
	$(PYTHON) sim/test_p2_meter_budget.py
	$(PYTHON) sim/test_p2_configure.py
	$(PYTHON) sim/test_p2_configure_view.py
	$(PYTHON) sim/test_p2_controls.py
	$(PYTHON) sim/test_p2_layout.py
	$(PYTHON) sim/test_p2_dock_layout.py
	$(PYTHON) sim/test_package_wide.py
	$(PYTHON) sim/test_p2_help.py
	$(PYTHON) sim/test_p2_metr.py
	$(PYTHON) sim/test_p2_colour.py
	$(PYTHON) sim/test_p2_tune.py
	$(PYTHON) sim/test_font_atlases.py
	$(PYTHON) sim/test_font_fit.py
	$(PYTHON) sim/test_icons.py
	$(PYTHON) sim/test_p2_font.py
	$(PYTHON) sim/test_p2_icon.py
	$(PYTHON) sim/test_latin1_text.py
	$(PYTHON) sim/test_p2_blank.py
	$(PYTHON) sim/test_p2_gfx.py
	$(PYTHON) sim/test_p2_hwfence.py
	$(PYTHON) sim/test_p2_meter_cost.py
	$(PYTHON) sim/test_p2_icache.py
	$(PYTHON) sim/test_p2_lw_guard.py
	$(PYTHON) sim/test_p2_lw_scroll.py
	$(PYTHON) sim/test_p2_preset_probe.py
	$(PYTHON) sim/test_p2_lw_params.py
	$(PYTHON) sim/test_layered_wave_flow.py
	$(PYTHON) sim/test_p2_mpreset.py
	$(PYTHON) sim/test_p2_mpreset_meters.py
	$(PYTHON) sim/test_p2_meterbin.py
	$(PYTHON) sim/test_install_factory_presets.py
	$(PYTHON) sim/test_release_factory_presets.py
	$(PYTHON) sim/test_waterfall_golden.py
	$(PYTHON) sim/test_meter_wasm_golden.py
	@if command -v node >/dev/null 2>&1; then $(PYTHON) sim/test_screens_preview.py; else echo "SKIP screen preview comparison: node is not installed"; $(PYTHON) tools/screens/build.py --check; fi
	$(PYTHON) sim/test_toolchain.py
	$(PYTHON) sim/test_p2_name_paths.py
	$(PYTHON) sim/test_name_matrix.py
	$(PYTHON) sim/test_cp437_names.py
	$(PYTHON) sim/test_name_sidecar.py
	$(PYTHON) sim/test_p2_names_reader.py
	$(PYTHON) sim/test_p2_library_names.py
	$(PYTHON) sim/test_names_writer.py
	$(PYTHON) sim/test_p2_name_matrix_diag.py
	$(PYTHON) sim/test_meter_wasm_coverage.py
	$(PYTHON) sim/test_p2_sdram_soak.py
	$(PYTHON) sim/test_p2_scope_trail.py
	$(PYTHON) sim/test_p2_chladni_dbuf.py
	$(PYTHON) sim/test_p2_xfade.py
	$(PYTHON) sim/test_p2_art_probe.py
	$(PYTHON) sim/test_p2_art_tiny.py
	$(PYTHON) sim/test_p2_helios.py
	$(PYTHON) sim/test_p2_views.py
	$(PYTHON) sim/test_p2_menupages.py
	$(PYTHON) sim/test_p2_halcyon_sel.py
	$(PYTHON) sim/test_p2_theme.py
	$(PYTHON) sim/test_p2_thememaker.py
	$(PYTHON) sim/test_p2_glyphpack.py
	$(PYTHON) sim/test_p2_cjk.py
	$(PYTHON) sim/test_p2_lang.py
	$(PYTHON) sim/test_build_lang.py
	$(PYTHON) sim/test_p2_artrecolor.py
	$(PYTHON) sim/test_p2_queue.py
	$(PYTHON) sim/test_p2_gain.py
	$(PYTHON) sim/test_p2_flac2.py
	$(PYTHON) sim/test_p2_flac2_pred.py
	$(PYTHON) sim/test_p2_flac2_hdr.py
	FLAC2_DEC_N=10 FLAC2_DEC_REAL=0 $(PYTHON) sim/test_p2_flac2_dec.py
	FLAC2_REC_N=12 $(PYTHON) sim/test_p2_flac2_rec.py
	$(PYTHON) sim/test_p2_flac2_open.py
	FLAC2_SEEK_REAL=0 $(PYTHON) sim/test_p2_flac2_seek.py
	FLAC2_TRACK_QUICK=1 $(PYTHON) sim/test_p2_flac2_track.py
	$(PYTHON) sim/test_p2_nowplaying.py
	$(PYTHON) sim/test_p2_browse.py
	$(PYTHON) sim/test_p2_spectrum.py
	$(PYTHON) sim/test_p2_skiptab.py
	$(PYTHON) sim/test_p2_settings.py
	$(PYTHON) tools/player2/gen_sine.py --check
	$(PYTHON) sim/test_check_deps.py
	$(PYTHON) tools/check_deps.py
	$(PYTHON) sim/test_check_writes.py
	$(PYTHON) tools/check_writes.py
	$(PYTHON) sim/test_check_line_length.py
	$(PYTHON) tools/check_line_length.py
	TAU_BUILD_OUT=work/heapcheck bash fw2/build.sh
	$(PYTHON) tools/player2/meter_budget.py work/heapcheck/player2/obj
	PACKS=1 TAU_BUILD_OUT=work/heapcheck/packs bash fw2/build.sh
	$(PYTHON) tools/player2/check_packs_abi.py work/heapcheck/packs/player2/fw2.elf
	$(PYTHON) tools/player2/baseline.py --check docs/research/player2/BASELINE.json
	$(PYTHON) sim/test_key_repeat.py
	$(PYTHON) sim/test_p2_scrub.py
	$(PYTHON) sim/test_p2_cue_seg.py
	$(PYTHON) sim/test_p2_chapters.py
	$(PYTHON) sim/test_wsola.py
	$(PYTHON) sim/test_tempo_funnel.py
	$(PYTHON) sim/test_tempo_funnel.py -DTEMPO_SLICE=1
	$(PYTHON) sim/test_tempo_slice.py
	$(PYTHON) sim/test_overlay_proto.py
	$(PYTHON) tools/gen_diag_features.py --check
	$(PYTHON) sim/test_diag_features.py
	$(PYTHON) sim/test_tau_assets.py
	$(PYTHON) sim/test_flac_lpc_symmetry.py
	$(PYTHON) sim/test_ram_report.py
	$(PYTHON) tools/fit_manifest.py check-bundles
	$(PYTHON) sim/test_fit_manifest.py
	$(PYTHON) tools/talos_v2_model/test_model.py --fast

test-rtl: test-rtl-step4b-blocks test-rtl-sync-block test-rtl-save-ram test-rtl-save-soc test-rtl-sleep-ctl test-rtl-sleep-soc test-rtl-wdog test-rtl-wdog-soc test-rtl-i2s-diag-soc test-rtl-rtc-cdc test-rtl-rtc-soc test-rtl-sdr-stat-win test-rtl-sdr-stat-soc test-rtl-font-ram test-rtl-font-soc test-rtl-gain-boost test-rtl-gain-boost-mutation test-rtl-clut-wr test-rtl-clut-wr-mutation test-rtl-fb test-rtl-fb-mutation test-rtl-gfx-t3 test-rtl-gfx-cblit test-rtl-scanout-trace test-rtl-gfx-fill test-rtl-gfx-move test-rtl-gfx-status-soc test-rtl-helios-dbuf test-rtl-blit-reference test-rtl-talos-v2-diff test-rtl-tgt test-rtl-pcm test-rtl-pcm-prime test-rtl-pcm-under test-rtl-pcm-under-mutation test-rtl-sdram-decode test-rtl-sdram-wb-adapter test-rtl-sdram-bridge-mux test-rtl-sdram-phase2-path test-rtl-sdram-cpu-window-probe test-rtl-sdram-cpu-return-probe test-rtl-sdram-adapter-return-probe test-rtl-cdc-gray-ctr test-rtl-cdc-sync1 test-rtl-vs-counter test-rtl-spec-bank test-rtl-wave-meter test-rtl-audio-stats test-rtl-audio-stats-mutation test-rtl-stats-soc test-rtl-mp3-poly test-rtl-mp3-poly-mutation test-rtl-mp3-poly-pipeline test-rtl-dbg-port test-rtl-dbg-watch test-dbg-tools test-rtl-flac-lpc test-rtl-flac-lpc-mutation test-rtl-cymo-resamp test-rtl-cymo-resamp-mutation test-rtl-cymo-feed test-rtl-cymo-feed-mutation test-rtl-pcm-ring test-rtl-pcm-ring-mutation test-rtl-gain-stage test-rtl-gain-stage-mutation test-rtl-halcyon test-rtl-halcyon-mutation test-rtl-halcyon-soc test-rtl-audio-pair test-rtl-gray-bus test-rtl-main-ram test-rtl-psram-idle test-rtl-psram-async test-rtl-psram-wb-return test-rtl-psram-mutation test-rtl-psram-probe test-rtl-psram-ifetch test-rtl-crossfeed test-rtl-crossfeed-soc test-rtl-slot-probe test-rtl-user-slot test-rtl-scanout-wide test-rtl-scanout-modes test-rtl-gfx-wide test-rtl-gfx-draw640 test-rtl-wide-regs-soc test-rtl-dock-probe test-rtl-bridge-docked

$(RTL_BUILD_DIR):
	mkdir -p $@

$(RTL_BUILD_DIR)/tb_mp3_fb.vvp: sim/tb_mp3_fb.v src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-fb: $(RTL_BUILD_DIR)/tb_mp3_fb.vvp
	$(VVP) $<

# Helios H2 (B-340): the buffer-select mux and the vblank-gated flip, both with DBUF_ENABLE=1 (the real
# behaviour) and =0 (must reproduce today's addressing exactly, no matter what the flip-request/cpu_buf
# ports are driven with -- DBUF_ENABLE gates the RTL itself, not just what a well-behaved caller wires up).
test-rtl-helios-dbuf: | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_helios_dbuf.vvp sim/tb_helios_dbuf.v src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v
	$(VVP) $(RTL_BUILD_DIR)/tb_helios_dbuf.vvp | grep -q "^PASSED"
	$(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_helios_dbuf.DBUF_ENABLE=0 -o $(RTL_BUILD_DIR)/tb_helios_dbuf0.vvp sim/tb_helios_dbuf.v src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v
	$(VVP) $(RTL_BUILD_DIR)/tb_helios_dbuf0.vvp | grep -q "^PASSED"

# Talos 2 T3: the status block (retire-counted idle, FENCE and its Gray counter, free slots, overflow, scanout underflow); mutants 1-4 must FAIL.
GFX_T3_SRC = sim/tb_tau_gfx_t3.v src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v
test-rtl-gfx-t3: | $(RTL_BUILD_DIR)
	@set -e; \
	$(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_tau_gfx_t3.vvp $(GFX_T3_SRC); \
	$(VVP) $(RTL_BUILD_DIR)/tb_tau_gfx_t3.vvp | tee $(RTL_BUILD_DIR)/tb_tau_gfx_t3.log | grep -E "^(FAIL|PASSED|FAILED)"; grep -q "^PASSED" $(RTL_BUILD_DIR)/tb_tau_gfx_t3.log; \
	for m in 1 2 3 4 5; do $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_tau_gfx_t3.MUT=$$m -o $(RTL_BUILD_DIR)/tb_tau_gfx_t3_m$$m.vvp $(GFX_T3_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_tau_gfx_t3_m$$m.vvp | grep -q "^FAILED"; then echo "mutant killed: MUT=$$m"; else echo "MUTANT SURVIVED: MUT=$$m"; exit 1; fi; done

# Talos 2 T3b: the burst CBLIT against the per-pixel CBLIT (same commands, destination compared word for word, speed asserted); mutants 1-2 must FAIL.
GFX_CB_SRC = sim/tb_tau_gfx_cblit.v src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v
test-rtl-gfx-cblit: | $(RTL_BUILD_DIR)
	@set -e; \
	$(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_tau_gfx_cblit.vvp $(GFX_CB_SRC); \
	$(VVP) $(RTL_BUILD_DIR)/tb_tau_gfx_cblit.vvp | tee $(RTL_BUILD_DIR)/tb_tau_gfx_cblit.log | grep -E "^(DIFF|cblit|PASSED|FAILED)"; grep -q "^PASSED" $(RTL_BUILD_DIR)/tb_tau_gfx_cblit.log; \
	for m in 1 2; do $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_tau_gfx_cblit.MUT=$$m -o $(RTL_BUILD_DIR)/tb_tau_gfx_cblit_m$$m.vvp $(GFX_CB_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_tau_gfx_cblit_m$$m.vvp | grep -q "^FAILED"; then echo "mutant killed: MUT=$$m"; else echo "MUTANT SURVIVED: MUT=$$m"; exit 1; fi; done

# Talos 2 T3b: the 400-word scanout fill against the 512-word one (same picture on every pixel of a frame, at least 15% fewer engine cycles in fills, no late line); mutant 1 (399 words) must FAIL.
GFX_FILL_SRC = sim/tb_tau_gfx_fill.v src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v
test-rtl-gfx-fill: | $(RTL_BUILD_DIR)
	@set -e; \
	$(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_tau_gfx_fill.vvp $(GFX_FILL_SRC); \
	$(VVP) $(RTL_BUILD_DIR)/tb_tau_gfx_fill.vvp | tee $(RTL_BUILD_DIR)/tb_tau_gfx_fill.log | grep -E "^(DIFF|pixels|PASSED|FAILED)"; grep -q "^PASSED" $(RTL_BUILD_DIR)/tb_tau_gfx_fill.log; \
	$(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_tau_gfx_fill.MUT=1 -o $(RTL_BUILD_DIR)/tb_tau_gfx_fill_m1.vvp $(GFX_FILL_SRC); \
	if $(VVP) $(RTL_BUILD_DIR)/tb_tau_gfx_fill_m1.vvp | grep -q "^FAILED"; then echo "mutant killed: 399-word fill"; else echo "MUTANT SURVIVED: 399-word fill"; exit 1; fi

# Talos T3b follow-up (B-901): how the engine's BLIT behaves with overlap (what a scroll is): a left move is exact in one command, a down move needs chunks of at most d rows from the bottom.
GFX_MV_SRC = sim/tb_tau_gfx_move.v src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v
test-rtl-gfx-move: | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_tau_gfx_move.vvp $(GFX_MV_SRC)
	$(VVP) $(RTL_BUILD_DIR)/tb_tau_gfx_move.vvp | tee $(RTL_BUILD_DIR)/tb_tau_gfx_move.log | grep -E "^(A|B|C|PASSED|FAILED)"; grep -q "^PASSED" $(RTL_BUILD_DIR)/tb_tau_gfx_move.log

# Phase F B1/B2: each mutant MUST fail this bench.
test-rtl-fb-mutation: | $(RTL_BUILD_DIR)
	@set -e; \
	run() { $(IVERILOG) -g2012 $$1 -o $(RTL_BUILD_DIR)/tb_mp3_fb_mut.vvp sim/tb_mp3_fb.v src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v; \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_mp3_fb_mut.vvp | grep -q "^FAILED"; then echo "mutant killed: $$1"; \
	  else echo "MUTANT SURVIVED: $$1"; exit 1; fi; }; \
	run -Ptb_mp3_fb.BUG_IGNORE_BLIT_STRIDE=1; \
	run -Ptb_mp3_fb.BUG_IGNORE_KEY=1; \
	run -Ptb_mp3_fb.BUG_SBLIT_NO_SCALE=1; \
	run -Ptb_mp3_fb.BUG_BLEND_ALWAYS_SRC=1; \
	run -Ptb_mp3_fb.BUG_IGNORE_RC_CUT=1; \
	run -Ptb_mp3_fb.BUG_IGNORE_BAR_HI=1; \
	run -Ptb_mp3_fb.BUG_IGNORE_TEXT_LIGHT=1

# PHASE_F_SPEC.md section 12: software reference renderer + pixel-diff
# fixtures, run the whole scene through the RTL sim and through
# tools/host/blit_reference.py, diff exactly, and confirm every existing
# mutation hook is caught by the diff (the "injected-fault case" section 12
# asks for). Needs its own recipe, not a .vvp rule, since it invokes iverilog
# itself (once clean, once per mutation).
test-rtl-blit-reference: | $(RTL_BUILD_DIR)
	$(PYTHON) sim/test_blit_reference.py

# Talos v2 (audit B-1181, ORACLE SIDE): the differential harness's self-test (11 G1 vectors through the shipped engine and a
# comparator check). The full runs are manual: talos-v2-model-full (vectors + every model check, about 1.5 min) and
# talos-v2-diff (1,013 vectors through the old engines, about 4 min on 12 cores; Gallery's engine copied into work/talos_v2_diff/gal/).
.PHONY: test-rtl-talos-v2-diff talos-v2-model-full talos-v2-diff
test-rtl-talos-v2-diff:
	$(PYTHON) tools/talos_v2_model/run_diff.py --selftest
talos-v2-model-full:
	$(PYTHON) tools/talos_v2_model/gen_vectors.py
	$(PYTHON) tools/talos_v2_model/test_model.py
talos-v2-diff: talos-v2-model-full
	$(PYTHON) tools/talos_v2_model/run_diff.py
	$(PYTHON) tools/talos_v2_model/summarize_diff.py

$(RTL_BUILD_DIR)/tb_tgt_cmd.vvp: sim/tb_tgt_cmd.v src/fpga/core/tgt_cmd.v | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

# Break-away step 4b: the settings words and the target-command bridge blocks of core_game.vh against an independent model (B-1276).
test-rtl-step4b-blocks:
	@mkdir -p $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -s tb_step4b -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_step4b_blocks.vvp sim/tb_step4b_blocks.v src/fpga/core/tgt_cmd.v
	@set -e; for sd in 1 2 3 4; do $(VVP) -n $(RTL_BUILD_DIR)/tb_step4b_blocks.vvp +seed=$$sd | grep -q "^PASS"; done; echo "test-rtl-step4b-blocks: PASSED"

# Break-away step 4c: the clock-domain crossings of tau_soc.v (controller and menu resync, dataslot update toggle, allcomplete, reload flags, wall clock) against an independent model (B-1278).
test-rtl-sync-block:
	@mkdir -p $(RTL_BUILD_DIR)
	@set -e; for r in 0 1; do $(IVERILOG) -g2012 -Ptb_sync_block.RTC_ENABLE=$$r -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_sync_block.vvp sim/tb_sync_block.v src/fpga/core/tau_rtc_cdc.sv; $(VVP) -n $(RTL_BUILD_DIR)/tb_sync_block.vvp | grep -q "^PASS"; done; echo "test-rtl-sync-block: PASSED"

test-rtl-tgt: $(RTL_BUILD_DIR)/tb_tgt_cmd.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_pcm_decay.vvp: sim/tb_pcm_decay.v src/fpga/core/pcm_fifo.v | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-pcm: $(RTL_BUILD_DIR)/tb_pcm_decay.vvp
	$(VVP) $<

# Ported from the previous player's v1.5.0 (4d396bf): start-of-track priming,
# checked separately from the decay bench above.
$(RTL_BUILD_DIR)/tb_pcm_fifo.vvp: sim/tb_pcm_fifo.v src/fpga/core/pcm_fifo.v | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-pcm-prime: $(RTL_BUILD_DIR)/tb_pcm_fifo.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_pcm_under.vvp: sim/tb_pcm_under.v src/fpga/core/pcm_fifo.v | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-pcm-under: $(RTL_BUILD_DIR)/tb_pcm_under.vvp
	$(VVP) $< | tee /dev/stderr | grep -q PASSED

# Mutation check: each mutant of the underrun statistics must fail the bench.
test-rtl-pcm-under-mutation: sim/tb_pcm_under.v src/fpga/core/pcm_fifo.v | $(RTL_BUILD_DIR)
	@for u in 1 2 3; do $(IVERILOG) -g2012 -Ptb_pcm_under.UB=$$u -o $(RTL_BUILD_DIR)/tb_pcm_under_m$$u.vvp sim/tb_pcm_under.v src/fpga/core/pcm_fifo.v && if $(VVP) $(RTL_BUILD_DIR)/tb_pcm_under_m$$u.vvp | grep -q PASSED; then echo "mutant $$u NOT caught"; exit 1; else echo "mutant $$u caught"; fi; done

# ---- Phase F B7: SDRAM busy-cycle counter's clock-domain crossing ------------
$(RTL_BUILD_DIR)/tb_tau_cdc_gray_ctr.vvp: sim/tb_tau_cdc_gray_ctr.v src/fpga/core/tau_cdc_gray_ctr.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-cdc-gray-ctr: $(RTL_BUILD_DIR)/tb_tau_cdc_gray_ctr.vvp
	$(VVP) $<

# ---- Helios/Talos H0: vblank status's single-bit clock-domain crossing (docs/HELIOS_SPEC.md section 9) ----
$(RTL_BUILD_DIR)/tb_tau_cdc_sync1.vvp: sim/tb_tau_cdc_sync1.v src/fpga/core/tau_cdc_sync1.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-gray-bus: $(RTL_BUILD_DIR)/tb_tau_cdc_gray_bus.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_cdc_gray_bus.vvp: sim/tb_tau_cdc_gray_bus.v src/fpga/core/tau_cdc_gray_bus.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-spec-bank: $(RTL_BUILD_DIR)/tb_tau_spec_bank.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_spec_bank.vvp: sim/tb_tau_spec_bank.v src/fpga/core/tau_spec_bank.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

# MP3 window unit (B-292): the vectors come from the golden model (sim/mp3_poly_model.c), itself proven against the minimp3 float oracle by the Mera tests.
MP3_POLY_SRC = sim/tb_tau_mp3_poly.v src/fpga/core/tau_mp3_poly.sv src/fpga/core/tau_mp3_poly_rom.svh
$(RTL_BUILD_DIR)/mp3_poly_vectors.txt: sim/test_mp3_poly_model.py sim/mp3_poly_model.c tools/gen_mp3_poly_rom.py | $(RTL_BUILD_DIR)
	$(PYTHON) sim/test_mp3_poly_model.py

# FLAC LPC reconstruction unit (docs/specs/features/flac/FLAC_LPC_KERNEL_DESIGN.md, B-364..B-366): unlike the MP3 window
# unit, coefficients are per-frame/streamed, not a fixed ROM -- the model IS the reference (no real decoder
# to link against), checked against an unbounded int64_t computation of fw/flac.c's own arithmetic.
# No RTL testbench consumes these vectors yet (design doc build order item 3, not started).
$(RTL_BUILD_DIR)/flac_lpc_vectors.txt: sim/test_flac_lpc_model.py sim/flac_lpc_model.c | $(RTL_BUILD_DIR)
	$(PYTHON) sim/test_flac_lpc_model.py

$(RTL_BUILD_DIR)/tb_mp3_poly.vvp: $(MP3_POLY_SRC) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -I src/fpga/core -o $@ sim/tb_tau_mp3_poly.v src/fpga/core/tau_mp3_poly.sv

# the default sequencer (SEQ 1, pipelined) and, B-1200, the original (SEQ 0) and the two-multiplier one (SEQ 2) against the same golden vectors
test-rtl-mp3-poly: $(RTL_BUILD_DIR)/tb_mp3_poly.vvp $(RTL_BUILD_DIR)/mp3_poly_vectors.txt
	$(VVP) $< | tee $(RTL_BUILD_DIR)/mp3_poly_seq1.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/mp3_poly_seq1.log
	@set -e; for q in 0 2; do \
	  $(IVERILOG) -g2012 -I src/fpga/core -Ptb_tau_mp3_poly.SEQ=$$q -o $(RTL_BUILD_DIR)/tb_mp3_poly_seq$$q.vvp sim/tb_tau_mp3_poly.v src/fpga/core/tau_mp3_poly.sv; \
	  $(VVP) $(RTL_BUILD_DIR)/tb_mp3_poly_seq$$q.vvp | tee $(RTL_BUILD_DIR)/mp3_poly_seq$$q.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/mp3_poly_seq$$q.log; done

# each mutant MUST fail the bench (no rounding constant, +c2 for -c2, history age off by one, no clip), for every sequencer;
# B-1200 mutants of the pipelined sequencers (5 acc2 not reloaded, 6 last product dropped, 7 channel 1 reads channel 0's words) too
test-rtl-mp3-poly-mutation: $(RTL_BUILD_DIR)/mp3_poly_vectors.txt
	@set -e; for q in 0 1 2; do bugs="1 2 3 4"; if [ $$q != 0 ]; then bugs="1 2 3 4 5 6 7"; fi; for b in $$bugs; do \
	  $(IVERILOG) -g2012 -I src/fpga/core -Ptb_tau_mp3_poly.SEQ=$$q -Ptb_tau_mp3_poly.BUG=$$b -o $(RTL_BUILD_DIR)/mp3_poly_mut.vvp sim/tb_tau_mp3_poly.v src/fpga/core/tau_mp3_poly.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/mp3_poly_mut.vvp | grep -q "^FAILED"; then echo "mutant killed: SEQ=$$q BUG=$$b"; else echo "MUTANT SURVIVED: SEQ=$$q BUG=$$b"; exit 1; fi; done; done

# B-1200: scripted protocol + randomized/edge equivalence of SEQ 0/1/2 with the integer model, clocks per slot, and mutants BUG 1-8 (incl. clear while busy)
test-rtl-mp3-poly-pipeline:
	$(PYTHON) sim/test_mp3_poly_pipeline.py

$(RTL_BUILD_DIR)/tb_flac_lpc.vvp: sim/tb_tau_flac_lpc.v src/fpga/core/tau_flac_lpc.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -I src/fpga/core -o $@ sim/tb_tau_flac_lpc.v src/fpga/core/tau_flac_lpc.sv

test-rtl-flac-lpc: $(RTL_BUILD_DIR)/tb_flac_lpc.vvp $(RTL_BUILD_DIR)/flac_lpc_vectors.txt
	$(VVP) $<

# each mutant MUST fail the bench (history index reversed, no shift, sign-extension dropped, one tap short, no history push)
test-rtl-flac-lpc-mutation: $(RTL_BUILD_DIR)/flac_lpc_vectors.txt
	@set -e; for b in 1 2 3 4 5; do \
	  $(IVERILOG) -g2012 -I src/fpga/core -Ptb_tau_flac_lpc.BUG=$$b -o $(RTL_BUILD_DIR)/flac_lpc_mut.vvp sim/tb_tau_flac_lpc.v src/fpga/core/tau_flac_lpc.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/flac_lpc_mut.vvp | grep -q "^FAILED"; then echo "mutant killed: BUG=$$b"; else echo "MUTANT SURVIVED: BUG=$$b"; exit 1; fi; done

# Cymo polyphase FIR resampler, 44100:48000 only (docs/specs/features/audio/CYMO_AUDIO_ENGINE.md section 15, B-467+):
# a new design, not a port -- sim/cymo_resamp_model.c IS the reference, independently cross-checked in
# Python by sim/test_cymo_resamp_model.py (this project's own "prove it twice, differently" discipline).
# Standalone unit, NOT yet wired into pcm_fifo.v/tau_soc.v.
CYMO_RESAMP_SRC = sim/tb_tau_cymo_resamp.v src/fpga/core/tau_cymo_resamp.sv src/fpga/core/tau_cymo_resamp_rom.svh
$(RTL_BUILD_DIR)/cymo_resamp_vectors.txt: sim/test_cymo_resamp_model.py sim/cymo_resamp_model.c tools/gen_cymo_resamp_rom.py | $(RTL_BUILD_DIR)
	$(PYTHON) sim/test_cymo_resamp_model.py

$(RTL_BUILD_DIR)/cymo_resamp_vectors18.txt: $(RTL_BUILD_DIR)/cymo_resamp_vectors.txt   # written by the same script run

$(RTL_BUILD_DIR)/tb_cymo_resamp.vvp: $(CYMO_RESAMP_SRC) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -I src/fpga/core -o $@ sim/tb_tau_cymo_resamp.v src/fpga/core/tau_cymo_resamp.sv

test-rtl-cymo-resamp: $(RTL_BUILD_DIR)/tb_cymo_resamp.vvp $(RTL_BUILD_DIR)/cymo_resamp_vectors.txt
	$(VVP) $<
	$(IVERILOG) -g2012 -I src/fpga/core -Ptb_tau_cymo_resamp.OUT_W=18 -o $(RTL_BUILD_DIR)/tb_cymo_resamp18.vvp sim/tb_tau_cymo_resamp.v src/fpga/core/tau_cymo_resamp.sv
	$(VVP) $(RTL_BUILD_DIR)/tb_cymo_resamp18.vvp +VEC=$(RTL_BUILD_DIR)/cymo_resamp_vectors18.txt

# each mutant MUST fail the bench (tap/history index reversed, no shift, sign-extension dropped, wrong phase step, pop_req never asserted)
test-rtl-cymo-resamp-mutation: $(RTL_BUILD_DIR)/cymo_resamp_vectors.txt
	@set -e; for b in 1 2 3 4 5; do \
	  $(IVERILOG) -g2012 -I src/fpga/core -Ptb_tau_cymo_resamp.BUG=$$b -o $(RTL_BUILD_DIR)/cymo_resamp_mut.vvp sim/tb_tau_cymo_resamp.v src/fpga/core/tau_cymo_resamp.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/cymo_resamp_mut.vvp | grep -q "^FAILED"; then echo "mutant killed: BUG=$$b"; else echo "MUTANT SURVIVED: BUG=$$b"; exit 1; fi; done
	@set -e; $(IVERILOG) -g2012 -I src/fpga/core -Ptb_tau_cymo_resamp.BUG=6 -Ptb_tau_cymo_resamp.OUT_W=18 -o $(RTL_BUILD_DIR)/cymo_resamp_mut6.vvp sim/tb_tau_cymo_resamp.v src/fpga/core/tau_cymo_resamp.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/cymo_resamp_mut6.vvp +VEC=$(RTL_BUILD_DIR)/cymo_resamp_vectors18.txt | grep -q "^FAILED"; then echo "mutant killed: BUG=6 (18-bit output clipped at 16 bits)"; else echo "MUTANT SURVIVED: BUG=6"; exit 1; fi

# B-527: the hand-off between the track-rate tick and the resampler, against the REAL resampler at the real clock ratio (a counting ramp, so a dropped or
# repeated input sample is a break in the pushed sequence). The mutant is the old tick-gated hand-off, which must fail.
CYMO_FEED_SRC = sim/tb_tau_cymo_feed.v src/fpga/core/tau_cymo_feed.sv src/fpga/core/tau_cymo_resamp.sv src/fpga/core/tau_cymo_resamp_rom.svh
$(RTL_BUILD_DIR)/tb_cymo_feed.vvp: $(CYMO_FEED_SRC) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -I src/fpga/core -o $@ sim/tb_tau_cymo_feed.v src/fpga/core/tau_cymo_feed.sv src/fpga/core/tau_cymo_resamp.sv

# B-741: the hardware PCM ring reader (gapless): behavioural PSRAM and FIFO, five mutants.
PCM_RING_SRC = sim/tb_tau_pcm_ring.v src/fpga/core/tau_pcm_ring.sv
$(RTL_BUILD_DIR)/tb_pcm_ring.vvp: $(PCM_RING_SRC) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $(PCM_RING_SRC)
test-rtl-pcm-ring: $(RTL_BUILD_DIR)/tb_pcm_ring.vvp
	$(VVP) $< | tee $(RTL_BUILD_DIR)/pcm_ring.out; grep -q "^PASSED" $(RTL_BUILD_DIR)/pcm_ring.out
test-rtl-pcm-ring-mutation: $(PCM_RING_SRC) | $(RTL_BUILD_DIR)
	@set -e; for b in 1 2 3 4 5 6; do \
	  $(IVERILOG) -g2012 -Ptb_tau_pcm_ring.BUG=$$b -o $(RTL_BUILD_DIR)/pcm_ring_mut.vvp $(PCM_RING_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/pcm_ring_mut.vvp | grep -q "^FAILED\|^the FIFO never\|MISMATCH"; then echo "mutant killed: BUG=$$b"; else echo "MUTANT SURVIVED: BUG=$$b"; exit 1; fi; done

test-rtl-cymo-feed: $(RTL_BUILD_DIR)/tb_cymo_feed.vvp
	$(VVP) $<

test-rtl-cymo-feed-mutation: $(CYMO_FEED_SRC) | $(RTL_BUILD_DIR)
	@set -e; $(IVERILOG) -g2012 -I src/fpga/core -Ptb_tau_cymo_feed.BUG=1 -o $(RTL_BUILD_DIR)/cymo_feed_mut.vvp sim/tb_tau_cymo_feed.v src/fpga/core/tau_cymo_feed.sv src/fpga/core/tau_cymo_resamp.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/cymo_feed_mut.vvp | grep -q "^FAILED"; then echo "mutant killed: BUG=1 (the old tick-gated hand-off)"; else echo "MUTANT SURVIVED: BUG=1"; exit 1; fi

# B-615: the hardware gain stage, replayed against the host model (which is itself proved equal to the shipped firmware gain), plus nine mutants.
GAIN_SRC = sim/tb_tau_gain_stage.v src/fpga/core/tau_gain_stage.sv
$(RTL_BUILD_DIR)/gain_vectors.txt: sim/test_cymo_gain_model.py tools/lab/cymo_gain_model.py | $(RTL_BUILD_DIR)
	$(PYTHON) sim/test_cymo_gain_model.py --vectors $@ >/dev/null
$(RTL_BUILD_DIR)/tb_gain_stage.vvp: $(GAIN_SRC) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -DBUGV=0 -o $@ $(GAIN_SRC)
test-rtl-gain-stage: $(RTL_BUILD_DIR)/tb_gain_stage.vvp $(RTL_BUILD_DIR)/gain_vectors.txt
	$(VVP) $< | grep -q "^PASS" && echo "PASSED: tb_tau_gain_stage"
test-rtl-gain-stage-mutation: $(GAIN_SRC) $(RTL_BUILD_DIR)/gain_vectors.txt | $(RTL_BUILD_DIR)
	@set -e; for b in 1 2 3 4 5 6 7 8 9; do $(IVERILOG) -g2012 -DBUGV=$$b -o $(RTL_BUILD_DIR)/gain_mut.vvp $(GAIN_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/gain_mut.vvp | grep -q "^FAIL"; then echo "mutant killed: tau_gain_stage BUG=$$b"; else echo "MUTANT SURVIVED: tau_gain_stage BUG=$$b"; exit 1; fi; done

# B-720: the gain stage with BOOST=1 (target up to 65535, saturating product), replayed against the model with boost, plus two boost-only mutants and the unity regression on BOOST=1.
$(RTL_BUILD_DIR)/gain_boost_vectors.txt: sim/test_cymo_gain_model.py tools/lab/cymo_gain_model.py | $(RTL_BUILD_DIR)
	$(PYTHON) sim/test_cymo_gain_model.py --boost-vectors $@ >/dev/null
test-rtl-gain-boost: $(GAIN_SRC) $(RTL_BUILD_DIR)/gain_boost_vectors.txt $(RTL_BUILD_DIR)/gain_vectors.txt | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -DBUGV=0 -DBOOSTV=1 -DVECF='"$(RTL_BUILD_DIR)/gain_boost_vectors.txt"' -o $(RTL_BUILD_DIR)/gain_boost.vvp $(GAIN_SRC)
	$(VVP) $(RTL_BUILD_DIR)/gain_boost.vvp | grep -q "^PASS" && echo "PASSED: tb_tau_gain_stage BOOST=1 (boost vectors)"
	$(IVERILOG) -g2012 -DBUGV=0 -DBOOSTV=1 -o $(RTL_BUILD_DIR)/gain_boost_u.vvp $(GAIN_SRC)
	$(VVP) $(RTL_BUILD_DIR)/gain_boost_u.vvp | grep -q "^PASS" && echo "PASSED: tb_tau_gain_stage BOOST=1 equals the shipped stage below unity (the shipped vectors)"
test-rtl-gain-boost-mutation: $(GAIN_SRC) $(RTL_BUILD_DIR)/gain_boost_vectors.txt | $(RTL_BUILD_DIR)
	@set -e; for b in 10 11; do $(IVERILOG) -g2012 -DBUGV=$$b -DBOOSTV=1 -DVECF='"$(RTL_BUILD_DIR)/gain_boost_vectors.txt"' -o $(RTL_BUILD_DIR)/gain_bmut.vvp $(GAIN_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/gain_bmut.vvp | grep -q "^FAIL"; then echo "mutant killed: tau_gain_stage BOOST=1 BUG=$$b"; else echo "MUTANT SURVIVED: tau_gain_stage BOOST=1 BUG=$$b"; exit 1; fi; done

# B-635: the Halcyon engine (tau_halcyon.sv), replayed against tools/lab/halcyon_engine_model.py at 16 and 24 bits, plus eight mutants.
HALCYON_SRC = sim/tb_tau_halcyon.v src/fpga/core/tau_halcyon.sv
$(RTL_BUILD_DIR)/halcyon_vectors_w%.txt: tools/lab/halcyon_engine_model.py | $(RTL_BUILD_DIR)
	$(PYTHON) tools/lab/halcyon_engine_model.py --vectors $@ --w $*
$(RTL_BUILD_DIR)/halcyon_vectors_wide18.txt: tools/lab/halcyon_engine_model.py | $(RTL_BUILD_DIR)
	$(PYTHON) tools/lab/halcyon_engine_model.py --vectors $@ --w 18 --wo 16 --ifb 0 --ofb 0
test-rtl-halcyon: $(HALCYON_SRC) $(RTL_BUILD_DIR)/halcyon_vectors_w16.txt $(RTL_BUILD_DIR)/halcyon_vectors_w24.txt $(RTL_BUILD_DIR)/halcyon_vectors_wide18.txt | $(RTL_BUILD_DIR)
	@set -e; for w in 16 24; do $(IVERILOG) -g2012 -DHW=$$w -o $(RTL_BUILD_DIR)/halcyon$$w.vvp $(HALCYON_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/halcyon$$w.vvp | grep -q "^PASS" && echo "PASSED: tb_tau_halcyon W=$$w"; done
	@set -e; $(IVERILOG) -g2012 -DHWI=18 -DHWO=16 -DHIFB=0 -DHOFB=0 '-DHVEC="$(RTL_BUILD_DIR)/halcyon_vectors_wide18.txt"' -o $(RTL_BUILD_DIR)/halcyon18.vvp $(HALCYON_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/halcyon18.vvp | grep -q "^PASS" && echo "PASSED: tb_tau_halcyon WI=18 (headroom) WO=16"
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/halcyon_tick.vvp sim/tb_halcyon_tick.v src/fpga/core/tau_halcyon.sv; \
	  $(VVP) $(RTL_BUILD_DIR)/halcyon_tick.vvp | grep -q "^PASS" && echo "PASSED: tb_halcyon_tick (48 kHz tick on the 66.667 MHz clock)"
test-rtl-halcyon-mutation: $(HALCYON_SRC) $(RTL_BUILD_DIR)/halcyon_vectors_w16.txt $(RTL_BUILD_DIR)/halcyon_vectors_wide18.txt | $(RTL_BUILD_DIR)
	@set -e; for b in 1 2 3 4 5 6 7 9; do $(IVERILOG) -g2012 -DHW=16 -DHBUG=$$b -o $(RTL_BUILD_DIR)/halcyon_mut.vvp $(HALCYON_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/halcyon_mut.vvp | grep -q "^FAIL"; then echo "mutant killed: tau_halcyon BUG=$$b"; else echo "MUTANT SURVIVED: tau_halcyon BUG=$$b"; exit 1; fi; done
	@set -e; for b in 11 12; do $(IVERILOG) -g2012 -Isrc/fpga/core -DHBUG=$$b -o $(RTL_BUILD_DIR)/halcyon_tick_mut.vvp sim/tb_halcyon_tick.v src/fpga/core/tau_halcyon.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/halcyon_tick_mut.vvp | grep -q "^FAIL"; then echo "mutant killed: tau_halcyon BUG=$$b (11 integer tick divider, 12 per-channel output update)"; else echo "MUTANT SURVIVED: tau_halcyon BUG=$$b"; exit 1; fi; done
	@set -e; for b in 6 10; do $(IVERILOG) -g2012 -DHWI=18 -DHWO=16 -DHIFB=0 -DHOFB=0 -DHBUG=$$b '-DHVEC="$(RTL_BUILD_DIR)/halcyon_vectors_wide18.txt"' -o $(RTL_BUILD_DIR)/halcyon_mut.vvp $(HALCYON_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/halcyon_mut.vvp | grep -q "^FAIL"; then echo "mutant killed (wide input): tau_halcyon BUG=$$b"; else echo "MUTANT SURVIVED (wide input): tau_halcyon BUG=$$b"; exit 1; fi; done

# B-639: the Halcyon MMIO glue in tau_soc.v, with the real CPU driving it (firmware sim/fw_halcyon/main.c, the audio output checked after each step).
HALCYON_SOC_SRC = sim/tb_halcyon_soc.v $(RTL_BUILD_DIR)/tau_soc_sim.v src/fpga/rtl/VexRiscv_Full.v src/fpga/core/pcm_fifo.v src/fpga/core/tau_halcyon.sv src/fpga/core/tau_sdram_addr_decode.sv src/fpga/core/tau_sdram_wb_adapter.sv src/fpga/core/tau_cdc_sync1.sv src/fpga/core/tau_clut_wr.sv src/fpga/core/tau_cymo_resamp.sv src/fpga/core/tau_cymo_feed.sv src/fpga/core/tau_pcm_ring.sv
test-rtl-halcyon-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_halcyon/main.c -o $(RTL_BUILD_DIR)/fw_halcyon.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_halcyon.elf $(RTL_BUILD_DIR)/fw_halcyon.bin
	@set -e; for wide in 0 1; do $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_halcyon_soc.WIDE=$$wide -o $(RTL_BUILD_DIR)/tb_halcyon_soc.vvp $(HALCYON_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_halcyon_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_halcyon.bin | tee $(RTL_BUILD_DIR)/halcyon_soc.log | tail -13; grep -q "^PASSED" $(RTL_BUILD_DIR)/halcyon_soc.log; done

# 0.9 goal 9.1: the crossfeed glue in tau_soc.v (CROSSFEED_ENABLE) with the real CPU (firmware sim/fw_crossfeed/main.c), behind the gain stage or the live resampler, each with and without the Halcyon engine;
# it also counts the crossfeed's ticks against the output samples. The mutant ticks at the track rate with the resampler live (the audio levels stay right, only the count sees it).
CROSSFEED_SOC_SRC = $(subst sim/tb_halcyon_soc.v,sim/tb_crossfeed_soc.v,$(HALCYON_SOC_SRC)) src/fpga/core/tau_crossfeed.sv
test-rtl-crossfeed:
	$(PYTHON) sim/test_crossfeed_rtl.py
test-rtl-crossfeed-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_crossfeed/main.c -o $(RTL_BUILD_DIR)/fw_crossfeed.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_crossfeed.elf $(RTL_BUILD_DIR)/fw_crossfeed.bin
	@set -e; for cfg in "0 0" "1 0" "0 1" "1 1"; do set -- $$cfg; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_crossfeed_soc.HAL=$$1 -Ptb_crossfeed_soc.CYMO=$$2 -o $(RTL_BUILD_DIR)/tb_crossfeed_soc.vvp $(CROSSFEED_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_crossfeed_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_crossfeed.bin | tee $(RTL_BUILD_DIR)/crossfeed_soc.log | tail -10; grep -q "^PASSED" $(RTL_BUILD_DIR)/crossfeed_soc.log; done
	sed 's/(cymo_busy_d & ~cymo_busy) : pcm_sample_tick/pcm_sample_tick : pcm_sample_tick/' $(RTL_BUILD_DIR)/tau_soc_sim.v > $(RTL_BUILD_DIR)/tau_soc_xfmut.v
	@if cmp -s $(RTL_BUILD_DIR)/tau_soc_sim.v $(RTL_BUILD_DIR)/tau_soc_xfmut.v; then echo "MUTANT NOT APPLIED: crossfeed tick source"; exit 1; fi
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_crossfeed_soc.CYMO=1 -o $(RTL_BUILD_DIR)/tb_crossfeed_soc_mut.vvp $(subst tau_soc_sim.v,tau_soc_xfmut.v,$(CROSSFEED_SOC_SRC)); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_crossfeed_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_crossfeed.bin > $(RTL_BUILD_DIR)/crossfeed_soc_mut.log; \
	  if grep -q "^PASSED" $(RTL_BUILD_DIR)/crossfeed_soc_mut.log; then echo "MUTANT SURVIVED: crossfeed tick at the track rate"; exit 1; else grep "FAIL" $(RTL_BUILD_DIR)/crossfeed_soc_mut.log; echo "mutant killed: crossfeed tick at the track rate"; fi

# 0.9: the 128 KiB nonvolatile slot probe (tau_slot_probe.sv, TAU_SLOT128): the RTL bench with a model of the Pocket's load and Quit, four boots, 3 mutants, then the decoder on the bench's file.
test-rtl-slot-probe:
	$(PYTHON) sim/test_slot_probe.py
	@set -e; for b in 1 2 3; do $(IVERILOG) -g2012 -Ptb_tau_slot_probe.BUG=$$b -o $(RTL_BUILD_DIR)/tb_slot_mut.vvp sim/tb_tau_slot_probe.v src/fpga/core/tau_slot_probe.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_slot_mut.vvp | grep -q "^PASSED"; then echo "MUTANT SURVIVED: tau_slot_probe BUG=$$b"; exit 1; else echo "mutant killed: tau_slot_probe BUG=$$b"; fi; done

# 0.9 R5: the 128 KiB user-state slot in PSRAM (tau_user_slot.sv, TAU_USERSLOT) behind the real PSRAM controller and the strict chip model: boot write, firmware access through the CPU window, Quit read-out
# with the prefetch (75 and 40 cycles per read), a jump; the cases of the review of 2026-12-24 (second delivery, read with the CPU running, re-read, short reset pulses, read at sleep);
# mutants 4 (prefetch overwrites a needed bank), 5 (a miss is reported as a hit), 6 (a miss restarts the prefetch at every strobe), 7 (a fetch launched as the reset begins is not dropped), 8 (block 0 has no store of its own),
# 9 (00A0 does not open the read phase), 10 (the file-loaded flag is not sticky), 11 (the slot gets no priority over a busy CPU at sleep). Each mutant runs the case that shows it (number:CASES below). The whole target is long (more than half an hour).
USERSLOT_SRC = sim/tb_tau_user_slot.v src/fpga/core/tau_user_slot.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_psram_probe.sv src/fpga/core/tau_psram_async.sv sim/psram_chip_model.v
test-rtl-user-slot: | $(RTL_BUILD_DIR)
	$(PYTHON) sim/test_userslot_probe.py
	@set -e; for cfg in "" "-Ptb_tau_user_slot.RGAP=40"; do $(IVERILOG) -g2012 $$cfg -o $(RTL_BUILD_DIR)/tb_user_slot.vvp $(USERSLOT_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_user_slot.vvp | tee $(RTL_BUILD_DIR)/user_slot.log | tail -6; grep -q "^PASSED" $(RTL_BUILD_DIR)/user_slot.log; done
	@set -e; for m in 4:0 5:0 6:0 7:8 8:4 9:16 10:1 11:16; do b=$${m%%:*}; $(IVERILOG) -g2012 -Ptb_tau_user_slot.BUG=$$b -Ptb_tau_user_slot.CASES=$${m##*:} -o $(RTL_BUILD_DIR)/tb_user_slot_mut.vvp $(USERSLOT_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_user_slot_mut.vvp | grep -q "^PASSED"; then echo "MUTANT SURVIVED: tau_user_slot BUG=$$b"; exit 1; else echo "mutant killed: tau_user_slot BUG=$$b"; fi; done

# Talos 2 T3: the status registers in tau_soc.v (R_FB_GO bit 1, 0x1B8/0x1BC/0x1C0) with the real CPU reading them (firmware sim/fw_gfxstat/main.c); swapped inputs (SWAP=1) must fail it.
GFXST_SOC_SRC = $(subst sim/tb_halcyon_soc.v,sim/tb_gfx_status_soc.v,$(HALCYON_SOC_SRC))
test-rtl-gfx-status-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_gfxstat/main.c -o $(RTL_BUILD_DIR)/fw_gfxstat.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_gfxstat.elf $(RTL_BUILD_DIR)/fw_gfxstat.bin
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_gfx_status_soc.vvp $(GFXST_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_gfx_status_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_gfxstat.bin | tee $(RTL_BUILD_DIR)/gfx_status_soc.log | tail -14; grep -q "^PASSED" $(RTL_BUILD_DIR)/gfx_status_soc.log
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_gfx_status_soc.SWAP=1 -o $(RTL_BUILD_DIR)/tb_gfx_status_soc_mut.vvp $(GFXST_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_gfx_status_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_gfxstat.bin | grep -q "^FAIL"; then echo "mutant killed: fence/underflow swapped"; else echo "MUTANT SURVIVED: swapped inputs"; exit 1; fi

# Docked 16:9: the picture-width bits, the 20-bit framebuffer address and the 11-bit blit strides of tau_soc (WIDE_DRAW), read and written by the real CPU; without the parameter the same firmware must fail.
test-rtl-wide-regs-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -DWIDE -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_gfxstat/main.c -o $(RTL_BUILD_DIR)/fw_widereg.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_widereg.elf $(RTL_BUILD_DIR)/fw_widereg.bin
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_gfx_status_soc.WIDE=1 -o $(RTL_BUILD_DIR)/tb_widereg.vvp $(GFXST_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_widereg.vvp +ROM=$(RTL_BUILD_DIR)/fw_widereg.bin | tee $(RTL_BUILD_DIR)/widereg.log | tail -14; grep -q "^PASSED" $(RTL_BUILD_DIR)/widereg.log
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_gfx_status_soc.WIDE=0 -o $(RTL_BUILD_DIR)/tb_widereg_mut.vvp $(GFXST_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_widereg_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_widereg.bin > $(RTL_BUILD_DIR)/widereg_mut.log 2>&1 || true; \
	  if grep -q "FAIL" $(RTL_BUILD_DIR)/widereg_mut.log; then echo "mutant killed: no wide registers"; else echo "MUTANT SURVIVED: no wide registers"; exit 1; fi

# Pack watchdog (docs/specs/features/meters/PACK_WATCHDOG_PLAN.md, W1): tau_wdog.sv against its contract (directed cases + 200,000 random cycles vs a reference model); every mutant must be killed.
# The host side of the debug port (tools/dbg/pocket_dbg.py): packing and decoding checked against the real RTL.
test-dbg-tools:
	$(PYTHON) sim/test_dbg_tools.py

DBG_WATCH_MUTANTS = MUT_FIRE_ON_REQ MUT_FIRE_ON_READ MUT_NO_BYTE_MERGE MUT_ADR_LOW_BITS
# Watch-store capture (last value stored to up to 4 CPU addresses, for reading firmware counters over ISSP; TAU_DBG_PORT only): directed + random with wait states; every mutant must FAIL it.
test-rtl-dbg-watch:
	@mkdir -p $(RTL_BUILD_DIR)
	@set -e; $(IVERILOG) -g2012 -o $(RTL_BUILD_DIR)/tb_dbg_watch.vvp sim/tb_dbg_watch.sv src/fpga/core/tau_dbg_watch.sv; \
	  $(VVP) $(RTL_BUILD_DIR)/tb_dbg_watch.vvp | tee $(RTL_BUILD_DIR)/dbg_watch.log | tail -3; grep -q "^PASSED" $(RTL_BUILD_DIR)/dbg_watch.log
	@set -e; for m in $(DBG_WATCH_MUTANTS); do $(IVERILOG) -g2012 -D$$m -o $(RTL_BUILD_DIR)/tb_dbg_watch_mut.vvp sim/tb_dbg_watch.sv src/fpga/core/tau_dbg_watch.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_dbg_watch_mut.vvp | grep -q "^FAIL"; then echo "mutant killed: $$m"; else echo "MUTANT SURVIVED: $$m"; exit 1; fi; done

DBG_PORT_MUTANTS = MUT_OVR_IGNORES_ENABLE MUT_OVR_REPLACES MUT_BUSY_COUNTS_ALWAYS MUT_UNDER_LEVEL
# Debug port (pad override + counters for the automated Pocket tests, TAU_DBG_PORT only): directed + random against a model; every mutant must FAIL it.
test-rtl-dbg-port:
	@mkdir -p $(RTL_BUILD_DIR)
	@set -e; $(IVERILOG) -g2012 -o $(RTL_BUILD_DIR)/tb_dbg_port.vvp sim/tb_dbg_port.sv src/fpga/core/tau_dbg_port.sv; \
	  $(VVP) $(RTL_BUILD_DIR)/tb_dbg_port.vvp | tee $(RTL_BUILD_DIR)/dbg_port.log | tail -3; grep -q "^PASSED" $(RTL_BUILD_DIR)/dbg_port.log
	@set -e; for m in $(DBG_PORT_MUTANTS); do $(IVERILOG) -g2012 -D$$m -o $(RTL_BUILD_DIR)/tb_dbg_port_mut.vvp sim/tb_dbg_port.sv src/fpga/core/tau_dbg_port.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_dbg_port_mut.vvp | grep -q "^FAIL"; then echo "mutant killed: $$m"; else echo "MUTANT SURVIVED: $$m"; exit 1; fi; done

WDOG_MUTANTS = MUT_ACK_NOOP MUT_REARM_NOLOAD MUT_DISARM_KEEP MUT_DISARM_CLEARS_EXPIRED MUT_IRQ_PULSE MUT_ARM_LOSES_RACE
test-rtl-wdog:
	@mkdir -p $(RTL_BUILD_DIR)
	@set -e; $(IVERILOG) -g2012 -o $(RTL_BUILD_DIR)/tb_wdog.vvp sim/tb_wdog.sv src/fpga/core/tau_wdog.sv; \
	  $(VVP) $(RTL_BUILD_DIR)/tb_wdog.vvp | tee $(RTL_BUILD_DIR)/wdog.log | tail -3; grep -q "^PASSED" $(RTL_BUILD_DIR)/wdog.log
	@set -e; for m in $(WDOG_MUTANTS); do $(IVERILOG) -g2012 -D$$m -o $(RTL_BUILD_DIR)/tb_wdog_mut.vvp sim/tb_wdog.sv src/fpga/core/tau_wdog.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_wdog_mut.vvp | grep -q "^FAIL"; then echo "mutant killed: $$m"; else echo "MUTANT SURVIVED: $$m"; exit 1; fi; done

# Pack watchdog on the real CPU (W2): tau_soc + VexRiscv + sim/fw_wdog linked with the PRODUCTION start-up and trap code (fw2/platform/start.S). Each start.S mutant (sim/wdog_start_mutants.py) and the cut
# interrupt line must FAIL it.
WDOG_SOC_SRC = $(subst sim/tb_halcyon_soc.v,sim/tb_wdog_soc.v,$(HALCYON_SOC_SRC)) src/fpga/core/tau_wdog.sv
RVGCC = $(RV_BIN)/riscv-none-elf-gcc
RVOBJ = $(RV_BIN)/riscv-none-elf-objcopy
WDOG_FW_FLAGS = -march=rv32im_zicsr -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -Wl,--defsym=_stack_size=512 -T sim/fw_ifetch/link.ld
test-rtl-wdog-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RVGCC) $(WDOG_FW_FLAGS) fw2/platform/start.S sim/fw_wdog/main.c -o $(RTL_BUILD_DIR)/fw_wdog.elf
	$(RVOBJ) -O binary $(RTL_BUILD_DIR)/fw_wdog.elf $(RTL_BUILD_DIR)/fw_wdog.bin
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_wdog_soc.vvp $(WDOG_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_wdog_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_wdog.bin | tee $(RTL_BUILD_DIR)/wdog_soc.log | tail -18; grep -q "^PASSED" $(RTL_BUILD_DIR)/wdog_soc.log
	@set -e; for n in $$($(PYTHON) sim/wdog_start_mutants.py fw2/platform/start.S $(RTL_BUILD_DIR)/wdog_mut); do \
	  $(RVGCC) $(WDOG_FW_FLAGS) $(RTL_BUILD_DIR)/wdog_mut/start_$$n.S sim/fw_wdog/main.c -o $(RTL_BUILD_DIR)/fw_wdog_mut.elf; $(RVOBJ) -O binary $(RTL_BUILD_DIR)/fw_wdog_mut.elf $(RTL_BUILD_DIR)/fw_wdog_mut.bin; \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_wdog_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_wdog_mut.bin | grep -q "^PASSED"; then echo "MUTANT SURVIVED: $$n"; exit 1; else echo "mutant killed: $$n"; fi; done
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_wdog_soc.MUT_RTL=1 -o $(RTL_BUILD_DIR)/tb_wdog_soc_mut.vvp $(WDOG_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_wdog_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_wdog.bin | grep -q "^PASSED"; then echo "MUTANT SURVIVED: interrupt line cut"; exit 1; else echo "mutant killed: interrupt line cut"; fi

# The writable Latin-1 font memory (sim/tb_font_ram.v through the real tau_gfx, compared with tools/host/blit_reference.py; three mutation hooks must make it differ)
test-rtl-font-ram:
	$(PYTHON) sim/test_font_ram.py

# The font memory registers in tau_soc.v (FONT_CTRL/IDX/DATA) with the real CPU driving them (firmware sim/fw_font/main.c, sim/tb_font_soc.v checks the verdicts and the write port); two mutation hooks must fail it.
FONT_SOC_SRC = $(subst sim/tb_halcyon_soc.v,sim/tb_font_soc.v,$(HALCYON_SOC_SRC))
test-rtl-font-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_font/main.c -o $(RTL_BUILD_DIR)/fw_font.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_font.elf $(RTL_BUILD_DIR)/fw_font.bin
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_font_soc.vvp $(FONT_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_font_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_font.bin | tee $(RTL_BUILD_DIR)/font_soc.log | tail -14; grep -q "^PASSED" $(RTL_BUILD_DIR)/font_soc.log
	@set -e; for b in BUG_FONT_NO_INC BUG_FONT_NO_GEN BUG_FONT_NO_STAR_WIN; do $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_font_soc.$$b=1 -o $(RTL_BUILD_DIR)/tb_font_soc_mut.vvp $(FONT_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_font_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_font.bin | grep -q "^FAIL"; then echo "mutant killed: $$b"; else echo "MUTANT SURVIVED: $$b"; exit 1; fi; done

# The audio statistics registers in tau_soc.v (STATS_CTL/IDX/DATA) with the real CPU driving them (firmware sim/fw_stats/main.c; sim/tb_stats_soc.v forces eight known samples into the block's tap); the block left out (ENABLE=0) must fail it.
STATS_SOC_SRC = $(subst sim/tb_halcyon_soc.v,sim/tb_stats_soc.v,$(HALCYON_SOC_SRC)) src/fpga/core/tau_audio_stats.sv
test-rtl-stats-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_stats/main.c -o $(RTL_BUILD_DIR)/fw_stats.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_stats.elf $(RTL_BUILD_DIR)/fw_stats.bin
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_stats_soc.vvp $(STATS_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_stats_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_stats.bin | tee $(RTL_BUILD_DIR)/stats_soc.log | tail -16; grep -q "^PASSED" $(RTL_BUILD_DIR)/stats_soc.log
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_stats_soc.ENABLE=0 -o $(RTL_BUILD_DIR)/tb_stats_soc_mut.vvp $(STATS_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_stats_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_stats.bin | grep -q "^FAIL"; then echo "mutant killed: block not built"; else echo "MUTANT SURVIVED: block not built"; exit 1; fi

# B-653: the stereo pair invariant through the real tau_soc audio path and the real sound_i2s writer (sim/tb_audio_pair.v, firmware sim/fw_audiopair/main.c), in six configurations; the
# bench's own mutant (-DTORN=1, the right channel a clock late) must FAIL.
AUDIO_PAIR_SRC = sim/tb_audio_pair.v $(RTL_BUILD_DIR)/tau_soc_sim.v src/fpga/rtl/VexRiscv_Full.v src/fpga/core/pcm_fifo.v src/fpga/core/tau_halcyon.sv src/fpga/core/tau_sdram_addr_decode.sv src/fpga/core/tau_sdram_wb_adapter.sv src/fpga/core/tau_cdc_sync1.sv src/fpga/core/tau_clut_wr.sv src/fpga/core/tau_cymo_resamp.sv src/fpga/core/tau_cymo_feed.sv src/fpga/core/tau_pcm_ring.sv src/fpga/core/tau_gain_stage.sv $(RTL_BUILD_DIR)/sound_i2s_sim.v src/fpga/core/sync_fifo.v
# Icarus rejects sound_i2s.v's unused negative-repeat branch ({(15 - CHANNEL_WIDTH){1'b0}} with a 16-bit channel); the copy changes nothing for CHANNEL_WIDTH 16 (as sim/test_cymo_i2s_rate.py).
$(RTL_BUILD_DIR)/sound_i2s_sim.v: src/fpga/core/sound_i2s.v | $(RTL_BUILD_DIR)
	$(PYTHON) -c "import sys;s=open(sys.argv[1]).read();open(sys.argv[2],'w').write(s.replace(\"{(15 - CHANNEL_WIDTH){1'b0}}\",\"{((CHANNEL_WIDTH < 15) ? (15 - CHANNEL_WIDTH) : 1){1'b0}}\"))" $< $@
test-rtl-audio-pair: $(RTL_BUILD_DIR)/tau_soc_sim.v $(RTL_BUILD_DIR)/sound_i2s_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_audiopair/main.c -o $(RTL_BUILD_DIR)/fw_audiopair.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_audiopair.elf $(RTL_BUILD_DIR)/fw_audiopair.bin
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Isim -o $(RTL_BUILD_DIR)/tb_audio_pair.vvp $(AUDIO_PAIR_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_audio_pair.vvp +ROM=$(RTL_BUILD_DIR)/fw_audiopair.bin | tee $(RTL_BUILD_DIR)/audio_pair.log | tail -9; grep -q "^PASSED" $(RTL_BUILD_DIR)/audio_pair.log
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Isim -Ptb_audio_pair.TORN=1 -o $(RTL_BUILD_DIR)/tb_audio_pair_torn.vvp $(AUDIO_PAIR_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_audio_pair_torn.vvp +ROM=$(RTL_BUILD_DIR)/fw_audiopair.bin | grep -q "^FAILED"; then echo "mutant killed: a right channel one clock late is caught"; else echo "MUTANT SURVIVED: tb_audio_pair TORN=1"; exit 1; fi

test-rtl-audio-stats: $(RTL_BUILD_DIR)/tb_tau_audio_stats.vvp
	$(VVP) $< | tee $(RTL_BUILD_DIR)/audio_stats.log | grep -q "^PASSED" || { cat $(RTL_BUILD_DIR)/audio_stats.log; exit 1; }
	@echo "tau_audio_stats: PASSED"

$(RTL_BUILD_DIR)/tb_tau_audio_stats.vvp: sim/tb_tau_audio_stats.v src/fpga/core/tau_audio_stats.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-audio-stats-mutation: sim/tb_tau_audio_stats.v src/fpga/core/tau_audio_stats.sv | $(RTL_BUILD_DIR)
	@set -e; for b in 1 2 3 4; do $(IVERILOG) -g2012 -Ptb_tau_audio_stats.BUGP=$$b -o $(RTL_BUILD_DIR)/audio_stats_mut.vvp $^; \
	  if $(VVP) $(RTL_BUILD_DIR)/audio_stats_mut.vvp | grep -q "^FAIL"; then echo "mutant killed: tau_audio_stats BUG=$$b"; else echo "MUTANT SURVIVED: tau_audio_stats BUG=$$b"; exit 1; fi; done

test-rtl-wave-meter: $(RTL_BUILD_DIR)/tb_tau_wave_meter.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_wave_meter.vvp: sim/tb_tau_wave_meter.v src/fpga/core/tau_wave_meter.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

# B-575: the CLUT write port (R_CLUT_IDX / R_CLUT_DATA) as a testable module; the mutant (the old inline behaviour) must FAIL.
$(RTL_BUILD_DIR)/tb_tau_clut_wr.vvp: sim/tb_tau_clut_wr.v src/fpga/core/tau_clut_wr.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ sim/tb_tau_clut_wr.v src/fpga/core/tau_clut_wr.sv

$(RTL_BUILD_DIR)/tb_tau_clut_wr_mut.vvp: sim/tb_tau_clut_wr.v src/fpga/core/tau_clut_wr.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -Ptb_tau_clut_wr.BUG=1 -o $@ sim/tb_tau_clut_wr.v src/fpga/core/tau_clut_wr.sv

test-rtl-clut-wr: $(RTL_BUILD_DIR)/tb_tau_clut_wr.vvp
	$(VVP) $< | tee $(RTL_BUILD_DIR)/clut_wr.log; grep -q '^PASSED' $(RTL_BUILD_DIR)/clut_wr.log

test-rtl-clut-wr-mutation: $(RTL_BUILD_DIR)/tb_tau_clut_wr_mut.vvp
	@$(VVP) $< > $(RTL_BUILD_DIR)/clut_wr_mut.log; if grep -q '^FAILED' $(RTL_BUILD_DIR)/clut_wr_mut.log; then echo "mutant (old inline CLUT address) caught"; else echo "MUTANT NOT CAUGHT"; cat $(RTL_BUILD_DIR)/clut_wr_mut.log; exit 1; fi

test-rtl-vs-counter: $(RTL_BUILD_DIR)/tb_tau_vs_counter.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_vs_counter.vvp: sim/tb_tau_vs_counter.v src/fpga/core/tau_vs_counter.sv src/fpga/core/tau_cdc_sync1.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-cdc-sync1: $(RTL_BUILD_DIR)/tb_tau_cdc_sync1.vvp
	$(VVP) $<

# ---- Phase G RAM-shrink: main RAM's two-region split (docs/PHASE_F_SPEC.md section 4/4.1) ----
$(RTL_BUILD_DIR)/tb_tau_main_ram.vvp: sim/tb_tau_main_ram.v src/fpga/core/tau_main_ram.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-main-ram: $(RTL_BUILD_DIR)/tb_tau_main_ram.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_sdram_addr_decode.vvp: sim/tb_tau_sdram_addr_decode.v src/fpga/core/tau_sdram_addr_decode.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-sdram-decode: $(RTL_BUILD_DIR)/tb_tau_sdram_addr_decode.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_sdram_wb_adapter.vvp: sim/tb_tau_sdram_wb_adapter.v src/fpga/core/tau_sdram_wb_adapter.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-sdram-wb-adapter: $(RTL_BUILD_DIR)/tb_tau_sdram_wb_adapter.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_sdram_bridge_mux.vvp: sim/tb_tau_sdram_bridge_mux.v src/fpga/core/tau_sdram_bridge_mux.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-sdram-bridge-mux: $(RTL_BUILD_DIR)/tb_tau_sdram_bridge_mux.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_sdram_phase2_path.vvp: sim/tb_tau_sdram_phase2_path.v src/fpga/core/tau_sdram_addr_decode.sv src/fpga/core/tau_sdram_wb_adapter.sv src/fpga/core/tau_sdram_bridge_mux.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ $^

test-rtl-sdram-phase2-path: $(RTL_BUILD_DIR)/tb_tau_sdram_phase2_path.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_sdram_cpu_window_probe.vvp: sim/tb_tau_sdram_cpu_window_probe.v src/fpga/core/tau_sdram_cpu_window_probe.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -s tb_tau_sdram_cpu_window_probe -o $@ $^

test-rtl-sdram-cpu-window-probe: $(RTL_BUILD_DIR)/tb_tau_sdram_cpu_window_probe.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_sdram_cpu_return_probe.vvp: sim/tb_tau_sdram_cpu_return_probe.v src/fpga/core/tau_sdram_cpu_window_probe.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -s tb_tau_sdram_cpu_return_probe -o $@ $^

test-rtl-sdram-cpu-return-probe: $(RTL_BUILD_DIR)/tb_tau_sdram_cpu_return_probe.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_sdram_adapter_return_probe.vvp: sim/tb_tau_sdram_adapter_return_probe.v src/fpga/core/tau_sdram_cpu_window_probe.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -s tb_tau_sdram_adapter_return_probe -o $@ $^

test-rtl-sdram-adapter-return-probe: $(RTL_BUILD_DIR)/tb_tau_sdram_adapter_return_probe.vvp
	$(VVP) $<

$(RTL_BUILD_DIR)/tb_tau_sdram_mux_return_probe.vvp: sim/tb_tau_sdram_mux_return_probe.v src/fpga/core/tau_sdram_cpu_window_probe.sv | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -s tb_tau_sdram_mux_return_probe -o $@ $^

test-rtl-sdram-mux-return-probe: $(RTL_BUILD_DIR)/tb_tau_sdram_mux_return_probe.vvp
	$(VVP) $<

# ---- PSRAM (P0/P1): idle-pin static check, controller, bus regression, mutations
PSRAM_SRC = src/fpga/core/tau_clut_wr.sv src/fpga/core/tau_psram_async.sv src/fpga/core/tau_psram_bus.sv sim/psram_chip_model.v

test-rtl-psram-idle:
	$(PYTHON) tools/check_psram_idle.py

$(RTL_BUILD_DIR)/tb_tau_psram_async.vvp: sim/tb_tau_psram_async.v $(PSRAM_SRC) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ sim/tb_tau_psram_async.v $(PSRAM_SRC)

test-rtl-psram-async: $(RTL_BUILD_DIR)/tb_tau_psram_async.vvp
	$(VVP) $< | tail -4 | tee $(RTL_BUILD_DIR)/psram_async.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/psram_async.log
	$(IVERILOG) -g2012 -Ptb_tau_psram_async.IO_NS=15.0 -o $(RTL_BUILD_DIR)/tb_tau_psram_async_io.vvp sim/tb_tau_psram_async.v $(PSRAM_SRC)
	$(VVP) $(RTL_BUILD_DIR)/tb_tau_psram_async_io.vvp | tail -4 | tee $(RTL_BUILD_DIR)/psram_async_io.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/psram_async_io.log

$(RTL_BUILD_DIR)/tb_tau_psram_wb_return_regression.vvp: sim/tb_tau_psram_wb_return_regression.v $(PSRAM_SRC) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ sim/tb_tau_psram_wb_return_regression.v $(PSRAM_SRC)

test-rtl-psram-wb-return: $(RTL_BUILD_DIR)/tb_tau_psram_wb_return_regression.vvp
	$(VVP) $< | tail -4 | tee $(RTL_BUILD_DIR)/psram_wb.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/psram_wb.log
	$(IVERILOG) -g2012 -Ptb_tau_psram_wb_return_regression.GUARD_ERR=0 -o $(RTL_BUILD_DIR)/tb_tau_psram_wb_guard_ack.vvp sim/tb_tau_psram_wb_return_regression.v $(PSRAM_SRC)
	$(VVP) $(RTL_BUILD_DIR)/tb_tau_psram_wb_guard_ack.vvp | tail -4 | tee $(RTL_BUILD_DIR)/psram_wb_ack.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/psram_wb_ack.log

# Each mutant MUST fail; a mutant that passes means the tests are toothless.
test-rtl-psram-mutation: | $(RTL_BUILD_DIR)
	@set -e; \
	run() { $(IVERILOG) -g2012 $$1 -o $(RTL_BUILD_DIR)/psram_mut.vvp $$2 $(PSRAM_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/psram_mut.vvp | grep -q "^FAILED"; then echo "mutant killed: $$1"; \
	  else echo "MUTANT SURVIVED: $$1"; exit 1; fi; }; \
	run -Ptb_tau_psram_async.T_ACC=4 sim/tb_tau_psram_async.v; \
	run -Ptb_tau_psram_async.T_ACC=6 sim/tb_tau_psram_async.v; \
	run -Ptb_tau_psram_async.T_ACC=7 sim/tb_tau_psram_async.v; \
	run "-Ptb_tau_psram_async.T_ACC=8 -Ptb_tau_psram_async.IO_NS=15.0" sim/tb_tau_psram_async.v; \
	run -Ptb_tau_psram_wb_return_regression.REL_CYC=1 sim/tb_tau_psram_wb_return_regression.v; \
	run -Ptb_tau_psram_wb_return_regression.MUT_EARLY_ACK=1 sim/tb_tau_psram_wb_return_regression.v

# ---- PSRAM P2: mailbox test, and the real firmware on the real CPU -----------
$(RTL_BUILD_DIR)/tb_tau_psram_probe.vvp: sim/tb_tau_psram_probe.v src/fpga/core/tau_psram_probe.sv $(PSRAM_SRC) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $@ sim/tb_tau_psram_probe.v src/fpga/core/tau_psram_probe.sv $(PSRAM_SRC)

test-rtl-psram-probe: $(RTL_BUILD_DIR)/tb_tau_psram_probe.vvp
	$(VVP) $< | tail -3 | tee $(RTL_BUILD_DIR)/psram_probe.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/psram_probe.log
	$(IVERILOG) -g2012 -Ptb_tau_psram_probe.WD=8 -o $(RTL_BUILD_DIR)/tb_tau_psram_probe_wd8.vvp sim/tb_tau_psram_probe.v src/fpga/core/tau_psram_probe.sv $(PSRAM_SRC)
	$(VVP) $(RTL_BUILD_DIR)/tb_tau_psram_probe_wd8.vvp | tail -3 | tee $(RTL_BUILD_DIR)/psram_probe_wd8.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/psram_probe_wd8.log

$(RTL_BUILD_DIR)/tau_soc_sim.v: src/fpga/core/tau_soc.v src/fpga/core/tau_sync_block.vh sim/make_soc_sim.py | $(RTL_BUILD_DIR)
	$(PYTHON) sim/make_soc_sim.py $< $@

# test-rtl-psram-fw is retired (B-1312): its ROM was the psram-diag-sim variant of the old player (fw/psram_diag.c, fw/build.sh), which is gone and has no
# Player 2 counterpart. The real CPU on the PSRAM controller and the strict chip model stays covered by test-rtl-psram-ifetch and test-rtl-pcm-ring-soc (their own
# small ROMs under sim/fw_*); the bench and its record checker are kept in archive/fw-old-player/sim/ (tb_psram_fw.v, check_psram_fw_record.py).

# Phase G2: real CPU executing code from PSRAM through the instruction alias, sharing the controller with the data window.
# Also builds without the feature (the firmware must then report NOFEATURE, proving the netlist is inert).
PSRAM_IFETCH_SRC = sim/tb_psram_ifetch.v $(RTL_BUILD_DIR)/tau_soc_sim.v src/fpga/rtl/VexRiscv_Full.v src/fpga/core/pcm_fifo.v src/fpga/core/tau_sdram_addr_decode.sv src/fpga/core/tau_sdram_wb_adapter.sv src/fpga/core/tau_psram_probe.sv src/fpga/core/tau_cdc_sync1.sv $(PSRAM_SRC)
# B-741: the PCM ring reader end to end (real CPU, tau_soc, arbiter, PSRAM controller and chip model).
PCM_RING_SOC_SRC = sim/tb_pcm_ring_soc.v $(RTL_BUILD_DIR)/tau_soc_sim.v src/fpga/rtl/VexRiscv_Full.v src/fpga/core/pcm_fifo.v src/fpga/core/tau_sdram_addr_decode.sv src/fpga/core/tau_sdram_wb_adapter.sv src/fpga/core/tau_psram_probe.sv src/fpga/core/tau_cdc_sync1.sv src/fpga/core/tau_pcm_ring.sv $(PSRAM_SRC)
test-rtl-pcm-ring-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_pcmring/main.c -o $(RTL_BUILD_DIR)/fw_pcmring.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_pcmring.elf $(RTL_BUILD_DIR)/fw_pcmring.bin
	$(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_pcm_ring_soc.vvp $(PCM_RING_SOC_SRC)
	$(VVP) $(RTL_BUILD_DIR)/tb_pcm_ring_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_pcmring.bin | tee $(RTL_BUILD_DIR)/pcm_ring_soc.log | tail -12; grep -q "^PASSED" $(RTL_BUILD_DIR)/pcm_ring_soc.log
	$(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_pcm_ring_soc.RING=0 -o $(RTL_BUILD_DIR)/tb_pcm_ring_soc_off.vvp $(PCM_RING_SOC_SRC)
	$(VVP) $(RTL_BUILD_DIR)/tb_pcm_ring_soc_off.vvp +ROM=$(RTL_BUILD_DIR)/fw_pcmring.bin | tail -4 | tee $(RTL_BUILD_DIR)/pcm_ring_soc_off.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/pcm_ring_soc_off.log
test-rtl-psram-ifetch: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_ifetch/main.c -o $(RTL_BUILD_DIR)/fw_ifetch.elf
	$(RV_BIN)/riscv-none-elf-objcopy -O binary $(RTL_BUILD_DIR)/fw_ifetch.elf $(RTL_BUILD_DIR)/fw_ifetch.bin
	$(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_psram_ifetch.vvp $(PSRAM_IFETCH_SRC)
	$(VVP) $(RTL_BUILD_DIR)/tb_psram_ifetch.vvp +ROM=$(RTL_BUILD_DIR)/fw_ifetch.bin | tee $(RTL_BUILD_DIR)/psram_ifetch.log | tail -30; grep -q "^PASSED" $(RTL_BUILD_DIR)/psram_ifetch.log
	$(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_psram_ifetch.IFETCH=0 -Ptb_psram_ifetch.EXPECT_NOFEATURE=1 -o $(RTL_BUILD_DIR)/tb_psram_ifetch_off.vvp $(PSRAM_IFETCH_SRC)
	$(VVP) $(RTL_BUILD_DIR)/tb_psram_ifetch_off.vvp +ROM=$(RTL_BUILD_DIR)/fw_ifetch.bin | tail -4 | tee $(RTL_BUILD_DIR)/psram_ifetch_off.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/psram_ifetch_off.log

# Talos 2 T5 (D-T07, D-T20): the clean-room scanout against a FROZEN trace. The oracle it was once compared with is deleted (the replacement is Pocket-confirmed, DEV 198); the bench keeps the same
# random stimulus on three unrelated clocks, folds every output into a 64-bit trace hash per clock domain and compares it with sim/golden/scanout_trace.txt (recorded from the oracle, same seeds);
# then twelve BUG_* mutants of tau_scanout (seed 3), each of which must change the trace (a survivor fails the target).
SCANOUT_TRACE_SRC = sim/tb_tau_scanout_trace.v src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/tau_cdc_gray_ctr.sv
SCANOUT_GOLDEN = sim/golden/scanout_trace.txt
SCANOUT_SEEDS ?= 1 2 3
SCANOUT_MUTANTS ?= 1 2 3 4 5 6 7 8 9 10 11 12
test-rtl-scanout-trace: $(SCANOUT_TRACE_SRC) $(SCANOUT_GOLDEN) | $(RTL_BUILD_DIR)
	$(IVERILOG) -g2012 -o $(RTL_BUILD_DIR)/scanout_trace.vvp $(SCANOUT_TRACE_SRC)
	@set -e; for sd in $(SCANOUT_SEEDS); do \
	  g=$$(awk -v s=$$sd '$$1==s {print "+gvid=" $$2 " +gsys=" $$3}' $(SCANOUT_GOLDEN)); test -n "$$g" || { echo "no golden line for seed $$sd"; exit 1; }; \
	  ( $(VVP) $(RTL_BUILD_DIR)/scanout_trace.vvp +seed=$$sd $$g > $(RTL_BUILD_DIR)/scanout_trace_$$sd.out ) & done; wait; \
	for sd in $(SCANOUT_SEEDS); do cat $(RTL_BUILD_DIR)/scanout_trace_$$sd.out; \
	  grep -q "^PASSED" $(RTL_BUILD_DIR)/scanout_trace_$$sd.out || { echo "SCANOUT TRACE FAILED: seed $$sd"; exit 1; }; done
	@set -e; g=$$(awk '$$1==3 {print "+gvid=" $$2 " +gsys=" $$3}' $(SCANOUT_GOLDEN)); for b in $(SCANOUT_MUTANTS); do \
	  $(IVERILOG) -g2012 -Ptb_tau_scanout_trace.BUG=$$b -o $(RTL_BUILD_DIR)/scanout_tmut_$$b.vvp $(SCANOUT_TRACE_SRC); done; \
	for b in $(SCANOUT_MUTANTS); do \
	  ( $(VVP) $(RTL_BUILD_DIR)/scanout_tmut_$$b.vvp +seed=3 $$g > $(RTL_BUILD_DIR)/scanout_tmut_$$b.out ) & done; wait; \
	for b in $(SCANOUT_MUTANTS); do \
	  if grep -q "^FAILED" $(RTL_BUILD_DIR)/scanout_tmut_$$b.out; then echo "mutant killed: BUG=$$b"; \
	  else echo "MUTANT SURVIVED: BUG=$$b"; exit 1; fi; done
	@echo "test-rtl-scanout-trace: PASSED"

# ---- Docked 16:9 scanout (R2, B-1425): tau_scanout_wide (640 x 360, 800 x 500 at 24 MHz) against an engine model that writes a known pattern per line and column; the late engine must be counted; eight BUG_* mutants must FAIL ----
SCANOUT_WIDE_SRC = sim/tb_tau_scanout_wide.v src/fpga/core/tau_scanout_wide.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/tau_cdc_gray_ctr.sv
test-rtl-scanout-wide: | $(RTL_BUILD_DIR)
	@set -e; $(IVERILOG) -g2012 -o $(RTL_BUILD_DIR)/tb_so_wide.vvp $(SCANOUT_WIDE_SRC); $(IVERILOG) -g2012 -Ptb_tau_scanout_wide.LATE=1 -o $(RTL_BUILD_DIR)/tb_so_wide_late.vvp $(SCANOUT_WIDE_SRC); \
	for b in 1 2 3 4 5 6 7 8; do $(IVERILOG) -g2012 -Ptb_tau_scanout_wide.BUG=$$b -o $(RTL_BUILD_DIR)/tb_so_wide_m$$b.vvp $(SCANOUT_WIDE_SRC); done; \
	( $(VVP) $(RTL_BUILD_DIR)/tb_so_wide.vvp > $(RTL_BUILD_DIR)/so_wide.out ) & ( $(VVP) $(RTL_BUILD_DIR)/tb_so_wide_late.vvp > $(RTL_BUILD_DIR)/so_wide_late.out ) & \
	for b in 1 2 3 4 5 6 7 8; do ( $(VVP) $(RTL_BUILD_DIR)/tb_so_wide_m$$b.vvp > $(RTL_BUILD_DIR)/so_wide_m$$b.out ) & done; wait; \
	grep -q "^PASSED" $(RTL_BUILD_DIR)/so_wide.out; grep -q "^PASSED" $(RTL_BUILD_DIR)/so_wide_late.out; cat $(RTL_BUILD_DIR)/so_wide.out | head -1; \
	for b in 1 2 3 4 5 6 7 8; do if grep -q "^FAILED" $(RTL_BUILD_DIR)/so_wide_m$$b.out; then echo "mutant killed: BUG=$$b"; else echo "MUTANT SURVIVED: BUG=$$b"; exit 1; fi; done
	@echo "test-rtl-scanout-wide: PASSED"

# ---- Handheld and docked width in one raster: the switch with its scaler-slot word, both ways; the mutants must FAIL ----
SCANOUT_MODES_SRC = sim/tb_tau_scanout_modes.v src/fpga/core/tau_scanout_wide.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/tau_cdc_gray_ctr.sv
test-rtl-scanout-modes: | $(RTL_BUILD_DIR)
	@set -e; for b in 0 1 2 3 4; do $(IVERILOG) -g2012 -Ptb_tau_scanout_modes.BUG=$$b -o $(RTL_BUILD_DIR)/tb_so_modes_$$b.vvp $(SCANOUT_MODES_SRC); done; \
	for b in 0 1 2 3 4; do ( $(VVP) $(RTL_BUILD_DIR)/tb_so_modes_$$b.vvp > $(RTL_BUILD_DIR)/so_modes_$$b.out ) & done; wait; \
	head -3 $(RTL_BUILD_DIR)/so_modes_0.out; grep -q "^PASSED" $(RTL_BUILD_DIR)/so_modes_0.out; \
	for b in 1 2 3 4; do if grep -q "^FAILED" $(RTL_BUILD_DIR)/so_modes_$$b.out; then echo "mutant killed: BUG=$$b"; else echo "MUTANT SURVIVED: BUG=$$b"; exit 1; fi; done
	@echo "test-rtl-scanout-modes: PASSED"

# ---- Docked test B: the real draw engine behind the one 24 MHz raster; a 399-word fill must FAIL ----
GFX_WIDE_SRC = sim/tb_tau_gfx_wide.v $(addprefix src/fpga/core/,tau_gfx.sv tau_talos.sv tau_scanout.sv tau_scanout_wide.sv tau_dock_probe.sv tau_cdc_gray_ctr.sv tau_cdc_gray_bus.sv tau_cdc_sync1.sv font_rom.v font_ram.v)
test-rtl-gfx-wide: | $(RTL_BUILD_DIR)
	@set -e; for b in 0 1; do $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_tau_gfx_wide.MUT=$$b -o $(RTL_BUILD_DIR)/tb_gfx_wide_$$b.vvp $(GFX_WIDE_SRC); done; \
	for b in 0 1; do ( $(VVP) $(RTL_BUILD_DIR)/tb_gfx_wide_$$b.vvp > $(RTL_BUILD_DIR)/gfx_wide_$$b.out ) & done; wait; \
	cat $(RTL_BUILD_DIR)/gfx_wide_0.out; grep -q "^PASSED" $(RTL_BUILD_DIR)/gfx_wide_0.out; \
	if grep -q "^FAILED" $(RTL_BUILD_DIR)/gfx_wide_1.out; then echo "mutant killed: 399-word fill"; else echo "MUTANT SURVIVED: 399-word fill"; exit 1; fi
	@echo "test-rtl-gfx-wide: PASSED"

# ---- Docked 16:9: the 1,024-word draw engine (WIDE_DRAW) against today's, every opcode, and its 640-wide picture; seven mutants must FAIL ----
test-rtl-gfx-draw640: | $(RTL_BUILD_DIR)
	IVERILOG="$(IVERILOG)" VVP="$(VVP)" RTL_BUILD_DIR="$(RTL_BUILD_DIR)" bash sim/run_gfx_draw640.sh

# ---- Docked 16:9 test picture (R2, B-1427): tau_dock_probe into the real tau_scanout_wide; pixels checked at points taken from the description ----
test-rtl-dock-probe: | $(RTL_BUILD_DIR)
	@set -e; $(IVERILOG) -g2012 -o $(RTL_BUILD_DIR)/tb_dock_probe.vvp sim/tb_tau_dock_probe.v src/fpga/core/tau_dock_probe.sv src/fpga/core/tau_scanout_wide.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/tau_cdc_gray_ctr.sv; \
	  $(VVP) $(RTL_BUILD_DIR)/tb_dock_probe.vvp | tee $(RTL_BUILD_DIR)/dock_probe.log | tail -3; grep -q "^PASSED" $(RTL_BUILD_DIR)/dock_probe.log

# ---- Docked state (APF host command 0x00B2) through the real core_bridge_cmd.v; a copy with the flag assignment removed must FAIL ----
BRIDGE_DOCK_SRC = sim/tb_bridge_docked.v src/fpga/apf/common.v sim/stub_mf_datatable.v
test-rtl-bridge-docked: $(RTL_BUILD_DIR)/core_bridge_cmd_sim.v
	@set -e; $(IVERILOG) -g2012 -o $(RTL_BUILD_DIR)/tb_bridge_docked.vvp $(BRIDGE_DOCK_SRC) $(RTL_BUILD_DIR)/core_bridge_cmd_sim.v; \
	  $(VVP) $(RTL_BUILD_DIR)/tb_bridge_docked.vvp | tee $(RTL_BUILD_DIR)/bridge_docked.log | tail -3; grep -q "^PASSED" $(RTL_BUILD_DIR)/bridge_docked.log
	@set -e; sed 's/osnotify_docked <= host_20\[0\];/;/' $(RTL_BUILD_DIR)/core_bridge_cmd_sim.v > $(RTL_BUILD_DIR)/core_bridge_cmd_mut.v; \
	  $(IVERILOG) -g2012 -o $(RTL_BUILD_DIR)/tb_bridge_docked_mut.vvp $(BRIDGE_DOCK_SRC) $(RTL_BUILD_DIR)/core_bridge_cmd_mut.v; \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_bridge_docked_mut.vvp | grep -q "^PASSED"; then echo "MUTANT SURVIVED: 00B2 not stored"; exit 1; else echo "mutant killed: 00B2 not stored"; fi

# ---- Wall clock (APF host command 0x0090): the real core_bridge_cmd.v (an Icarus-readable copy, sim/make_bridge_sim.py) into tau_rtc_cdc.sv, three system clocks and phases; the two mutants must FAIL ----
RTC_CDC_SRC = sim/tb_rtc_cdc.v src/fpga/core/tau_rtc_cdc.sv $(RTL_BUILD_DIR)/core_bridge_cmd_sim.v src/fpga/apf/common.v sim/stub_mf_datatable.v
$(RTL_BUILD_DIR)/core_bridge_cmd_sim.v: src/fpga/core/core_bridge_cmd.v sim/make_bridge_sim.py | $(RTL_BUILD_DIR)
	$(PYTHON) sim/make_bridge_sim.py $< $@
test-rtl-rtc-cdc: $(RTL_BUILD_DIR)/core_bridge_cmd_sim.v
	@set -e; for cfg in "8333 0" "7500 3100" "11150 5000" "6000 777"; do set -- $$cfg; \
	  $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_rtc_cdc.SYSP=$$1 -Ptb_rtc_cdc.PHASE=$$2 -o $(RTL_BUILD_DIR)/tb_rtc_cdc.vvp $(RTC_CDC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_rtc_cdc.vvp | grep -q "^PASSED" || { echo "FAILED: tb_rtc_cdc SYSP=$$1 PHASE=$$2"; exit 1; }; done; echo "tb_rtc_cdc: PASSED (4 clock configurations)"
	@set -e; for b in 1 2; do $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_rtc_cdc.BUG=$$b -o $(RTL_BUILD_DIR)/tb_rtc_cdc_mut.vvp $(RTC_CDC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_rtc_cdc_mut.vvp | grep -q "^PASSED"; then echo "MUTANT SURVIVED: BUG=$$b"; exit 1; else echo "mutant killed: BUG=$$b"; fi; done

# ---- Meter-settings save RAM (tau_save_ram.sv, docs/specs/features/meters/METER_SAVE_FILE_SPEC.md): the bridge's LOAD and FLUSH cycles (modelled on io_bridge_peripheral.v, reads buffered by one word: B-1126) and the CPU's MMIO cycles, four clock ratios; seven mutants must FAIL ----
SAVE_RAM_SRC = sim/tb_tau_save_ram.v src/fpga/core/tau_save_ram.sv src/fpga/core/tau_cdc_gray_ctr.sv
test-rtl-save-ram: | $(RTL_BUILD_DIR)
	@set -e; for cfg in "15000 13468" "7500 13468" "11150 9000" "6000 13468"; do set -- $$cfg; \
	  $(IVERILOG) -g2012 -Ptb_tau_save_ram.SYSP=$$1 -Ptb_tau_save_ram.BRP=$$2 -o $(RTL_BUILD_DIR)/tb_save_ram.vvp $(SAVE_RAM_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_save_ram.vvp | grep -q "^PASSED" || { echo "FAILED: tb_tau_save_ram SYSP=$$1 BRP=$$2"; exit 1; }; done; echo "tb_tau_save_ram: PASSED (4 clock configurations)"
	@set -e; for b in 1 2 3 4 5 6 7; do $(IVERILOG) -g2012 -Ptb_tau_save_ram.BUG=$$b -o $(RTL_BUILD_DIR)/tb_save_ram_mut.vvp $(SAVE_RAM_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_save_ram_mut.vvp | grep -q "^PASSED"; then echo "MUTANT SURVIVED: tau_save_ram BUG=$$b"; exit 1; else echo "mutant killed: tau_save_ram BUG=$$b"; fi; done

# ---- Meter-settings save RAM, CPU side in tau_soc.v with the real CPU (sim/tb_save_soc.v, firmware sim/fw_save/main.c): MODE 0 raw MMIO (back to back reads and writes, the flush against the model), MODE 1 the self-test of
# fw2/cores/save_probe_core.h across three boots (zero file, the file the Quit wrote, a file with a lost tail). The mutants (block left out; the RAM's own mutants through the SoC) must FAIL ----
SAVE_SOC_SRC = $(subst sim/tb_halcyon_soc.v,sim/tb_save_soc.v,$(HALCYON_SOC_SRC)) src/fpga/core/tau_save_ram.sv src/fpga/core/tau_cdc_gray_ctr.sv
SAVE_GCC = "$(RV_BIN)/riscv-none-elf-gcc" -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_save/main.c
define save_fw
	$(SAVE_GCC) -DMODE=$(1) -o $(RTL_BUILD_DIR)/fw_save$(1).elf && "$(RV_BIN)/riscv-none-elf-objcopy" -O binary $(RTL_BUILD_DIR)/fw_save$(1).elf $(RTL_BUILD_DIR)/fw_save$(1).bin
endef
define save_run
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_save_soc.MODE=$(1) $(2) -o $(RTL_BUILD_DIR)/tb_save_soc$(1).vvp $(SAVE_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_save_soc$(1).vvp +ROM=$(RTL_BUILD_DIR)/fw_save$(1).bin > $(RTL_BUILD_DIR)/save_soc$(1).log; tail -3 $(RTL_BUILD_DIR)/save_soc$(1).log; grep -q "^PASSED" $(RTL_BUILD_DIR)/save_soc$(1).log
endef
define save_mut
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_save_soc.MODE=$(1) $(2) -o $(RTL_BUILD_DIR)/tb_save_soc_mut.vvp $(SAVE_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_save_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_save$(1).bin | grep -q "^PASSED"; then echo "MUTANT SURVIVED: $(3)"; exit 1; else echo "mutant killed: $(3)"; fi
endef
test-rtl-save-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(call save_fw,0)
	$(call save_fw,1)
	$(call save_run,0,)
	$(call save_run,1,)
	@$(PYTHON) sim/check_save_soc.py < $(RTL_BUILD_DIR)/save_soc1.log
	$(call save_mut,0,-Ptb_save_soc.OFF=1,block left out of the SoC (mode 0))
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_save_soc.MODE=1 -Ptb_save_soc.OFF=1 -o $(RTL_BUILD_DIR)/tb_save_soc_mut.vvp $(SAVE_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_save_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_save1.bin | $(PYTHON) sim/check_save_soc.py > /dev/null; then echo "MUTANT SURVIVED: block left out of the SoC (mode 1)"; exit 1; else echo "mutant killed: block left out of the SoC (mode 1)"; fi
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_save_soc.MODE=1 -Ptb_save_soc.BUG=1 -o $(RTL_BUILD_DIR)/tb_save_soc_mut.vvp $(SAVE_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_save_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_save1.bin | $(PYTHON) sim/check_save_soc.py > /dev/null; then echo "MUTANT SURVIVED: bridge read answers for the live address (mode 1)"; exit 1; else echo "mutant killed: bridge read answers for the live address (mode 1)"; fi
	$(call save_mut,0,-Ptb_save_soc.BUG=4,reads do not step the index)
	$(call save_mut,0,-Ptb_save_soc.BUG=6,writes do not step the index)
	$(call save_mut,0,-Ptb_save_soc.BUG=3,no byte swap on CPU writes)

# ---- Sleep (docs/specs/features/playback/SLEEP_RESUME_SPEC.md): the 00A0/00A4 handshake and the 64-word record RAM (sim/tb_tau_sleep.v: both clock domains, the one-word-lag read, back to back access; the mutants of
# tau_sleep_ctl must FAIL), and the block in tau_soc.v with the real CPU (sim/tb_sleep_soc.v, firmware sim/fw_sleep/main.c runs fw2/cores/sleep_core.h; the Pocket is played by the bench) ----
SLEEP_SRC = sim/tb_tau_sleep.v src/fpga/core/tau_sleep_ctl.sv src/fpga/core/tau_save_ram.sv src/fpga/core/tau_cdc_gray_ctr.sv
test-rtl-sleep-ctl: | $(RTL_BUILD_DIR)
	@set -e; for cfg in 15000:13468 13468:15000 8000:13468 20000:13468; do \
	  $(IVERILOG) -g2012 -Ptb_tau_sleep.SYSP=$${cfg%:*} -Ptb_tau_sleep.BRP=$${cfg#*:} -o $(RTL_BUILD_DIR)/tb_sleep.vvp $(SLEEP_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_sleep.vvp | grep -q "^PASSED" || { echo "FAILED: tb_tau_sleep $$cfg"; exit 1; }; done; echo "tb_tau_sleep: PASSED (4 clock configurations)"
	@set -e; for b in 1 2 3 4 5 7; do $(IVERILOG) -g2012 -Ptb_tau_sleep.BUG=$$b -o $(RTL_BUILD_DIR)/tb_sleep_mut.vvp $(SLEEP_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_sleep_mut.vvp | grep -q "^PASSED"; then echo "MUTANT SURVIVED: tau_sleep_ctl BUG $$b"; exit 1; else echo "mutant killed: tau_sleep_ctl BUG $$b"; fi; done
SLEEP_SOC_SRC = $(subst sim/tb_halcyon_soc.v,sim/tb_sleep_soc.v,$(HALCYON_SOC_SRC)) src/fpga/core/tau_save_ram.sv src/fpga/core/tau_sleep_ctl.sv src/fpga/core/tau_cdc_gray_ctr.sv
SLEEP_GCC = "$(RV_BIN)/riscv-none-elf-gcc" -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_sleep/main.c
define sleep_mut
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core $(1) -o $(RTL_BUILD_DIR)/tb_sleep_soc_mut.vvp $(SLEEP_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_sleep_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_sleep.bin +BLOB=$(RTL_BUILD_DIR)/sleep_blob.hex | grep -q "^PASSED"; then echo "MUTANT SURVIVED: $(2)"; exit 1; else echo "mutant killed: $(2)"; fi
endef
test-rtl-sleep-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(PYTHON) sim/make_sleep_blob.py $(RTL_BUILD_DIR)/sleep_blob.hex
	$(SLEEP_GCC) -I fw2/cores -o $(RTL_BUILD_DIR)/fw_sleep.elf && "$(RV_BIN)/riscv-none-elf-objcopy" -O binary $(RTL_BUILD_DIR)/fw_sleep.elf $(RTL_BUILD_DIR)/fw_sleep.bin
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -o $(RTL_BUILD_DIR)/tb_sleep_soc.vvp $(SLEEP_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_sleep_soc.vvp +ROM=$(RTL_BUILD_DIR)/fw_sleep.bin +BLOB=$(RTL_BUILD_DIR)/sleep_blob.hex > $(RTL_BUILD_DIR)/sleep_soc.log; tail -12 $(RTL_BUILD_DIR)/sleep_soc.log; grep -q "^PASSED" $(RTL_BUILD_DIR)/sleep_soc.log
	$(call sleep_mut,-Ptb_sleep_soc.OFF=1,block left out of the SoC)
	$(call sleep_mut,-Ptb_sleep_soc.BUG=1,no acknowledge on 00A0)
	$(call sleep_mut,-Ptb_sleep_soc.BUG=2,00A4 does not set load_pending)
	$(call sleep_mut,-Ptb_sleep_soc.BUG=3,00A0 never reports done)
	$(call sleep_mut,-Ptb_sleep_soc.BUG=4,the CPU cannot clear load_pending)
	$(call sleep_mut,-Ptb_sleep_soc.BUG=7,00A4 never reports done)

# ---- Wall clock registers and the SDRAM statistics window in tau_soc.v with the real CPU (sim/tb_wall_soc.v, firmware sim/fw_wall/main.c); the mutants (block left out; the words following the bridge) must FAIL ----
WALL_SOC_SRC = $(subst sim/tb_halcyon_soc.v,sim/tb_wall_soc.v,$(HALCYON_SOC_SRC)) src/fpga/core/tau_rtc_cdc.sv src/fpga/core/tau_sdr_stat_win.sv
WALL_GCC = $(RV_BIN)/riscv-none-elf-gcc -march=rv32im -mabi=ilp32 -mno-relax -O2 -ffreestanding -nostdlib -nostartfiles -Wl,--no-warn-rwx-segments -T sim/fw_ifetch/link.ld sim/fw_ifetch/start.S sim/fw_wall/main.c
WALL_OBJCOPY = $(RV_BIN)/riscv-none-elf-objcopy -O binary
define wall_run
	$(WALL_GCC) -DMODE=$(1) -o $(RTL_BUILD_DIR)/fw_wall$(1).elf && $(WALL_OBJCOPY) $(RTL_BUILD_DIR)/fw_wall$(1).elf $(RTL_BUILD_DIR)/fw_wall$(1).bin
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_wall_soc.MODE=$(1) $(2) -o $(RTL_BUILD_DIR)/tb_wall_soc$(1).vvp $(WALL_SOC_SRC); \
	  $(VVP) $(RTL_BUILD_DIR)/tb_wall_soc$(1).vvp +ROM=$(RTL_BUILD_DIR)/fw_wall$(1).bin | tee $(RTL_BUILD_DIR)/wall_soc$(1).log | tail -4; grep -q "^PASSED" $(RTL_BUILD_DIR)/wall_soc$(1).log
endef
define wall_mut
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_wall_soc.MODE=$(1) $(2) -o $(RTL_BUILD_DIR)/tb_wall_soc_mut.vvp $(WALL_SOC_SRC); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_wall_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_wall$(1).bin | grep -q "^PASSED"; then echo "MUTANT SURVIVED: $(3)"; exit 1; else echo "mutant killed: $(3)"; fi
endef
test-rtl-rtc-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(call wall_run,0,)
	$(call wall_run,2,)
	$(call wall_mut,0,-Ptb_wall_soc.OFF=1,block left out (command in reset))
	$(call wall_mut,2,-Ptb_wall_soc.BUG_RTC=1,words follow the bridge)
# the I2S jitter interval sum is 48 bits (B-928): the same bench in MODE 3; the mutant is tau_soc with the old 32-bit adder
test-rtl-i2s-diag-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(call wall_run,3,)
	$(PYTHON) sim/mutate_i2s_sum.py $(RTL_BUILD_DIR)/tau_soc_sim.v $(RTL_BUILD_DIR)/tau_soc_sim32.v
	@set -e; $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_wall_soc.MODE=3 -o $(RTL_BUILD_DIR)/tb_wall_soc_mut.vvp $(subst $(RTL_BUILD_DIR)/tau_soc_sim.v,$(RTL_BUILD_DIR)/tau_soc_sim32.v,$(WALL_SOC_SRC)); \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_wall_soc_mut.vvp +ROM=$(RTL_BUILD_DIR)/fw_wall3.bin | grep -q "^PASSED"; then echo "MUTANT SURVIVED: 32-bit sum"; exit 1; else echo "mutant killed: 32-bit sum"; fi
test-rtl-sdr-stat-soc: $(RTL_BUILD_DIR)/tau_soc_sim.v
	$(call wall_run,1,)
	$(call wall_mut,1,-Ptb_wall_soc.OFF=1,window left out)

# ---- SDRAM statistics read window (tau_sdr_stat_win.sv): free-running counters in clk_sdram, random selections, snapshot bounds, stability, double write; two mutants must FAIL ----
test-rtl-sdr-stat-win: | $(RTL_BUILD_DIR)
	@set -e; for cfg in "8333 0" "7500 3100" "11150 5000" "3000 1234"; do set -- $$cfg; \
	  $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_sdr_stat_win.SYSP=$$1 -Ptb_sdr_stat_win.PHASE=$$2 -o $(RTL_BUILD_DIR)/tb_sdr_stat_win.vvp sim/tb_sdr_stat_win.v src/fpga/core/tau_sdr_stat_win.sv; \
	  $(VVP) $(RTL_BUILD_DIR)/tb_sdr_stat_win.vvp | grep -q "^PASSED" || { echo "FAILED: tb_sdr_stat_win SYSP=$$1 PHASE=$$2"; exit 1; }; done; echo "tb_sdr_stat_win: PASSED (4 clock configurations)"
	@set -e; for b in 1 2; do $(IVERILOG) -g2012 -Isrc/fpga/core -Ptb_sdr_stat_win.BUG=$$b -o $(RTL_BUILD_DIR)/tb_sdr_stat_win_mut.vvp sim/tb_sdr_stat_win.v src/fpga/core/tau_sdr_stat_win.sv; \
	  if $(VVP) $(RTL_BUILD_DIR)/tb_sdr_stat_win_mut.vvp | grep -q "^PASSED"; then echo "MUTANT SURVIVED: BUG=$$b"; exit 1; else echo "mutant killed: BUG=$$b"; fi; done

rtl-lint:
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_scanout -Isrc/fpga/core src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/tau_cdc_gray_ctr.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_gfx src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_gfx -GWIDE_RASTER=1 -GWIDE_DRAW=1 -Isrc/fpga/core src/fpga/core/tau_gfx.sv src/fpga/core/tau_talos.sv src/fpga/core/tau_scanout_wide.sv src/fpga/core/tau_dock_probe.sv src/fpga/core/tau_cdc_sync1.sv src/fpga/core/tau_cdc_gray_ctr.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/font_rom.v src/fpga/core/font_ram.v
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_dbg_port src/fpga/core/tau_dbg_port.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_dbg_watch src/fpga/core/tau_dbg_watch.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_save_ram -Isrc/fpga/core src/fpga/core/tau_save_ram.sv src/fpga/core/tau_cdc_gray_ctr.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tgt_cmd src/fpga/core/tgt_cmd.v
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module pcm_fifo src/fpga/core/pcm_fifo.v
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_flac_lpc src/fpga/core/tau_flac_lpc.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_cymo_resamp -Isrc/fpga/core src/fpga/core/tau_cymo_resamp.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_cymo_feed src/fpga/core/tau_cymo_feed.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_pcm_ring src/fpga/core/tau_pcm_ring.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_gain_stage src/fpga/core/tau_gain_stage.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_halcyon src/fpga/core/tau_halcyon.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_sdram_addr_decode src/fpga/core/tau_sdram_addr_decode.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_sdram_wb_adapter src/fpga/core/tau_sdram_wb_adapter.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_sdram_bridge_mux src/fpga/core/tau_sdram_bridge_mux.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_cdc_gray_ctr src/fpga/core/tau_cdc_gray_ctr.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_cdc_sync1 src/fpga/core/tau_cdc_sync1.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_crossfeed src/fpga/core/tau_crossfeed.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_dock_probe src/fpga/core/tau_dock_probe.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_scanout_wide -Isrc/fpga/core src/fpga/core/tau_scanout_wide.sv src/fpga/core/tau_cdc_gray_bus.sv src/fpga/core/tau_cdc_gray_ctr.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_user_slot -Isrc/fpga/core src/fpga/core/tau_user_slot.sv src/fpga/core/tau_cdc_gray_ctr.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_slot_probe -Isrc/fpga/core src/fpga/core/tau_slot_probe.sv src/fpga/core/tau_cdc_gray_ctr.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_clut_wr src/fpga/core/tau_clut_wr.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_cdc_gray_bus src/fpga/core/tau_cdc_gray_bus.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_spec_bank src/fpga/core/tau_spec_bank.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_wave_meter src/fpga/core/tau_wave_meter.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_mp3_poly -Isrc/fpga/core src/fpga/core/tau_mp3_poly.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_vs_counter src/fpga/core/tau_cdc_sync1.sv src/fpga/core/tau_vs_counter.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_main_ram src/fpga/core/tau_main_ram.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_rtc_cdc src/fpga/core/tau_rtc_cdc.sv
	$(VERILATOR) $(VERILATOR_LINT_FLAGS) --top-module tau_sdr_stat_win src/fpga/core/tau_sdr_stat_win.sv

card-check:
	$(PYTHON) tools/library_check.py


# (test-qr removed: the QR encoder and its test are archived in archive/qr_encoder/)

# Talos engine v2: the two cold G1 behavioural models (contract v0.3) and their differential comparison (about 3 minutes; not in test-host).
# Vectors, stimuli and results are generated under work/talos_v2_g1/ (gitignored). A clean run ends with no unexplained state differences.
.PHONY: talos-v2-g1-compare
talos-v2-g1-compare:
	mkdir -p work/talos_v2_g1/compare/stimulus work/talos_v2_g1/compare/results work/talos_v2_g1/compare/repro
	$(PYTHON) tools/talos_v2_g1/a/model/gen_vectors.py
	$(PYTHON) tools/talos_v2_g1/b/model/gen_vectors.py
	cd tools/talos_v2_g1/compare && $(PYTHON) translate.py && $(PYTHON) gen_stimulus.py && $(PYTHON) dbuf_row_probe.py && $(PYTHON) run_compare.py && $(PYTHON) cluster.py
