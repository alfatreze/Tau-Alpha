// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tb_sleep_soc.v -- the sleep block (tau_sleep_ctl.sv + the 64-word record RAM) with the real CPU in tau_soc.v (firmware sim/fw_sleep/main.c) and the Pocket played by the bench:
//   the firmware writes a two-generation record through the MMIO window and prints READY; the bench then saves (00A0, as core_bridge_cmd.v holds the request until the ack), reads the blob over the bridge
//   (one priming transaction, the one-word lag) and compares it with the words the firmware wrote (decoded here with the bench's own CRC); then it writes another blob (+BLOB=<file>: CPU-order words of two generations, made
//   by sim/test_sleep_soc.py with an independent model) over the bridge and asks for the load (00A4); the firmware sees load_pending, decodes it and clears the flag.
// OFF = 1 is the mutant "the block is left out of the SoC" (SLEEP_ENABLE 0); BUG is passed to tau_sleep_ctl. +ROM=<file>.
`timescale 1ns/1ps
`default_nettype none
module tb_sleep_soc;
    parameter OFF = 0;
    parameter BUG = 0;
    parameter WORDS = 64;
    reg clk = 0, clk74 = 0, rst = 1;
    always #7.5 clk = ~clk;                       // 66.667 MHz, the shipped clk_sys
    always #6.734 clk74 = ~clk74;
    reg         ld_wr = 0; reg [31:0] ld_addr = 0; reg [7:0] ld_data = 0;
    reg  [7:0]  rom [0:131071];
    integer     rom_n, fd, i, errors = 0, fails = 0;
    reg  [1023:0] romfile, blobfile;
    wire [4:0]  set_idx; wire set_wr; wire [31:0] set_wdata; wire [15:0] audio_l, audio_r;
    reg  [31:0] bridge_addr = 0, bridge_wr_data = 0; reg bridge_wr = 0, bridge_rd = 0;
    wire        bridge_hit; wire [31:0] slp_rd;
    wire        s_idx_we, s_data_we, s_data_req, s_clr_we; wire [31:0] s_idx_wd, s_data_wd, s_clr_wd, s_idx_rd, s_data_rd, s_status, s_ctl;     // s_status: the RAM's own status word, not wired to the CPU
    reg  s_start = 0, s_load = 0;
    wire a1, b1, o1, e1, a2, b2, o2, e2;
    tau_save_ram #(.AW(6), .REGION(4'h4)) u_ram (.clk_74a(clk74), .bridge_addr(bridge_addr), .bridge_rd(bridge_rd), .bridge_wr(bridge_wr), .bridge_wr_data(bridge_wr_data), .bridge_hit(bridge_hit), .bridge_rdata(slp_rd),
        .clk_sys(clk), .rst_sys(rst), .idx_we(s_idx_we), .idx_wd(s_idx_wd), .data_we(s_data_we), .data_wd(s_data_wd), .data_req(s_data_req), .idx_rd(s_idx_rd), .data_rd(s_data_rd), .status(s_status));
    tau_sleep_ctl #(.BUG(BUG)) u_ctl (.clk_74a(clk74), .savestate_start(s_start), .savestate_load(s_load),
        .savestate_start_ack(a1), .savestate_start_busy(b1), .savestate_start_ok(o1), .savestate_start_err(e1), .savestate_load_ack(a2), .savestate_load_busy(b2), .savestate_load_ok(o2), .savestate_load_err(e2),
        .clk_sys(clk), .clr_we(s_clr_we), .clr_wd(s_clr_wd), .ctl(s_ctl));
    tau_soc #(.SLEEP_ENABLE(OFF == 0)) u_soc (
        .clk(clk), .rst(rst), .clk_74a(clk74),
        .ld_wr(ld_wr), .ld_addr(ld_addr), .ld_data(ld_data),
        .cont_key(32'd0), .in_menu(1'b0), .docked(1'b0),
        .dataslot_update(1'b0), .dataslot_update_id(16'd0), .dataslot_update_size(32'd0), .dataslot_allcomplete(1'b0),
        .tgt_busy(1'b0), .tgt_done(1'b0), .tgt_seq(8'd0), .tgt_err(3'd0),
        .fb_cmd_full(1'b0), .fb_gfx_idle(1'b0), .fb_gfx_fence(32'd0), .fb_gfx_free(9'd0), .fb_gfx_ovf(16'd0), .fb_gfx_underflow(16'd0), .dt_q(32'd0),
        .set_idx(set_idx), .set_wr(set_wr), .set_wdata(set_wdata), .set_rdata(32'd0),
        .sdram_busy(1'b0), .sdram_done(1'b0), .sdram_rdata(32'd0), .sdram_wb_accept(1'b0), .sdram_wb_done(1'b0), .sdram_wb_rdata(32'd0),
        .xm_rdata(32'd0), .psram_done(1'b0), .psram_rdata(32'd0), .psram_guard(1'b0),
        .rtc_valid(1'b0), .rtc_epoch_seconds(32'd0), .rtc_date_bcd(32'd0), .rtc_time_bcd(32'd0),
        .sda_status(32'd0), .sda_val(32'd0), .i2s_diag_toggle(1'b0),
        .slp_idx_we(s_idx_we), .slp_idx_wd(s_idx_wd), .slp_data_we(s_data_we), .slp_data_wd(s_data_wd), .slp_data_req(s_data_req), .slp_clr_we(s_clr_we), .slp_clr_wd(s_clr_wd),
        .slp_idx_rd(s_idx_rd), .slp_data_rd(s_data_rd), .slp_ctl(s_ctl),
        .audio_l(audio_l), .audio_r(audio_r)
    );
    function [31:0] bswap(input [31:0] v); bswap = {v[7:0], v[15:8], v[23:16], v[31:24]}; endfunction
    task b_write(input [31:0] a, input [31:0] d); begin @(posedge clk74); bridge_addr <= a; bridge_wr_data <= d; repeat (2) @(posedge clk74); bridge_wr <= 1; @(posedge clk74); bridge_wr <= 0; repeat (3) @(posedge clk74); end endtask
    reg [31:0] b_got;
    task b_read(input [31:0] a); begin @(posedge clk74); bridge_addr <= a; repeat (4) @(posedge clk74); b_got = slp_rd; bridge_rd <= 1; @(posedge clk74); bridge_rd <= 0; repeat (2) @(posedge clk74); end endtask
    reg [31:0] got [0:WORDS-1]; reg [31:0] blob [0:WORDS-1];
    task read_all; integer k; begin b_read(32'h4000_0000); for (k = 0; k < WORDS; k = k + 1) begin b_read(32'h4000_0000 + 4*(k + 1)); got[k] = b_got; end end endtask
    reg got_ack;
    task host_start; integer t; begin got_ack = 0; @(posedge clk74); s_start <= 1; for (t = 0; t < 40 && !got_ack; t = t + 1) begin @(posedge clk74); if (a1) got_ack = 1; end s_start <= 0; repeat (6) @(posedge clk74); end endtask
    task host_load;  integer t; begin got_ack = 0; @(posedge clk74); s_load  <= 1; for (t = 0; t < 40 && !got_ack; t = t + 1) begin @(posedge clk74); if (a2) got_ack = 1; end s_load  <= 0; repeat (6) @(posedge clk74); end endtask
    // the firmware's console
    reg [8*80-1:0] line; reg [31:0] last4 = 0; reg ready = 0, done = 0;
    always @(posedge clk) if (u_soc.con_wr) begin
        last4 = {last4[23:0], u_soc.con_char};
        if (last4 == "FAIL") begin fails = fails + 1; errors = errors + 1; end
        if (u_soc.con_char == 8'd10) begin
            $display("fw: %0s", line);
            if (line[8*5-1:0] == "READY") ready = 1;
            if (line[8*4-1:0] == "DONE") done = 1;
            line = 0;
        end else line = {line[8*79-1:0], u_soc.con_char};
    end
    task fw_rom_load; begin
        if (!$value$plusargs("ROM=%s", romfile)) romfile = "build/rtl/fw_sleep.bin";
        fd = $fopen(romfile, "rb"); if (fd == 0) begin $display("FAIL: cannot open ROM"); $finish; end
        rom_n = $fread(rom, fd); $fclose(fd);
        for (i = 0; i < rom_n; i = i + 1) begin ld_addr <= i; ld_data <= rom[i]; ld_wr <= 1; @(posedge clk); end
        ld_wr <= 0; repeat (4) @(posedge clk);
    end endtask
    // the CRC-32 of 31 words (little-endian bytes), as the bench's own check of what the firmware wrote
    function [31:0] crc31(input integer g); integer w, b, kk; reg [31:0] c, x; begin
        c = 32'hFFFF_FFFF;
        for (w = 0; w < 31; w = w + 1) begin x = bswap(got[32*g + w]); for (b = 0; b < 4; b = b + 1) begin c = c ^ x[8*b +: 8]; for (kk = 0; kk < 8; kk = kk + 1) c = (c >> 1) ^ (32'hEDB8_8320 & {32{c[0]}}); end end
        crc31 = ~c; end endfunction
    integer k;
    initial begin
        repeat (4) @(posedge clk);
        fw_rom_load;
        if (!$value$plusargs("BLOB=%s", blobfile)) blobfile = "build/rtl/sleep_blob.hex";
        $readmemh(blobfile, blob);                                                                      // the CPU-order words of the two generations the Pocket will write back
        rst <= 0;  wait (ready); repeat (50) @(posedge clk);
        // the Pocket saves: 00A0 with the start request, then reads the blob
        host_start;
        if (!got_ack) begin errors = errors + 1; $display("FAIL: 00A0 was not acknowledged"); end
        if (!o1 || b1 || e1) begin errors = errors + 1; $display("FAIL: 00A0 does not report done"); end
        read_all;
        // generation 0 = sequence 6, generation 1 = sequence 5, as the firmware wrote them; the bus words are byte-swapped
        if (bswap(got[0]) !== 32'h54534C50 || bswap(got[32]) !== 32'h54534C50) begin errors = errors + 1; $display("FAIL: blob magic %08x %08x", bswap(got[0]), bswap(got[32])); end
        if (bswap(got[2]) !== 32'd6 || bswap(got[34]) !== 32'd5) begin errors = errors + 1; $display("FAIL: blob sequence %0d %0d", bswap(got[2]), bswap(got[34])); end
        if (bswap(got[31]) !== crc31(0) || bswap(got[63]) !== crc31(1)) begin errors = errors + 1; $display("FAIL: blob CRC %08x/%08x want %08x/%08x", bswap(got[31]), bswap(got[63]), crc31(0), crc31(1)); end
        if (bswap(got[11]) !== 32'd800000 || bswap(got[43]) !== 32'd777777) begin errors = errors + 1; $display("FAIL: blob position"); end
        // the Pocket wakes the core: writes the blob back, then 00A4 with the load request
        for (k = 0; k < WORDS; k = k + 1) b_write(32'h4000_0000 + 4*k, bswap(blob[k]));
        host_load;
        if (!got_ack) begin errors = errors + 1; $display("FAIL: 00A4 was not acknowledged"); end
        if (!o2 || b2 || e2) begin errors = errors + 1; $display("FAIL: 00A4 does not report done"); end
        wait (done); repeat (50) @(posedge clk);
        if (s_ctl[0] !== 1'b0) begin errors = errors + 1; $display("FAIL: load_pending still set at the end"); end
        if (errors == 0) $display("PASSED: tb_sleep_soc"); else $display("FAILED: %0d errors", errors);
        $finish;
    end
    always @(posedge clk) if (fails != 0) begin repeat (20) @(posedge clk); $display("FAILED: %0d firmware checks failed", fails); $finish; end
    initial begin #400_000_000; $display("FAIL: timeout"); $finish; end
endmodule
