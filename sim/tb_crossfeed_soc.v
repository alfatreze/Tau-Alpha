// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// 0.9 goal 9.1: the crossfeed glue in tau_soc.v (CROSSFEED_ENABLE = 1) driven by the real VexRiscv running sim/fw_crossfeed/main.c. The bench presses the keys the firmware
// waits for and checks the settled audio output after each step against the constant-input response of the block (the low-pass has unity gain at DC):
// input L 20000, R -4000, d = R - L = -24000; medium c = -7200 (L 12800, R 3200), light c = -4800 (15200, 800), strong c = -10800 (9200, 6800). HAL=1 puts the
// Halcyon engine (a unity bank) in front. +ROM=<file>.
// A constant input cannot show a wrong tick RATE (the filter settles to the same value at any rate), so the bench also counts: over 400 output samples the crossfeed must tick once per
// output sample. The reference is the resampler's own 48 kHz output tick (CYMO or HAL on) or the FIFO's sample tick (gain stage alone); with the resampler live the track rate is forced to
// 44.1 kHz, so a crossfeed that ticks at the track rate gives 367 or 368 instead of 400.
`timescale 1ns/1ps
`default_nettype none
module tb_crossfeed_soc;
    parameter HAL = 0;
    parameter CYMO = 0;      // 1: the resampler is live (the normal playback path)
    parameter BUG = 0;       // 1: the legacy write also loads the preset (the check after key Y must fail)
    reg clk = 0, clk74 = 0, rst = 1;
    always #8.333 clk = ~clk;
    always #6.734 clk74 = ~clk74;
    reg         ld_wr = 0;
    reg  [31:0] ld_addr = 0;
    reg  [7:0]  ld_data = 0;
    reg  [7:0]  rom [0:65535];
    integer     rom_n, fd, i, errors = 0;
    reg  [1023:0] romfile;
    reg  [31:0] cont_key = 0;
    wire [4:0]  set_idx;  wire set_wr;  wire [31:0] set_wdata;
    wire [15:0] audio_l, audio_r;
    tau_soc #(.HALCYON_ENABLE(1), .CROSSFEED_ENABLE(1), .CYMO_RESAMP_ENABLE(1)) u_soc (
        .clk(clk), .rst(rst), .clk_74a(clk74),
        .ld_wr(ld_wr), .ld_addr(ld_addr), .ld_data(ld_data),
        .cont_key(cont_key), .in_menu(1'b0), .docked(1'b0),
        .dataslot_update(1'b0), .dataslot_update_id(16'd0), .dataslot_update_size(32'd0),
        .dataslot_allcomplete(1'b0),
        .tgt_busy(1'b0), .tgt_done(1'b0), .tgt_seq(8'd0), .tgt_err(3'd0),
        .fb_cmd_full(1'b0), .fb_gfx_idle(1'b0), .fb_gfx_fence(32'd0), .fb_gfx_free(9'd0), .fb_gfx_ovf(16'd0), .fb_gfx_underflow(16'd0), .dt_q(32'd0),
        .set_idx(set_idx), .set_wr(set_wr), .set_wdata(set_wdata), .set_rdata(32'd0),
        .sdram_busy(1'b0), .sdram_done(1'b0), .sdram_rdata(32'd0),
        .sdram_wb_accept(1'b0), .sdram_wb_done(1'b0), .sdram_wb_rdata(32'd0),
        .xm_rdata(32'd0),
        .psram_done(1'b0), .psram_rdata(32'd0), .psram_guard(1'b0),
        .audio_l(audio_l), .audio_r(audio_r)
    );
    wire signed [15:0] sl = audio_l, sr = audio_r;
    reg [8*80-1:0] line;
    reg [7:0] seen = 0;   // bit 0 BOOT, 1 MED, 2 LIGHT, 3 STRONG, 4 OFF, 5 LEGACY
    always @(posedge clk) if (u_soc.con_wr) begin
        if (u_soc.con_char == 8'd10) begin
            $display("fw: %0s", line); $fflush();
            if (line[8*4-1:0] == "BOOT") seen[0] = 1;
            if (line[8*3-1:0] == "MED") seen[1] = 1;
            if (line[8*3-1:0] == "ACY") seen[5] = 1;
            if (line[8*5-1:0] == "LIGHT") seen[2] = 1;
            if (line[8*6-1:0] == "STRONG") seen[3] = 1;
            if (line[8*3-1:0] == "OFF") seen[4] = 1;
            line = 0;
        end else line = {line[8*79-1:0], u_soc.con_char};
    end
    task check(input signed [15:0] wl, input signed [15:0] wr, input [511:0] what);
        begin
            repeat (130000) @(posedge clk);
            if (sl < wl - 2 || sl > wl + 2 || sr < wr - 2 || sr > wr + 2) begin $display("FAIL: %0s: audio %0d,%0d want %0d,%0d", what, sl, sr, wl, wr); errors = errors + 1; end
            else $display("ok: %0s: audio %0d,%0d", what, sl, sr);
            $fflush();
        end
    endtask
    integer n_ref = 0, n_xf = 0;
    always @(posedge clk) begin
        if ((CYMO != 0 || HAL != 0) ? u_soc.cymo_tick : u_soc.pcm_sample_tick) n_ref = n_ref + 1;
        if (u_soc.g_xf.xf_tick) n_xf = n_xf + 1;
    end
    task count_ticks;
        integer r0, x0;
        begin
            r0 = n_ref; x0 = n_xf;
            while (n_ref - r0 < 400) @(posedge clk);
            if (n_xf - x0 < 399 || n_xf - x0 > 401) begin $display("FAIL: %0d crossfeed ticks in %0d output samples", n_xf - x0, n_ref - r0); errors = errors + 1; end
            else $display("ok: %0d crossfeed ticks in %0d output samples", n_xf - x0, n_ref - r0);
            $fflush();
        end
    endtask
    task press(input integer b); begin cont_key[b] <= 1; repeat (2000) @(posedge clk); cont_key[b] <= 0; repeat (4000) @(posedge clk); end endtask
    initial begin
        if (!$value$plusargs("ROM=%s", romfile)) romfile = "build/rtl/fw_crossfeed.bin";
        fd = $fopen(romfile, "rb");
        if (fd == 0) begin $display("FAIL: cannot open ROM"); $finish; end
        rom_n = $fread(rom, fd);
        $fclose(fd);
        cont_key[8] = (HAL != 0);
        cont_key[9] = (CYMO != 0);
        repeat (4) @(posedge clk);
        for (i = 0; i < rom_n; i = i + 1) begin ld_addr <= i; ld_data <= rom[i]; ld_wr <= 1; @(posedge clk); end
        ld_wr <= 0; repeat (4) @(posedge clk);
        rst <= 0;
        wait (u_soc.pcm_sample_tick); wait (u_soc.fifo_l === 16'sd20000);
        check(20000, -4000, "mode 0: the audio is the input");
        if (CYMO != 0) force u_soc.pcm_rate = 32'd3156801;      // 44.1 kHz at 60 MHz
        press(4); check(12800, 3200, "medium");
        count_ticks;
        press(5); check(15200, 800, "light");
        press(6); check(9200, 6800, "strong");
        press(7); check(9200, 6800, "a legacy write leaves the preset alone");
        press(4); check(20000, -4000, "mode 0 again");
        if (!(seen[5:0] == 6'h3F)) begin $display("FAIL: firmware did not reach every step (seen %b)", seen); errors = errors + 1; end
        if (errors == 0) $display("PASSED: tb_crossfeed_soc (HAL=%0d CYMO=%0d)", HAL, CYMO); else $display("FAILED: %0d errors", errors);
        $finish;
    end
    initial forever begin #20_000_000; $display("t=%0t fifo_l=%0d audio=%0d,%0d", $time, u_soc.fifo_l, sl, sr); $fflush(); end
    initial begin #900_000_000; $display("FAIL: timeout"); $finish; end
endmodule
