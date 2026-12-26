// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// =============================================================================
// core_game.vh -- the Tau player core: wiring of the SoC, the PLLs, the firmware loader, the audio and video
// outputs and the settings and target-command blocks. `included at the end of module core_top (core_top.v),
// so every net the APF shell declares, including the target_dataslot_* registers, is in scope here.
//
// The core is a small system on chip (VexRiscv CPU, block RAM, peripherals) that runs C firmware. The
// firmware is not part of the bitstream: it arrives as data slot 1 at boot, like a ROM, so a firmware
// change needs no Quartus compile.
// =============================================================================

// -- 1. PLL / clocks ----------------------------------------------------------
// Shared PLL (mp1), from clk_74a:
//   outclk_0  clk_sys     CPU and peripherals (66.67 MHz or 60 MHz, chosen in mf_pllbase_0002.v)
//   outclk_1  clk_vid     12 MHz pixel clock; a 500 x 400 raster gives 60 Hz, with a 400 x 360 active picture
//                         (4x of the Pocket's 1600 x 1440 panel)
//   outclk_2  clk_vid_90  the same 12 MHz shifted by a quarter period, the second pixel-clock edge APF needs
//   outclk_3  clk_sdram   100 MHz for the framebuffer controller (tau_gfx.sv through tau_sdram_sched_a); it needs no
//                         phase shift because the controller forwards the SDRAM clock itself
// The I2S master clock (12.288 MHz) has its own PLL (mp2): it shares no usable VCO frequency with the 12 MHz and
// 100 MHz outputs (see mf_pllbase_mclk.v), and deriving it from clk_74a by a phase accumulator in sound_i2s put
// jitter on every SCLK and LRCK edge, which only shows on hardware (B-457, B-460, B-462).
wire clk_sys;
wire clk_vid;
wire clk_vid_90;
wire clk_sdram;
wire clk_audio_mclk;
wire pll_locked_main;
wire pll_locked_mclk;
wire pll_locked;
wire pll_locked_s;

mf_pllbase mp1 (
    .refclk   (clk_74a),
    .rst      (1'b0),
    .outclk_0 (clk_sys),
    .outclk_1 (clk_vid),
    .outclk_2 (clk_vid_90),
    .outclk_3 (clk_sdram),
    .locked   (pll_locked_main)
);

mf_pllbase_mclk mp2 (
    .refclk   (clk_74a),
    .rst      (1'b0),
    .outclk_0 (clk_audio_mclk),
    .locked   (pll_locked_mclk)
);

assign pll_locked = pll_locked_main & pll_locked_mclk;

synch_3 s_pll (pll_locked, pll_locked_s, clk_74a);

// -- 2. Firmware load and streamed data via the APF bridge --------------------
// A single data_loader takes every bridge write into the SoC's RAM: the firmware image at boot, and the bytes of a
// target-slot read later, which land at the bridge address the firmware asked for. ADDRESS_SIZE 18 spans the
// 256 KB address space of the RAM.
wire [17:0] dn_addr;
wire [7:0]  dn_data;
wire        dn_wr;
reg         fw_loaded_74 = 1'b0;
wire        fw_loaded;

// core_top.v reports status_setup_done from rom_loaded_s; it is in the clk_74a domain and rises once loading is done.
wire        rom_loaded_s = fw_loaded_74;

synch_3 s_fw_to_sys (fw_loaded_74, fw_loaded, clk_sys);

data_loader #(
    .ADDRESS_MASK_UPPER_4 (4'h0),
    .ADDRESS_SIZE         (18),
    .OUTPUT_WORD_SIZE     (1)
) u_fw_loader (
    .clk_74a (clk_74a), .clk_memory (clk_sys),
    .bridge_wr (bridge_wr), .bridge_endian_little (bridge_endian_little),
    .bridge_addr (bridge_addr), .bridge_wr_data (bridge_wr_data),
    .write_en (dn_wr), .write_addr (dn_addr), .write_data (dn_data)
);

always @(posedge clk_74a) if (dataslot_allcomplete) fw_loaded_74 <= 1'b1;

// -- 3. Reset -----------------------------------------------------------------
// The CPU is held in reset until the firmware is in RAM, so it never runs the RAM's power-up contents.
wire reset_n_sys;
synch_3 s_resetn (reset_n, reset_n_sys, clk_sys);
reg  [7:0] reset_ctr = 8'hFF;
wire       cpu_reset_n = (reset_ctr == 8'h0) && fw_loaded && reset_n_sys;
wire       cpu_reset   = !cpu_reset_n;
always @(posedge clk_sys) begin
    if (!pll_locked)    reset_ctr <= 8'hFF;
    else if (reset_ctr) reset_ctr <= reset_ctr - 1'd1;
end

// -- 4. SoC -------------------------------------------------------------------
wire [15:0] soc_audio_l, soc_audio_r;
wire [31:0] soc_status0, soc_status1, soc_status2, soc_status3;
wire        soc_con_wr;
wire [7:0]  soc_con_char;

wire        soc_tgt_go;
wire [2:0]  soc_tgt_cmd_sel;
wire [4:0]  soc_set_idx;   // B-346: widened 4 -> 5 bits (16 -> 32 persist words)
wire        soc_set_wr;
wire [31:0] soc_set_wdata;
wire [31:0] soc_set_rdata;
wire [9:0]  soc_dt_addr;
wire        soc_dt_wren;
wire [31:0] soc_dt_wdata;
wire [15:0] soc_tgt_id;
wire [31:0] soc_tgt_slotoffset, soc_tgt_bridgeaddr, soc_tgt_length;
wire        soc_tgt_busy, soc_tgt_done;
wire [7:0]  soc_tgt_seq;
wire [2:0]  soc_tgt_err;

wire        soc_fb_cmd_push;
wire [3:0]  soc_fb_cmd_op;
wire [19:0] soc_fb_cmd_addr;
wire [8:0]  soc_fb_cmd_w, soc_fb_cmd_h;
wire [15:0] soc_fb_cmd_fg, soc_fb_cmd_bg;
wire [6:0]  soc_fb_cmd_glyph;
wire [1:0]  soc_fb_cmd_sx, soc_fb_cmd_sy;
wire [1:0]  soc_fb_cmd_glyph_hi;   // B12 (B-454): BAR's lit-row count, high 2 bits
wire        soc_fb_cmd_full;
wire        soc_gfx_idle;   wire [31:0] soc_gfx_fence;   wire [8:0] soc_gfx_free;   wire [15:0] soc_gfx_ovf, soc_gfx_underflow;   // Talos 2 T3 status, tau_gfx -> tau_soc
wire        soc_text_light, fb_text_light;   // theme/gamma: text weight table select, clk_sys -> clk_sdram
// Phase F B1 (section 9): sticky blit addressing state, tau_soc -> tau_gfx.
wire [24:0] soc_blt_src_base, soc_blt_dst_base;
wire [10:0] soc_blt_src_stride, soc_blt_dst_stride;
wire        soc_wide_req, vid_wide_act;                  // docked 16:9: the width the firmware asks for, the width on screen
// Phase F B2: colour-key transparency, sticky field 4.
wire        soc_blt_key_en;
wire [15:0] soc_blt_key;
// Phase F B5: alpha blend, sticky field 5.
wire        soc_blt_blend_en;
wire [2:0]  soc_blt_blend_mode;
wire [7:0]  soc_blt_blend_alpha;
// Phase F B9 (Tier 2): palette re-index offset, sticky field 6.
wire [7:0]  soc_blt_reindex;
// Phase F B8 ("B8 detailed design"): CLUT load, tau_soc -> tau_gfx.
wire        soc_clut_wr;
wire [7:0]  soc_clut_waddr;
wire [15:0] soc_clut_wdata;
// B11 (section 5): corner-cut LUT, tau_soc -> tau_gfx.
wire [79:0] soc_rc_cut_lut;

// SDRAM Phase 1 diagnostic mailbox.  These are MMIO-only controls; no normal
// instruction or data fetch is routed to external memory at this stage.
wire        soc_sdram_start, soc_sdram_write, soc_sdram_busy, soc_sdram_done;
wire [24:0] soc_sdram_addr;
wire [31:0] soc_sdram_wdata, soc_sdram_rdata;
wire [3:0]  soc_sdram_byte_en;
wire        soc_sdram_wb_req, soc_sdram_wb_write;
wire [24:0] soc_sdram_wb_addr;
wire [31:0] soc_sdram_wb_wdata, soc_sdram_wb_rdata;
wire [3:0]  soc_sdram_wb_byte_en;
wire        soc_sdram_wb_accept, soc_sdram_wb_done;
wire        soc_sdram_wb_debug_cpu_req, soc_sdram_wb_debug_we, soc_sdram_wb_debug_ack;
wire [31:0] soc_sdram_wb_debug_wdata;
wire        soc_sdram_wb_debug_unsupported;
wire [2:0]  soc_sdram_wb_debug_cti;
wire [3:0]  soc_sdram_wb_debug_sel;
wire        soc_sdram_wb_debug_cpu_ack;
wire [31:0] soc_sdram_wb_debug_adapter_rdata, soc_sdram_wb_debug_cpu_rdata;

// Phase 2 is enabled only by adding TAU_PHASE2_WINDOW to a dedicated
// build's Verilog macros. Release/default builds stay on the proven legacy
// BRAM/MMIO decode.
//
// TAU_PHASE2_WINDOW enables ONLY the CPU window. The controller-boundary debug
// taps, tau_sdram_cpu_window_probe and the red/green top-edge overlay are a
// separate opt-in, TAU_PHASE2_PROBE (with the return-path selectors
// TAU_PHASE2_MUX_PROBE / _ADAPTER_PROBE / _RETURN_PROBE, which are meaningless
// without it). Before A-113 the window macro switched the probe on as well.
// PSRAM CPU window (B-016): TAU_PSRAM_WINDOW needs the SDRAM Phase 2 decode (the legacy
// decode aliases 0xA400_0000.. onto MMIO) and, for now, the probe module that owns the
// controller (a window-only wrapper for product builds comes with P5).
`ifdef TAU_PSRAM_WINDOW
`ifndef TAU_PHASE2_WINDOW
`error "TAU_PSRAM_WINDOW requires TAU_PHASE2_WINDOW"
`endif
`ifndef TAU_PSRAM_PROBE
`error "TAU_PSRAM_WINDOW requires TAU_PSRAM_PROBE"
`endif
`define TAU_PSRAM_WIN_EN 1
`else
`define TAU_PSRAM_WIN_EN 0
`endif
// Phase G2: instruction fetch from PSRAM (alias 0x2400_0000, docs/PHASE_G_SPEC.md). Needs the PSRAM window.
`ifdef TAU_PSRAM_IFETCH
`ifndef TAU_PSRAM_WINDOW
`error "TAU_PSRAM_IFETCH requires TAU_PSRAM_WINDOW"
`endif
`define TAU_PSRAM_IFE_EN 1
`else
`define TAU_PSRAM_IFE_EN 0
`endif
// Phase F B7: SDRAM busy-cycle counter (PHASE_F_SPEC.md section 5). Independent of the
// PSRAM/Phase2 macros above -- it only observes the existing single-port SDRAM arbiter
// (the SDRAM scheduler below), so it needs no RTL dependency on the blit engine itself.
`ifdef TAU_SDRAM_BUSY
`define TAU_SDR_BUSY_EN 1
`else
`define TAU_SDR_BUSY_EN 0
`endif

// B-467 (Cymo 44.1 kHz investigation): the I2S clk_audio->clk_mclk CDC jitter probe (sound_i2s.v).
// Independent of every other macro here -- it only observes sound_i2s's own datapath.
`ifdef TAU_I2S_DIAG
`define TAU_I2S_DIAG_EN 1
`else
`define TAU_I2S_DIAG_EN 0
`endif

`ifdef TAU_SPEC
`define TAU_SPEC_EN 1
`else
`define TAU_SPEC_EN 0
`endif

// TAU_SAVE: the meter-settings save RAM (tau_save_ram.sv, docs/features/meters/METER_SAVE_FILE_SPEC.md): 8 KB behind the bridge region 0x3xxxxxxx and MMIO 0x1EC-0x1F4. Without the macro nothing of it exists (the bridge read mux, the SoC parameter and the ports reduce to what they were).
`ifdef TAU_SAVE
`define TAU_SAVE_EN 1
`else
`define TAU_SAVE_EN 0
`endif
// TAU_SLEEP: Pocket sleep with exact resume (tau_sleep_ctl.sv + a 64-word tau_save_ram in bridge region 4, docs/specs/features/playback/SLEEP_RESUME_SPEC.md): MMIO 0x68, 0x1F8, 0x1FC and the 00A0/00A4 handshake. Without the macro the savestate interface stays tied off, as before.
`ifdef TAU_SLEEP
`define TAU_SLEEP_EN 1
`else
`define TAU_SLEEP_EN 0
`endif
`ifdef TAU_STATS
`define TAU_STATS_EN 1
`else
`define TAU_STATS_EN 0
`endif

`ifdef TAU_WAVE
`define TAU_WAVE_EN 1
`else
`define TAU_WAVE_EN 0
`endif

`ifdef TAU_POLY
`define TAU_POLY_EN 1
`else
`define TAU_POLY_EN 0
`endif

// FLAC LPC reconstruction unit (B-368, docs/research/FLAC_LPC_KERNEL_DESIGN.md). Independent of
// TAU_POLY (different decoder, different unit) -- no RTL dependency between the two.
`ifdef TAU_LPC
`define TAU_LPC_EN 1
`else
`define TAU_LPC_EN 0
`endif

// Cymo polyphase FIR resampler (B-471, docs/features/CYMO_AUDIO_ENGINE.md section 15). Independent of
// every macro above -- a new standalone unit, not yet consumed by pcm_fifo.v/firmware.
`ifdef TAU_CYMO_RESAMP
`define TAU_CYMO_RESAMP_EN 1
`else
`define TAU_CYMO_RESAMP_EN 0
`endif

// B-615 (Cymo C3 slice 2): hardware gain stage at the pcm_fifo output. Independent of every macro above.
// B-741: the hardware PCM ring reader (gapless). It is a third client of the PSRAM port, so it needs the instruction-fetch arbiter.
`ifdef TAU_PCM_RING
`ifndef TAU_PSRAM_IFETCH
`error "TAU_PCM_RING requires TAU_PSRAM_IFETCH"
`endif
`define TAU_PCM_RING_EN 1
`else
`define TAU_PCM_RING_EN 0
`endif
`ifdef TAU_GAIN_BOOST
`define TAU_GAIN_BOOST_EN 1
`else
`define TAU_GAIN_BOOST_EN 0
`endif
`ifdef TAU_GAIN
`define TAU_GAIN_EN 1
`else
`define TAU_GAIN_EN 0
`endif

// B-646: wide EQ input (18-bit resampler output into the Halcyon engine). Independent of every macro above; only meaningful with TAU_CYMO_RESAMP and TAU_HALCYON.
`ifdef TAU_WIDE_EQ
`define TAU_WIDE_EQ_EN 1
`else
`define TAU_WIDE_EQ_EN 0
`endif

// B-639: the Halcyon EQ engine (tau_halcyon.sv), the only EQ. Independent of every macro above.
`ifdef TAU_HALCYON
`define TAU_HALCYON_EN 1
`else
`define TAU_HALCYON_EN 0
`endif

// B-602 (Cymo C3, F2): runtime-switchable 16-bit I2S slot. Independent of every macro above.
`ifdef TAU_AUDIO16
`define TAU_AUDIO16_EN 1
`else
`define TAU_AUDIO16_EN 0
`endif

`ifdef TAU_VBLANK
`define TAU_VBLANK_EN 1
`else
`define TAU_VBLANK_EN 0
`endif
// Phase F B1: blit engine, starting with the generalised blit (section 5) and its sticky
// addressing state (section 9). Independent of the macros above.
`ifdef TAU_BLIT
`define TAU_BLIT_EN 1
`else
`define TAU_BLIT_EN 0
`endif
// Phase F B5: alpha blend, kept as its OWN macro per section 10's build plan
// (the documented -1.888 ns timing-cliff risk) -- droppable without losing
// B1/B2/B4/B6. `TAU_BLIT` alone does not imply this; both must be defined.
`ifdef TAU_BLIT_BLEND
`ifndef TAU_BLIT
`error "TAU_BLIT_BLEND requires TAU_BLIT"
`endif
`define TAU_BLIT_BLEND_EN 1
`else
`define TAU_BLIT_BLEND_EN 0
`endif
// Helios H2 (B-340): double buffering. Independent of TAU_BLIT (it touches the plain RECT/CHAR/COPY
// dispatch path mp3_fb.sv has always had, not the blit-engine sticky fields).
// Docked 16:9 (DOCKED_16_9_SPEC.md sections 10 and 12). TAU_WIDE_RASTER: the one 24 MHz raster for both screens, with either
//   TAU_WIDE_TEST ("test B"): 512-word rows, the docked picture is the test picture, the docked flag picks the width; or
//   TAU_WIDE_DRAW: 1,024-word rows, the engine draws and fills 640 columns, the firmware picks the width (R_DBUF_DISP). CORE_VERSION rev 28.
`ifdef TAU_WIDE_RASTER
`ifndef TAU_VID24
`error "TAU_WIDE_RASTER needs TAU_VID24 (the 24 MHz pixel clock)"
`endif
`ifdef TAU_WIDE_DRAW
`ifdef TAU_WIDE_TEST
`error "TAU_WIDE_DRAW and TAU_WIDE_TEST exclude each other"
`endif
`else
`ifndef TAU_WIDE_TEST
`error "TAU_WIDE_RASTER needs TAU_WIDE_DRAW or TAU_WIDE_TEST: without them nothing fills columns 400 to 639"
`endif
`endif
`define TAU_WIDE_RASTER_EN 1
`else
`define TAU_WIDE_RASTER_EN 0
`endif
`ifdef TAU_WIDE_TEST
`define TAU_WIDE_TEST_EN 1
`else
`define TAU_WIDE_TEST_EN 0
`endif
`ifdef TAU_WIDE_DRAW
`ifndef TAU_WIDE_RASTER
`error "TAU_WIDE_DRAW needs TAU_WIDE_RASTER"
`endif
`ifndef TAU_FONT_RAM
`error "TAU_WIDE_DRAW needs TAU_FONT_RAM (CORE_VERSION rev 28 is rev 27 plus the wide rows)"
`endif
`ifndef TAU_DBUF
`error "TAU_WIDE_DRAW needs TAU_DBUF (the picture-width bits are in R_DBUF_DISP)"
`endif
`define TAU_WIDE_DRAW_EN 1
`else
`define TAU_WIDE_DRAW_EN 0
`endif
`ifdef TAU_DBUF
`define TAU_DBUF_EN 1
`else
`define TAU_DBUF_EN 0
`endif
// Writable Latin-1 font memory (docs/features/FONT_SPEC.md): the engine's glyph RAM, loaded by the CPU through tau_soc.v's FONT_* registers.
// 0.9 goal 9.1 (B-1410): the headphone crossfeed at the audio output; off unless the bundle defines TAU_CROSSFEED (a 0.8 bundle is unchanged).
`ifdef TAU_CROSSFEED
`define TAU_CROSSFEED_EN 1
`else
`define TAU_CROSSFEED_EN 0
`endif
`ifdef TAU_FONT_RAM
`define TAU_FONT_RAM_EN 1
`else
`define TAU_FONT_RAM_EN 0
`endif
// Wall clock (APF 0x0090 -> tau_rtc_cdc inside tau_soc, MMIO 0x1C4-0x1D0): always built, about a hundred flops.
`define TAU_RTC_EN 1
// Pack watchdog (tau_wdog inside tau_soc, MMIO 0x1DC-0x1E8, docs/features/PACK_WATCHDOG_PLAN.md): ALWAYS built since v0.7.0 (owner, 2026-11-06: default on, so no release bundle can forget it; fitted on two seeds as `wdog-w3`, B-940).
// TAU_NO_WDOG leaves it out (the registers then read 0 and the firmware just runs a pack's tick, protected by the soft limit only). The old opt-in macro TAU_WDOG is accepted and does nothing.
`ifndef TAU_NO_WDOG
`define TAU_WDOG_EN 1
`else
`define TAU_WDOG_EN 0
`endif
// Per-port SDRAM statistics window (tau_sdr_stat_win, MMIO 0x1D4/0x1D8): needs the sched_v counters (CNT_EN). TAU_NO_SDA leaves both out
// (about 430 counter flops, their adders and the window's mux: roughly 3 points of ALMs); the registers then read 0 and the Info rows stay 0.
`ifndef TAU_NO_SDA
`define TAU_SDA_ON
`define TAU_SDA_EN 1
`else
`define TAU_SDA_EN 0
`endif
wire        soc_slp_idx_we, soc_slp_data_we, soc_slp_data_req, soc_slp_clr_we; wire [31:0] soc_slp_idx_wd, soc_slp_data_wd, soc_slp_clr_wd, soc_slp_idx_rd, soc_slp_data_rd, soc_slp_ctl;
wire        soc_save_idx_we, soc_save_data_we, soc_save_data_req; wire [31:0] soc_save_idx_wd, soc_save_data_wd, soc_save_idx_rd, soc_save_data_rd, soc_save_status;
wire        soc_sda_we;   wire [4:0] soc_sda_wd;   wire [31:0] soc_sda_status, soc_sda_val;
wire        soc_font_we;
wire [12:0] soc_font_waddr;
wire [31:0] soc_font_wdata;
wire soc_dbuf_cpu_buf, fb_dbuf_cpu_buf, soc_dbuf_flip_req_tgl, soc_dbuf_disp_buf, soc_dbuf_flip_pending;   // Helios H2 (B-340)
wire        soc_psram_req, soc_psram_we;
wire [22:0] soc_psram_word;
wire [31:0] soc_psram_wdata, soc_psram_rdata;
wire [3:0]  soc_psram_be;
wire        soc_psram_done, soc_psram_guard;

// Expansion-MMIO wires (declared before use: an implicit net would be 1 bit).
wire [7:0]  soc_xm_reg;
wire        soc_xm_wr;
wire [31:0] soc_xm_wdata;
wire [31:0] soc_xm_rdata;

// Phase F B7: SDRAM busy-cycle counter. `arb_p0_available` is ~sa_busy of the scheduler
// (declared below, driven by u_sdram_sched_a): asserted only while no request is pending or outstanding on any port, so its inverse
// is exactly "the SDRAM is busy", independent of which master (framebuffer, engine or CPU) holds
// it. Counts in clk_sdram, a domain the MMIO decoder never sees directly, so it crosses via
// tau_cdc_gray_ctr (Gray-coded, matching mp3_fb.sv's own FIFO-pointer CDC) into clk_sys.
wire [31:0] soc_sdram_busy_rd;
// B-467 (Cymo 44.1 kHz investigation): sound_i2s.v's own clk_mclk-domain toggle, declared here per
// this file's own convention of declaring soc_* wires before their tau_soc use (sound_i2s itself is
// instantiated later, in section 7). Synchronised into clk_sys and turned into a jitter measurement
// entirely inside tau_soc.v -- a single bit needs no CDC handling here.
wire soc_i2s_diag_toggle;
wire soc_audio_full16;   // B-602: tau_soc register -> sound_i2s full16
`ifdef TAU_SDRAM_BUSY
tau_cdc_gray_ctr #(.WIDTH(32)) u_sdram_busy_ctr (
    .clk_src(clk_sdram), .rst_src(~pll_locked), .inc(~arb_p0_available),
    .clk_dst(clk_sys),   .rst_dst(cpu_reset),    .count_dst(soc_sdram_busy_rd)
);
`else
assign soc_sdram_busy_rd = 32'd0;
`endif

// Helios/Talos H0 (docs/HELIOS_SPEC.md section 9): vblank status, CDC'd from mp3_fb.sv's own
// vid_vs_w (clk_vid domain, the module's real registered vsync pulse -- `vs_p1` internally,
// already routed to this wire regardless of TAU_VBLANK) into clk_sys via a plain single-bit
// synchroniser -- NOT tau_cdc_gray_ctr's Gray-code technique, which exists for multi-bit
// counters, not a single level (see tau_cdc_sync1.sv's own header for why a plain synchroniser
// is the correct, sufficient tool here).
// Helios beam position (B-267): the video line counter, clk_vid -> clk_sys in Gray code (it steps by one line at a time),
// so the firmware can draw only rows the scanning beam is not about to read. soc_scan_rd = {present, vc[8:0]}.
wire [8:0] vid_vc_w;
wire [9:0] soc_scan_rd;
`ifdef TAU_BEAM
wire [8:0] scan_vc_sys;
tau_cdc_gray_bus #(.W(9), .STAGES(3)) u_scan_cdc (.clk_src(clk_vid), .d_src(vid_vc_w), .clk_dst(clk_sys), .q_dst(scan_vc_sys));
assign soc_scan_rd = {1'b1, scan_vc_sys};
`else
assign soc_scan_rd = 10'd0;
`endif

wire [16:0] soc_vblank_rd;
`ifdef TAU_VBLANK
// B-260: level plus a free-running frame counter (the pulse is only ~167 us wide -- the CPU cannot poll it).
tau_vs_counter #(.STAGES(3), .W(16)) u_vblank_cnt (
    .clk_dst(clk_sys), .d_src(vid_vs_w), .q(soc_vblank_rd)
);
`else
assign soc_vblank_rd = 17'd0;
`endif

`ifdef TAU_PHASE2_WINDOW
tau_soc #(.PHASE2_WINDOW_ENABLE(1), .PSRAM_WINDOW_ENABLE(`TAU_PSRAM_WIN_EN), .PSRAM_IFETCH_ENABLE(`TAU_PSRAM_IFE_EN), .SDRAM_BUSY_ENABLE(`TAU_SDR_BUSY_EN), .BLIT_ENABLE(`TAU_BLIT_EN), .VBLANK_ENABLE(`TAU_VBLANK_EN), .SPEC_ENABLE(`TAU_SPEC_EN), .WAVE_ENABLE(`TAU_WAVE_EN), .STATS_ENABLE(`TAU_STATS_EN), .POLY_ENABLE(`TAU_POLY_EN), .DBUF_ENABLE(`TAU_DBUF_EN), .WIDE_DRAW(`TAU_WIDE_DRAW_EN), .LPC_ENABLE(`TAU_LPC_EN), .CYMO_RESAMP_ENABLE(`TAU_CYMO_RESAMP_EN), .I2S_DIAG_ENABLE(`TAU_I2S_DIAG_EN), .AUDIO16_ENABLE(`TAU_AUDIO16_EN), .GAIN_ENABLE(`TAU_GAIN_EN), .PCM_RING_ENABLE(`TAU_PCM_RING_EN), .GAIN_BOOST(`TAU_GAIN_BOOST_EN), .HALCYON_ENABLE(`TAU_HALCYON_EN), .WIDE_EQ_ENABLE(`TAU_WIDE_EQ_EN), .FONT_RAM_ENABLE(`TAU_FONT_RAM_EN), .CROSSFEED_ENABLE(`TAU_CROSSFEED_EN), .RTC_ENABLE(`TAU_RTC_EN), .SDA_ENABLE(`TAU_SDA_EN), .WDOG_ENABLE(`TAU_WDOG_EN), .SAVE_ENABLE(`TAU_SAVE_EN), .SLEEP_ENABLE(`TAU_SLEEP_EN)) u_soc (
`else
tau_soc #(.SDRAM_BUSY_ENABLE(`TAU_SDR_BUSY_EN), .BLIT_ENABLE(`TAU_BLIT_EN), .VBLANK_ENABLE(`TAU_VBLANK_EN), .SPEC_ENABLE(`TAU_SPEC_EN), .WAVE_ENABLE(`TAU_WAVE_EN), .STATS_ENABLE(`TAU_STATS_EN), .POLY_ENABLE(`TAU_POLY_EN), .DBUF_ENABLE(`TAU_DBUF_EN), .WIDE_DRAW(`TAU_WIDE_DRAW_EN), .LPC_ENABLE(`TAU_LPC_EN), .CYMO_RESAMP_ENABLE(`TAU_CYMO_RESAMP_EN), .I2S_DIAG_ENABLE(`TAU_I2S_DIAG_EN), .AUDIO16_ENABLE(`TAU_AUDIO16_EN), .GAIN_ENABLE(`TAU_GAIN_EN), .PCM_RING_ENABLE(`TAU_PCM_RING_EN), .GAIN_BOOST(`TAU_GAIN_BOOST_EN), .HALCYON_ENABLE(`TAU_HALCYON_EN), .WIDE_EQ_ENABLE(`TAU_WIDE_EQ_EN), .FONT_RAM_ENABLE(`TAU_FONT_RAM_EN), .CROSSFEED_ENABLE(`TAU_CROSSFEED_EN), .RTC_ENABLE(`TAU_RTC_EN), .SDA_ENABLE(`TAU_SDA_EN), .WDOG_ENABLE(`TAU_WDOG_EN), .SAVE_ENABLE(`TAU_SAVE_EN), .SLEEP_ENABLE(`TAU_SLEEP_EN)) u_soc (
`endif
    .clk     (clk_sys),
    .rst     (cpu_reset),
    .clk_74a (clk_74a),

    .ld_wr   (dn_wr),
    .ld_addr ({14'd0, dn_addr}),
    .ld_data (dn_data),

    // in_menu: the Pocket's OS menu is open (firmware pauses). A core cannot quit itself; that is an OS action.
    .cont_key (cont1_key),
    .in_menu  (osnotify_inmenu),
    .docked   (osnotify_docked),     // R_INPUT bit 17; an older bitstream reads 0 (not docked), so firmware needs no probe

    // A data slot was replaced (008A), with its id and new size; the shell already provides these nets.
    .dataslot_update      (dataslot_update),
    .dataslot_update_id   (dataslot_update_id),
    .dataslot_update_size (dataslot_update_size),

    // 008F "all slot access complete": the level the boot path gates on (fw_loaded_74), also given to the SoC so
    // a reload waits for it before reading the slot.
    .dataslot_allcomplete (dataslot_allcomplete),

    .audio_l (soc_audio_l),
    .audio_r (soc_audio_r),
    .audio_full16 (soc_audio_full16),

    .status0 (soc_status0),
    .status1 (soc_status1),
    .status2 (soc_status2),
    .status3 (soc_status3),

    .con_wr   (soc_con_wr),
    .con_char (soc_con_char),

    .tgt_go          (soc_tgt_go),
    .tgt_cmd_sel     (soc_tgt_cmd_sel),
    .tgt_id          (soc_tgt_id),
    .tgt_slotoffset  (soc_tgt_slotoffset),
    .tgt_bridgeaddr  (soc_tgt_bridgeaddr),
    .tgt_length      (soc_tgt_length),
    .tgt_busy        (soc_tgt_busy),
    .tgt_done        (soc_tgt_done),
    .tgt_seq         (soc_tgt_seq),
    .tgt_err         (soc_tgt_err),

    .fb_cmd_push  (soc_fb_cmd_push),
    .fb_cmd_op    (soc_fb_cmd_op),
    .fb_cmd_addr  (soc_fb_cmd_addr),
    .fb_cmd_w     (soc_fb_cmd_w),
    .fb_cmd_h     (soc_fb_cmd_h),
    .fb_cmd_fg    (soc_fb_cmd_fg),
    .fb_cmd_bg    (soc_fb_cmd_bg),
    .fb_cmd_glyph (soc_fb_cmd_glyph),
    .fb_cmd_sx    (soc_fb_cmd_sx),
    .fb_cmd_sy    (soc_fb_cmd_sy),
    .fb_cmd_glyph_hi (soc_fb_cmd_glyph_hi),
    .fb_font_we   (soc_font_we),
    .fb_font_waddr(soc_font_waddr),
    .fb_font_wdata(soc_font_wdata),
    .fb_cmd_full  (soc_fb_cmd_full),
    .fb_gfx_idle(soc_gfx_idle), .fb_gfx_fence(soc_gfx_fence), .fb_gfx_free(soc_gfx_free), .fb_gfx_ovf(soc_gfx_ovf), .fb_gfx_underflow(soc_gfx_underflow),

    .dt_addr  (soc_dt_addr),
    .dt_wren  (soc_dt_wren),
    .dt_wdata (soc_dt_wdata),
    .dt_q     (datatable_q),
    .set_idx  (soc_set_idx),
    .set_wr   (soc_set_wr),
    .set_wdata(soc_set_wdata),
    .set_rdata(soc_set_rdata),

    .sdram_start  (soc_sdram_start),
    .sdram_write  (soc_sdram_write),
    .sdram_addr   (soc_sdram_addr),
    .sdram_wdata  (soc_sdram_wdata),
    .sdram_byte_en(soc_sdram_byte_en),
    .sdram_busy   (sdram_mux_busy),
    .sdram_done   (sdram_mux_diag_done),
    .sdram_rdata  (sdram_mux_diag_rdata),

    .sdram_wb_req      (soc_sdram_wb_req),
    .sdram_wb_write    (soc_sdram_wb_write),
    .sdram_wb_addr     (soc_sdram_wb_addr),
    .sdram_wb_wdata    (soc_sdram_wb_wdata),
    .sdram_wb_byte_en  (soc_sdram_wb_byte_en),
    .sdram_wb_accept   (soc_sdram_wb_accept),
    .sdram_wb_done     (soc_sdram_wb_done),
    .sdram_wb_rdata    (soc_sdram_wb_rdata),
    .sdram_wb_debug_cpu_req(soc_sdram_wb_debug_cpu_req),
    .sdram_wb_debug_we     (soc_sdram_wb_debug_we),
    .sdram_wb_debug_wdata  (soc_sdram_wb_debug_wdata),
    .sdram_wb_debug_cti    (soc_sdram_wb_debug_cti),
    .sdram_wb_debug_sel    (soc_sdram_wb_debug_sel),
    .sdram_wb_debug_ack    (soc_sdram_wb_debug_ack),
    .sdram_wb_debug_unsupported(soc_sdram_wb_debug_unsupported),
    .sdram_wb_debug_adapter_rdata(soc_sdram_wb_debug_adapter_rdata),
    .sdram_wb_debug_cpu_ack(soc_sdram_wb_debug_cpu_ack),
    .sdram_wb_debug_cpu_rdata(soc_sdram_wb_debug_cpu_rdata),

    .xm_reg   (soc_xm_reg),
    .xm_wr    (soc_xm_wr),
    .xm_wdata (soc_xm_wdata),
    .xm_rdata (soc_xm_rdata),

    .psram_req   (soc_psram_req),
    .psram_we    (soc_psram_we),
    .psram_word  (soc_psram_word),
    .psram_wdata (soc_psram_wdata),
    .psram_be    (soc_psram_be),
    .psram_done  (soc_psram_done),
    .psram_rdata (soc_psram_rdata),
    .psram_guard (soc_psram_guard),

    .sdram_busy_rd (soc_sdram_busy_rd),
    .rtc_valid (rtc_valid), .rtc_epoch_seconds (rtc_epoch_seconds), .rtc_date_bcd (rtc_date_bcd), .rtc_time_bcd (rtc_time_bcd),
    .sda_we (soc_sda_we), .sda_wd (soc_sda_wd), .sda_status (soc_sda_status), .sda_val (soc_sda_val),
    .save_idx_we (soc_save_idx_we), .save_idx_wd (soc_save_idx_wd), .save_data_we (soc_save_data_we), .save_data_wd (soc_save_data_wd), .save_data_req (soc_save_data_req),
    .save_idx_rd (soc_save_idx_rd), .save_data_rd (soc_save_data_rd), .save_status (soc_save_status),
    .slp_idx_we (soc_slp_idx_we), .slp_idx_wd (soc_slp_idx_wd), .slp_data_we (soc_slp_data_we), .slp_data_wd (soc_slp_data_wd), .slp_data_req (soc_slp_data_req), .slp_clr_we (soc_slp_clr_we), .slp_clr_wd (soc_slp_clr_wd),
    .slp_idx_rd (soc_slp_idx_rd), .slp_data_rd (soc_slp_data_rd), .slp_ctl (soc_slp_ctl),
    .i2s_diag_toggle (soc_i2s_diag_toggle),
    .vblank_rd     (soc_vblank_rd),
    .scan_rd       (soc_scan_rd),

    .text_light     (soc_text_light),
    .dbuf_cpu_buf     (soc_dbuf_cpu_buf),
    .dbuf_flip_req_tgl(soc_dbuf_flip_req_tgl),
    .dbuf_disp_buf    (soc_dbuf_disp_buf),
    .dbuf_flip_pending(soc_dbuf_flip_pending), .wide_req(soc_wide_req), .wide_act(vid_wide_act),
    .blt_src_base   (soc_blt_src_base),
    .blt_src_stride (soc_blt_src_stride),
    .blt_dst_base   (soc_blt_dst_base),
    .blt_dst_stride (soc_blt_dst_stride),
    .blt_key_en     (soc_blt_key_en),
    .blt_key        (soc_blt_key),
    .blt_blend_en   (soc_blt_blend_en),
    .blt_blend_mode (soc_blt_blend_mode),
    .blt_blend_alpha(soc_blt_blend_alpha),
    .blt_reindex    (soc_blt_reindex),

    .clut_wr   (soc_clut_wr),
    .clut_waddr(soc_clut_waddr),
    .clut_wdata(soc_clut_wdata),

    .rc_cut_lut(soc_rc_cut_lut)
);

// PSRAM diagnostic (P2). Opt-in TAU_PSRAM_PROBE only; it owns the CRAM pins and
// the expansion-MMIO window. Without the macro the pins stay tied idle in
// core_top.v and the window reads as zero.
// The PSRAM controller is reset by the CPU reset, as before, unless the bridge user-state slot (TAU_USERSLOT) uses it while the CPU is in reset (boot load, Quit read-out): then only the power-up reset.
wire        slot_psram_req, slot_psram_burst, slot_psram_we, slot_psram_done, slot_psram_idle;
wire [22:0] slot_psram_word;
wire [31:0] slot_psram_wdata, slot_psram_rdata;
wire [3:0]  slot_psram_be;
`ifdef TAU_USERSLOT
`ifdef TAU_SLOT128
`error "TAU_USERSLOT and TAU_SLOT128 both use bridge region 5"
`endif
wire        psram_rst_ctl = (reset_ctr != 8'h0);
wire [31:0] slot_us_st1, slot_us_st2;
tau_user_slot #(.REGION(4'h5), .BASE_WORD(23'h280000), .NB(4)) u_user_slot (
    .clk_74a(clk_74a), .bridge_addr(bridge_addr), .bridge_rd(bridge_rd), .bridge_wr(bridge_wr), .bridge_wr_data(bridge_wr_data), .bridge_rdata(userslot_bridge_rd_data), .savestate_start(savestate_start),
    .clk_sys(clk_sys), .cpu_reset(cpu_reset), .s_req(slot_psram_req), .s_burst(slot_psram_burst), .s_we(slot_psram_we), .s_word(slot_psram_word), .s_wdata(slot_psram_wdata), .s_be(slot_psram_be),
    .s_done(slot_psram_done), .s_rdata(slot_psram_rdata), .mem_idle(slot_psram_idle), .status(slot_us_st1), .status2(slot_us_st2)
);
`else
wire        psram_rst_ctl = cpu_reset;
wire [31:0] slot_us_st1 = 32'd0, slot_us_st2 = 32'd0;
assign slot_psram_req = 1'b0, slot_psram_burst = 1'b0, slot_psram_we = 1'b0, slot_psram_word = 23'd0, slot_psram_wdata = 32'd0, slot_psram_be = 4'd0;
`endif
`ifdef TAU_PSRAM_PROBE
tau_psram_probe #(.WIN_PRESENT(`TAU_PSRAM_WIN_EN)) u_psram (
    .clk(clk_sys), .rst(cpu_reset), .rst_ctl(psram_rst_ctl),
    .xm_reg(soc_xm_reg), .xm_wr(soc_xm_wr), .xm_wdata(soc_xm_wdata), .xm_rdata(soc_xm_rdata),
    .win_req(soc_psram_req), .win_we(soc_psram_we), .win_word(soc_psram_word),
    .win_wdata(soc_psram_wdata), .win_be(soc_psram_be),
    .win_done(soc_psram_done), .win_rdata(soc_psram_rdata), .win_guard(soc_psram_guard),
    .slot_req(slot_psram_req), .slot_burst(slot_psram_burst), .slot_we(slot_psram_we), .slot_word(slot_psram_word), .slot_wdata(slot_psram_wdata), .slot_be(slot_psram_be),
    .slot_done(slot_psram_done), .slot_rdata(slot_psram_rdata), .ctl_idle(slot_psram_idle), .slot_st1(slot_us_st1), .slot_st2(slot_us_st2),
    .cram0_a(cram0_a), .cram0_dq(cram0_dq), .cram0_wait(cram0_wait), .cram0_clk(cram0_clk),
    .cram0_adv_n(cram0_adv_n), .cram0_cre(cram0_cre),
    .cram0_ce0_n(cram0_ce0_n), .cram0_ce1_n(cram0_ce1_n),
    .cram0_oe_n(cram0_oe_n), .cram0_we_n(cram0_we_n),
    .cram0_ub_n(cram0_ub_n), .cram0_lb_n(cram0_lb_n),
    .cram1_a(cram1_a), .cram1_dq(cram1_dq), .cram1_wait(cram1_wait), .cram1_clk(cram1_clk),
    .cram1_adv_n(cram1_adv_n), .cram1_cre(cram1_cre),
    .cram1_ce0_n(cram1_ce0_n), .cram1_ce1_n(cram1_ce1_n),
    .cram1_oe_n(cram1_oe_n), .cram1_we_n(cram1_we_n),
    .cram1_ub_n(cram1_ub_n), .cram1_lb_n(cram1_lb_n)
);
`else
assign soc_xm_rdata = 32'd0;
assign soc_psram_done = 1'b0;
assign soc_psram_rdata = 32'd0;
assign soc_psram_guard = 1'b0;
`endif

// APF datatable user port, the 0190/0192 struct addresses and the target-command bridge
`include "tau_target_block.vh"

// -- 6. Video: the SDRAM-backed framebuffer ------------------------------------
// The user interface is drawn into a framebuffer in SDRAM (about 360 KB of the 32 MB), which costs no block RAM;
// the decoder itself fits in block RAM and uses no SDRAM. The framebuffer's reset is ~pll_locked, directly: the
// lock flag is slow and stable, so it is not synchronised.
wire        sdram_init_complete;
wire [24:0] fb_p0_addr;
wire [15:0] fb_p0_data;
wire [1:0]  fb_p0_byte_en;
wire [10:0] fb_p0_wr_len;
wire        fb_p0_wr_stream;
wire [15:0] fb_p0_q;
wire        fb_p0_wr_req, fb_p0_rd_req, fb_p0_end_burst_req;
wire        fb_p0_available, fb_p0_ready, fb_p0_data_available;
wire [10:0] fb_wsrc_addr;
wire [15:0] fb_wsrc_q;
wire        fb_p0_is_fill;           // tau_gfx sideband for tau_sdram_sched_a
wire [9:0]  fb_p0_rd_len;

wire        arb_p0_available;        // ~sa_busy of the scheduler (feeds the TAU_SDRAM_BUSY counter)

// Phase 2 shared bridge boundary. The mapped-window client can be enabled only
// in the explicitly flagged diagnostic build; normal builds drive it inactive
// at tau_soc and diagnostic MMIO always traverses the owner mux.
wire sdram_mux_busy, sdram_mux_diag_done;
wire [31:0] sdram_mux_diag_rdata;
wire sdram_mux_start, sdram_mux_write, sdram_mux_wb_start;
wire [24:0] sdram_mux_addr;
wire [31:0] sdram_mux_wdata;
wire [3:0] sdram_mux_be;
// Unused and removed by synthesis in macro-off builds; consumed only by the
// opt-in Phase-2 diagnostic overlay below.
wire sdram_bridge_write_seen, sdram_bridge_op_write;
wire sdram_bridge_wdata_all_ones, sdram_bridge_be_all_enabled;
wire sdram_bridge_lo_write_accepted, sdram_bridge_hi_write_accepted;
wire sdram_bridge_follow_read_seen, sdram_bridge_follow_read_data_zero;
wire sdram_bridge_follow_read_data_all_ones;
wire sdram_arb_p0_cpu_selected;
wire sdram_ctrl_write_latched, sdram_ctrl_write_data_all_ones;
wire sdram_ctrl_write_be_all_enabled, sdram_ctrl_write_command;
wire sdram_ctrl_write_dq_enabled, sdram_ctrl_write_dq_all_ones;
wire sdram_ctrl_write_dqm_unmasked, sdram_ctrl_follow_read_seen;
wire sdram_ctrl_follow_read_data_seen, sdram_ctrl_follow_read_data_zero;
wire sdram_ctrl_follow_read_data_all_ones;
tau_sdram_bridge_mux u_sdram_bridge_mux (
    .clk(clk_sys), .rst(cpu_reset),
    .diag_req(soc_sdram_start), .diag_write(soc_sdram_write),
    .diag_addr(soc_sdram_addr), .diag_wdata(soc_sdram_wdata), .diag_be(soc_sdram_byte_en),
    .wb_req(soc_sdram_wb_req), .wb_write(soc_sdram_wb_write),
    .wb_addr(soc_sdram_wb_addr), .wb_wdata(soc_sdram_wb_wdata),
    .wb_be(soc_sdram_wb_byte_en), .wb_accept(soc_sdram_wb_accept),
    .diag_done(sdram_mux_diag_done), .wb_done(soc_sdram_wb_done),
    .diag_rdata(sdram_mux_diag_rdata), .wb_rdata(soc_sdram_wb_rdata), .busy(sdram_mux_busy),
    .bridge_start(sdram_mux_start), .bridge_write(sdram_mux_write),
    .bridge_addr(sdram_mux_addr), .bridge_wdata(sdram_mux_wdata), .bridge_be(sdram_mux_be),
    .bridge_wb_start(sdram_mux_wb_start),
    .bridge_busy(soc_sdram_busy), .bridge_done(soc_sdram_done), .bridge_rdata(soc_sdram_rdata)
);

// ---- Tau Alpha scheduler path: the only SDRAM path (D-T13, 2026-10-31; the old controller, arbiter and CPU bridge were deleted after TAU DEV 201 ran on a Pocket) ----
// docs/features/SDRAM_SCHED_A_NOTES.md. PHY + tau_sdram_sched_v (3 ports: scan-out fill, draw engine, CPU) + two thin client
// adapters. The DRAM pins are the same; the PHY needs the I/O assignments and SDC that ap_core.qsf and core_constraints.sdc carry, and the macro TAU_SDRAM_ALTDDIO_OUT.
wire        sa_rst_sdram, sa_busy;
wire        sa_cpu_req_valid, sa_cpu_req_ready, sa_cpu_req_we, sa_cpu_w_next, sa_cpu_r_valid, sa_cpu_r_last, sa_cpu_done;
wire [24:0] sa_cpu_req_addr;
wire [9:0]  sa_cpu_req_len, sa_cpu_w_idx;
wire [15:0] sa_cpu_w_data, sa_cpu_r_data;
wire [1:0]  sa_cpu_w_be;
wire        sa_phy_fault;
wire [15:0] sa_dbg_pmiss, sa_phy_fault_count;
wire [31:0] sa_refreshes;
wire [95:0] sa_cnt_requests, sa_cnt_words, sa_cnt_busy;
wire [47:0] sa_cnt_bad, sa_cnt_worst_wait, sa_cnt_urgent_over;
tau_sdram_a_cpu u_sdram_cpu_bridge (
    .clk_sys(clk_sys), .rst_sys(cpu_reset),
    .sys_start(sdram_mux_start), .sys_wb_start(sdram_mux_wb_start), .sys_write(sdram_mux_write),
    .sys_addr(sdram_mux_addr), .sys_wdata(sdram_mux_wdata),
    .sys_byte_en(sdram_mux_be), .sys_busy(soc_sdram_busy),
    .sys_done(soc_sdram_done), .sys_rdata(soc_sdram_rdata),
    .clk_sdram(clk_sdram), .rst_sdram(sa_rst_sdram),
    .req_valid(sa_cpu_req_valid), .req_ready(sa_cpu_req_ready), .req_we(sa_cpu_req_we), .req_addr(sa_cpu_req_addr),
    .req_len(sa_cpu_req_len), .w_next(sa_cpu_w_next), .w_idx(sa_cpu_w_idx), .w_data(sa_cpu_w_data), .w_be(sa_cpu_w_be),
    .r_valid(sa_cpu_r_valid), .r_data(sa_cpu_r_data), .r_last(sa_cpu_r_last), .done(sa_cpu_done)
);
// Per-port statistics of sched_v (requests, words, busy cycles, worst wait, urgent over the bound, bad requests; ports 0 scan-out, 1 engine, 2 CPU) read through a snapshot window in MMIO 0x1D4/0x1D8.
`ifdef TAU_SDA_ON
tau_sdr_stat_win u_sdr_stat_win (
    .clk_sys(clk_sys), .rst_sys(cpu_reset), .sel_we(soc_sda_we), .sel_wd(soc_sda_wd), .status(soc_sda_status), .val(soc_sda_val),
    .clk_sdram(clk_sdram), .cnt_requests(sa_cnt_requests), .cnt_words(sa_cnt_words), .cnt_busy(sa_cnt_busy),
    .cnt_bad(sa_cnt_bad), .cnt_worst_wait(sa_cnt_worst_wait), .cnt_urgent_over(sa_cnt_urgent_over)
);
`else
assign soc_sda_status = 32'd0, soc_sda_val = 32'd0;   // TAU_NO_SDA: no statistics window
`endif
tau_sdram_sched_a #(.CNT_EN(`TAU_SDA_EN), .MAX_LEN(`TAU_WIDE_DRAW_EN ? 640 : 512)) u_sdram_sched_a (
    .clk(clk_sdram), .rst_in(~pll_locked), .rst_out(sa_rst_sdram), .init_done(sdram_init_complete), .busy(sa_busy),
    .p0_addr(fb_p0_addr), .p0_data(fb_p0_data), .p0_byte_en(fb_p0_byte_en), .p0_wr_len(fb_p0_wr_len),
    .p0_wr_stream(fb_p0_wr_stream), .p0_wr_req(fb_p0_wr_req), .p0_rd_req(fb_p0_rd_req),
    .p0_end_burst_req(fb_p0_end_burst_req), .p0_is_fill(fb_p0_is_fill), .p0_rd_len(fb_p0_rd_len),
    .p0_q(fb_p0_q), .p0_available(fb_p0_available), .p0_ready(fb_p0_ready), .p0_data_available(fb_p0_data_available),
    .wsrc_addr(fb_wsrc_addr), .wsrc_q(fb_wsrc_q),
    .cpu_req_valid(sa_cpu_req_valid), .cpu_req_ready(sa_cpu_req_ready), .cpu_req_we(sa_cpu_req_we),
    .cpu_req_addr(sa_cpu_req_addr), .cpu_req_len(sa_cpu_req_len), .cpu_w_next(sa_cpu_w_next), .cpu_w_idx(sa_cpu_w_idx),
    .cpu_w_data(sa_cpu_w_data), .cpu_w_be(sa_cpu_w_be), .cpu_r_valid(sa_cpu_r_valid), .cpu_r_data(sa_cpu_r_data),
    .cpu_r_last(sa_cpu_r_last), .cpu_done(sa_cpu_done),
    .cnt_requests(sa_cnt_requests), .cnt_words(sa_cnt_words), .cnt_busy(sa_cnt_busy), .cnt_bad(sa_cnt_bad),
    .cnt_worst_wait(sa_cnt_worst_wait), .cnt_urgent_over(sa_cnt_urgent_over), .dbg_pmiss(sa_dbg_pmiss),
    .phy_fault(sa_phy_fault), .phy_fault_count(sa_phy_fault_count), .refreshes(sa_refreshes),
    .dram_a(dram_a), .dram_ba(dram_ba), .dram_dq(dram_dq), .dram_dqm(dram_dqm), .dram_clk(dram_clk),
    .dram_cke(dram_cke), .dram_ras_n(dram_ras_n), .dram_cas_n(dram_cas_n), .dram_we_n(dram_we_n)
);
// the busy-cycle counter (TAU_SDRAM_BUSY) keeps its meaning: "a request is pending or outstanding on any port"
assign arb_p0_available = ~sa_busy;
// the old controller's Phase 2 probe taps do not exist on this path
assign sdram_bridge_write_seen = 1'b0, sdram_bridge_op_write = 1'b0, sdram_bridge_wdata_all_ones = 1'b0,
       sdram_bridge_be_all_enabled = 1'b0, sdram_bridge_lo_write_accepted = 1'b0, sdram_bridge_hi_write_accepted = 1'b0,
       sdram_bridge_follow_read_seen = 1'b0, sdram_bridge_follow_read_data_zero = 1'b0, sdram_bridge_follow_read_data_all_ones = 1'b0,
       sdram_arb_p0_cpu_selected = 1'b0, sdram_ctrl_write_latched = 1'b0, sdram_ctrl_write_data_all_ones = 1'b0,
       sdram_ctrl_write_be_all_enabled = 1'b0, sdram_ctrl_write_command = 1'b0, sdram_ctrl_write_dq_enabled = 1'b0,
       sdram_ctrl_write_dq_all_ones = 1'b0, sdram_ctrl_write_dqm_unmasked = 1'b0, sdram_ctrl_follow_read_seen = 1'b0,
       sdram_ctrl_follow_read_data_seen = 1'b0, sdram_ctrl_follow_read_data_zero = 1'b0, sdram_ctrl_follow_read_data_all_ones = 1'b0;

wire [23:0] vid_rgb_w;
wire        vid_hs_w, vid_vs_w, vid_de_w;

// The probe is excluded from normal builds. It records the first mapped CPU
// transaction in clk_sys and displays 49 persistent eight-pixel cells in the
// top active scan lines. Green means the corresponding bit was observed;
// red means it was not. This remains useful after a CPU-side stall.
`ifdef TAU_PHASE2_PROBE
wire [48:0] sdram_probe_bits;
tau_sdram_cpu_window_probe
`ifdef TAU_PHASE2_MUX_PROBE
    #(.RETURN_PATH_MODE(3))
`else
`ifdef TAU_PHASE2_ADAPTER_PROBE
    #(.RETURN_PATH_MODE(2))
`else
`ifdef TAU_PHASE2_RETURN_PROBE
    #(.RETURN_PATH_MODE(1))
`endif
`endif
`endif
u_sdram_cpu_window_probe (
    .clk(clk_sys), .rst(cpu_reset),
    .cpu_req(soc_sdram_wb_debug_cpu_req), .cpu_we(soc_sdram_wb_debug_we),
    .cpu_wdata(soc_sdram_wb_debug_wdata),
    .cpu_cti(soc_sdram_wb_debug_cti),
    .cpu_sel(soc_sdram_wb_debug_sel), .adapter_req(soc_sdram_wb_req),
    .mux_accept(soc_sdram_wb_accept), .mux_start(sdram_mux_start),
    .bridge_busy(soc_sdram_busy), .bridge_done(soc_sdram_done),
    .adapter_done(soc_sdram_wb_done), .mux_done(soc_sdram_wb_done),
    .mux_rdata(soc_sdram_wb_rdata), .wb_ack(soc_sdram_wb_debug_ack),
    .adapter_rdata(soc_sdram_wb_debug_adapter_rdata),
    .unsupported(soc_sdram_wb_debug_unsupported),
    .adapter_write(soc_sdram_wb_write), .adapter_wdata(soc_sdram_wb_wdata),
    .adapter_be(soc_sdram_wb_byte_en), .mux_wb_start(sdram_mux_wb_start),
    .mux_write(sdram_mux_write), .mux_wdata(sdram_mux_wdata), .mux_be(sdram_mux_be),
    .bridge_write_seen(sdram_bridge_write_seen), .bridge_op_write(sdram_bridge_op_write),
    .bridge_wdata_all_ones(sdram_bridge_wdata_all_ones),
    .bridge_be_all_enabled(sdram_bridge_be_all_enabled),
    .bridge_lo_write_accepted(sdram_bridge_lo_write_accepted),
    .bridge_hi_write_accepted(sdram_bridge_hi_write_accepted),
    .ctrl_write_latched(sdram_ctrl_write_latched),
    .ctrl_write_data_all_ones(sdram_ctrl_write_data_all_ones),
    .ctrl_write_be_all_enabled(sdram_ctrl_write_be_all_enabled),
    .ctrl_write_command(sdram_ctrl_write_command),
    .ctrl_write_dq_enabled(sdram_ctrl_write_dq_enabled),
    .ctrl_write_dq_all_ones(sdram_ctrl_write_dq_all_ones),
    .ctrl_write_dqm_unmasked(sdram_ctrl_write_dqm_unmasked),
    .ctrl_follow_read_seen(sdram_ctrl_follow_read_seen),
    .ctrl_follow_read_data_seen(sdram_ctrl_follow_read_data_seen),
    .ctrl_follow_read_data_zero(sdram_ctrl_follow_read_data_zero),
    .ctrl_follow_read_data_all_ones(sdram_ctrl_follow_read_data_all_ones),
    .bridge_follow_read_seen(sdram_bridge_follow_read_seen),
    .bridge_follow_read_data_zero(sdram_bridge_follow_read_data_zero),
    .bridge_follow_read_data_all_ones(sdram_bridge_follow_read_data_all_ones),
    .cpu_ack(soc_sdram_wb_debug_cpu_ack),
    .cpu_rdata(soc_sdram_wb_debug_cpu_rdata),
    .bits(sdram_probe_bits)
);

reg [48:0] sdram_probe_bits_vid_1, sdram_probe_bits_vid_2;
reg        sdram_probe_de_d;
reg [8:0]  sdram_probe_x;
reg [8:0]  sdram_probe_y;
always @(posedge clk_vid) begin
    sdram_probe_bits_vid_1 <= sdram_probe_bits;
    sdram_probe_bits_vid_2 <= sdram_probe_bits_vid_1;
    sdram_probe_de_d <= vid_de_w;
    if (vid_vs_w) sdram_probe_y <= 9'd0;
    else if (vid_de_w && !sdram_probe_de_d) sdram_probe_y <= sdram_probe_y + 1'd1;
    if (!vid_de_w) sdram_probe_x <= 9'd0;
    else if (!sdram_probe_de_d) sdram_probe_x <= 9'd0;
    else sdram_probe_x <= sdram_probe_x + 1'd1;
end
wire sdram_probe_pixel = vid_de_w && (sdram_probe_y < 9'd8) &&
    (sdram_probe_x < 9'd392) && sdram_probe_bits_vid_2[sdram_probe_x[8:3]];
wire sdram_probe_bar = vid_de_w && (sdram_probe_y < 9'd8) &&
    (sdram_probe_x < 9'd392);
`endif

tau_cdc_sync1 #(.STAGES(3)) u_text_light_sync (.clk_dst(clk_sdram), .d_src(soc_text_light), .q_dst(fb_text_light));
tau_cdc_sync1 #(.STAGES(3)) u_dbuf_cpu_buf_sync (.clk_dst(clk_sdram), .d_src(soc_dbuf_cpu_buf), .q_dst(fb_dbuf_cpu_buf));   // Helios H2 (B-340), same treatment as text_light

tau_gfx #(.WIDE_RASTER(`TAU_WIDE_RASTER_EN), .WIDE_DRAW(`TAU_WIDE_DRAW_EN), .WIDE_TEST(`TAU_WIDE_TEST_EN), .BLIT_BLEND_ENABLE(`TAU_BLIT_BLEND_EN), .DBUF_ENABLE(`TAU_DBUF_EN), .FONT_RAM_ENABLE(`TAU_FONT_RAM_EN)) u_fb (
    .reset    (~pll_locked),
    .clk_sys  (clk_sys),
    .clk_sdram(clk_sdram),
    .clk_vid  (clk_vid),

    .cmd_push  (soc_fb_cmd_push),
    .cmd_op    (soc_fb_cmd_op),
    .cmd_addr  (soc_fb_cmd_addr),
    .cmd_w     (soc_fb_cmd_w),
    .cmd_h     (soc_fb_cmd_h),
    .cmd_fg    (soc_fb_cmd_fg),
    .cmd_bg    (soc_fb_cmd_bg),
    .cmd_glyph (soc_fb_cmd_glyph),
    .cmd_sx    (soc_fb_cmd_sx),
    .cmd_sy    (soc_fb_cmd_sy),
    .cmd_glyph_hi (soc_fb_cmd_glyph_hi),
    .font_we      (soc_font_we),
    .font_waddr   (soc_font_waddr),
    .font_wdata   (soc_font_wdata),
    .cmd_full  (soc_fb_cmd_full),
    .text_light(fb_text_light),

    .blt_src_base   (soc_blt_src_base),
    .blt_src_stride (soc_blt_src_stride),
    .blt_dst_base   (soc_blt_dst_base),
    .blt_dst_stride (soc_blt_dst_stride),
    .blt_key_en     (soc_blt_key_en),
    .blt_key        (soc_blt_key),
    .blt_blend_en   (soc_blt_blend_en),
    .blt_blend_mode (soc_blt_blend_mode),
    .blt_blend_alpha(soc_blt_blend_alpha),
    .blt_reindex    (soc_blt_reindex),

    .clut_wr   (soc_clut_wr),
    .clut_waddr(soc_clut_waddr),
    .clut_wdata(soc_clut_wdata),
    .rc_cut_lut(soc_rc_cut_lut),

    // Helios H2 (B-340): tied to constant 0 at this instantiation when TAU_DBUF is not defined --
    // matching DBUF_ENABLE=0's own no-op, belt and suspenders (tau_soc.v also only ever drives these
    // from real logic under `ifdef TAU_DBUF`, see its own comment).
`ifdef TAU_DBUF
    .dbuf_cpu_buf     (fb_dbuf_cpu_buf),
    .dbuf_flip_req_tgl(soc_dbuf_flip_req_tgl),
    .dbuf_disp_buf    (soc_dbuf_disp_buf),
    .dbuf_flip_pending(soc_dbuf_flip_pending),
`else
    .dbuf_cpu_buf     (1'b0),
    .dbuf_flip_req_tgl(1'b0),
    .dbuf_disp_buf    (),
    .dbuf_flip_pending(),
`endif

    .sdram_init_complete(sdram_init_complete),
    .p0_addr(fb_p0_addr), .p0_data(fb_p0_data), .p0_byte_en(fb_p0_byte_en),
    .p0_wr_len(fb_p0_wr_len), .p0_q(fb_p0_q),
    .p0_wr_stream(fb_p0_wr_stream), .wsrc_addr(fb_wsrc_addr), .wsrc_q(fb_wsrc_q),
    .p0_wr_req(fb_p0_wr_req), .p0_rd_req(fb_p0_rd_req), .p0_end_burst_req(fb_p0_end_burst_req),
    .p0_available(fb_p0_available), .p0_ready(fb_p0_ready), .p0_data_available(fb_p0_data_available),
    .p0_is_fill(fb_p0_is_fill), .p0_rd_len(fb_p0_rd_len),

    .video_rgb(vid_rgb_w), .video_de(vid_de_w), .video_hs(vid_hs_w), .video_vs(vid_vs_w), .wide_req((`TAU_WIDE_TEST_EN != 0) ? osnotify_docked : soc_wide_req), .wide_act(vid_wide_act), .scan_vc(vid_vc_w),
    .gfx_idle(soc_gfx_idle), .gfx_fence(soc_gfx_fence), .gfx_free(soc_gfx_free), .gfx_ovf(soc_gfx_ovf), .gfx_underflow(soc_gfx_underflow)
);

`ifdef TAU_DOCKPROBE
// Docked 16:9 test picture (R2, DOCKED_16_9_SPEC.md section 8): the 640 x 360 raster of tau_scanout_wide at the 24 MHz pixel clock (TAU_VID24 is required), filled by
// tau_dock_probe instead of the draw engine, replaces the video outputs above. The player keeps running (audio, buttons); the engine's own scanout runs unused.
`ifndef TAU_VID24
`error "TAU_DOCKPROBE needs TAU_VID24 (the 24 MHz pixel clock)"
`endif
wire        dp_lb_we, dp_done_inc, dp_seen, dp_rt, dp_vt, dp_de, dp_hs, dp_vs;
wire [10:0] dp_lb_waddr; wire [15:0] dp_lb_wdata, dp_cnt; wire [9:0] dp_done_line, dp_fl; wire [23:0] dp_rgb; wire [8:0] dp_vc;
tau_dock_probe u_dock_probe (.clk_sdram(clk_sdram), .fill_req_tgl(dp_rt), .fill_line_req(dp_fl),
    .lb_we(dp_lb_we), .lb_waddr(dp_lb_waddr), .lb_wdata(dp_lb_wdata), .fill_done_inc(dp_done_inc), .fill_done_line(dp_done_line), .fill_seen(dp_seen));
tau_scanout_wide #(.SLOT_WIDE(3'd0)) u_scanout_wide (.wide_req(1'b1), .wide_act(), .reset(~pll_locked), .clk_sys(clk_sys), .clk_sdram(clk_sdram), .clk_vid(clk_vid), .cmd_push(1'b1),
    .lb_we(dp_lb_we), .lb_waddr(dp_lb_waddr), .lb_wdata(dp_lb_wdata), .fill_done_inc(dp_done_inc), .fill_done_line(dp_done_line), .fill_seen(dp_seen),
    .underflow_cnt(dp_cnt), .fill_req_tgl(dp_rt), .fill_line_req(dp_fl), .vblank_tgl(dp_vt),
    .video_rgb(dp_rgb), .video_de(dp_de), .video_hs(dp_hs), .video_vs(dp_vs), .scan_vc(dp_vc));
wire [23:0] vid_rgb_o = dp_rgb; wire vid_de_o = dp_de, vid_hs_o = dp_hs, vid_vs_o = dp_vs;
`else
wire [23:0] vid_rgb_o = vid_rgb_w; wire vid_de_o = vid_de_w, vid_hs_o = vid_hs_w, vid_vs_o = vid_vs_w;
`endif
`ifdef TAU_PHASE2_PROBE
assign video_rgb          = sdram_probe_bar ?
                            (sdram_probe_pixel ? 24'h40FF40 : 24'hFF3030) : vid_rgb_o;
`else
assign video_rgb          = vid_rgb_o;
`endif
assign video_rgb_clock    = clk_vid;
assign video_rgb_clock_90 = clk_vid_90;
assign video_de           = vid_de_o;
assign video_skip         = 1'b0;
assign video_vs           = vid_vs_o;
assign video_hs           = vid_hs_o;

// -- 7. Audio -------------------------------------------------------------------
// The firmware writes signed 16-bit two's complement samples to the audio register at the sample rate, so the I2S
// transmitter takes them as they are (SIGNED_INPUT 1) with no decimation.
sound_i2s #(.CHANNEL_WIDTH(16), .SIGNED_INPUT(1)) u_sound_i2s (
    .clk_mclk (clk_audio_mclk), .clk_audio (clk_sys),
    .audio_l (soc_audio_l), .audio_r (soc_audio_r), .full16 (soc_audio_full16),
    .audio_mclk (audio_mclk), .audio_dac (audio_dac), .audio_lrck (audio_lrck),
    .diag_toggle (soc_i2s_diag_toggle)
);

// -- 8b. Meter-settings save RAM (TAU_SAVE) -------------------------------------------
// The slot is `nonvolatile` with `address` 0x30000000: APF writes the file here at boot (the CPU is still in reset: the load finishes before dataslot_allcomplete)
// and reads it back at Quit (after 0010 Reset Enter). The CPU keeps it current through MMIO 0x1EC-0x1F4. Everything about it, and why the two sides cannot collide:
// src/fpga/core/tau_save_ram.sv and docs/features/meters/METER_SAVE_FILE_SPEC.md.
`ifdef TAU_SAVE
tau_save_ram #(.AW(11), .REGION(4'h3)) u_save_ram (
    .clk_74a(clk_74a), .bridge_addr(bridge_addr), .bridge_rd(bridge_rd), .bridge_wr(bridge_wr), .bridge_wr_data(bridge_wr_data), .bridge_hit(), .bridge_rdata(save_bridge_rd_data),
    .clk_sys(clk_sys), .rst_sys(cpu_reset), .idx_we(soc_save_idx_we), .idx_wd(soc_save_idx_wd), .data_we(soc_save_data_we), .data_wd(soc_save_data_wd), .data_req(soc_save_data_req),
    .idx_rd(soc_save_idx_rd), .data_rd(soc_save_data_rd), .status(soc_save_status)
);
`else
assign soc_save_idx_rd = 32'd0, soc_save_data_rd = 32'd0, soc_save_status = 32'd0;
`endif

// -- 8b2. 128 KiB slot test (TAU_SLOT128) ---------------------------------------------
// A computed 131,072-byte file behind the bridge region 0x50000000, no memory: tau_slot_probe.sv checks what the Pocket loads and serves a fresh pattern at Quit. Test core only.
`ifdef TAU_SLOT128
tau_slot_probe #(.REGION(4'h5)) u_slot_probe (
    .clk_74a(clk_74a), .rst(1'b0), .bridge_addr(bridge_addr), .bridge_rd(bridge_rd), .bridge_wr(bridge_wr), .bridge_wr_data(bridge_wr_data), .bridge_rdata(slot128_bridge_rd_data)
);
`endif

// -- 8c. Sleep record RAM and handshake (TAU_SLEEP) --------------------------------------
// A 64-word record (256 bytes, two generations) at bridge 0x40000000, kept current by the CPU through MMIO 0x68 and 0x1F8-0x1FC; tau_sleep_ctl answers the Pocket's 00A0 (save) and 00A4 (load) commands.
// The Pocket reads the blob at sleep and writes it back at wake; the CPU sees a wake as load_pending in MMIO 0x68. Details: src/fpga/core/tau_sleep_ctl.sv, docs/specs/features/playback/SLEEP_RESUME_SPEC.md.
`ifdef TAU_SLEEP
tau_save_ram #(.AW(6), .REGION(4'h4)) u_sleep_ram (
    .clk_74a(clk_74a), .bridge_addr(bridge_addr), .bridge_rd(bridge_rd), .bridge_wr(bridge_wr), .bridge_wr_data(bridge_wr_data), .bridge_hit(), .bridge_rdata(sleep_bridge_rd_data),
    .clk_sys(clk_sys), .rst_sys(cpu_reset), .idx_we(soc_slp_idx_we), .idx_wd(soc_slp_idx_wd), .data_we(soc_slp_data_we), .data_wd(soc_slp_data_wd), .data_req(soc_slp_data_req),
    .idx_rd(soc_slp_idx_rd), .data_rd(soc_slp_data_rd), .status()
);
tau_sleep_ctl u_sleep_ctl (
    .clk_74a(clk_74a), .savestate_start(savestate_start), .savestate_load(savestate_load),
    .savestate_start_ack(savestate_start_ack), .savestate_start_busy(savestate_start_busy), .savestate_start_ok(savestate_start_ok), .savestate_start_err(savestate_start_err),
    .savestate_load_ack(savestate_load_ack), .savestate_load_busy(savestate_load_busy), .savestate_load_ok(savestate_load_ok), .savestate_load_err(savestate_load_err),
    .clk_sys(clk_sys), .clr_we(soc_slp_clr_we), .clr_wd(soc_slp_clr_wd), .ctl(soc_slp_ctl)
);
`else
assign soc_slp_idx_rd = 32'd0, soc_slp_data_rd = 32'd0, soc_slp_ctl = 32'd0;
`endif

// -- 8. Persistent settings (interact.json `persist` words at 0x20000000)
`include "tau_settings_block.vh"
