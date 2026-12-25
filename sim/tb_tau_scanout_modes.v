// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
`timescale 1ps/1ps
// tau_scanout_wide, the switch between the 400 and the 640 picture (handheld / docked). wide_req changes in the middle of a frame, 400 -> 640 -> 400. Expected, from
// Analogue's bus documentation (set scaler slot "to take effect on the next frame"): every frame has 360 lines of ONE width and 400,000 clocks; the word after DE falls carries
// the slot and nothing else is non-zero outside DE; the slot a frame asks for is the width of the NEXT frame; every active pixel is the pattern of its line and column in both
// widths. BUG=1..4 must FAIL: slot asked too late, width changed inside a frame, no slot word, 401 columns.
module tb_tau_scanout_modes;
    parameter BUG = 0;
    reg clk_sdram = 0, clk_sys = 0, clk_vid = 0;
    always #5000  clk_sdram = ~clk_sdram;
    always #8333  clk_sys   = ~clk_sys;
    always #20833 clk_vid   = ~clk_vid;
    reg reset = 1, wide_req = 0, cmd_push = 0, lb_we = 0, inc = 0, seen = 0;
    reg [10:0] wa = 0; reg [15:0] wd = 0; reg [9:0] done_line = 0;
    wire [15:0] cnt; wire rt, vt, de, hs, vs, act; wire [9:0] fl; wire [23:0] rgb; wire [8:0] svc;
    tau_scanout_wide #(.BUG_SLOT_LATE(BUG==1), .BUG_MID_FRAME(BUG==2), .BUG_NO_SLOT(BUG==3), .BUG_NARROW_W(BUG==4)) dut (
        .reset(reset), .clk_sys(clk_sys), .clk_sdram(clk_sdram), .clk_vid(clk_vid), .wide_req(wide_req), .wide_act(act), .cmd_push(cmd_push),
        .lb_we(lb_we), .lb_waddr(wa), .lb_wdata(wd), .fill_done_inc(inc), .fill_done_line(done_line), .fill_seen(seen),
        .underflow_cnt(cnt), .fill_req_tgl(rt), .fill_line_req(fl), .vblank_tgl(vt),
        .video_rgb(rgb), .video_de(de), .video_hs(hs), .video_vs(vs), .scan_vc(svc));

    function [15:0] pat(input [9:0] line, input [9:0] x); pat = line * 16'd7919 + x * 16'd31 + 16'd1; endfunction
    function [23:0] ex(input [15:0] w); ex = {w[15:11], 3'b000, w[10:5], 2'b00, w[4:0], 3'b000}; endfunction

    // the engine: writes 640 words of the requested line
    reg [2:0] rs = 0; reg busy = 0; reg [9:0] line = 0, x = 0;
    always @(posedge clk_sdram) begin
        rs <= {rs[1:0], rt}; lb_we <= 0; inc <= 0;
        if (rs[2] !== rs[1] && !reset) begin busy <= 1; line <= fl; x <= 0; end
        else if (busy) begin
            lb_we <= 1; wa <= {line[0], x}; wd <= pat(line, x); x <= x + 1;
            if (x == 10'd639) begin busy <= 0; done_line <= line; inc <= 1; seen <= 1; end
        end
    end

    // the checks: a frame runs from vsync to vsync
    integer frame = 0, clks = 0, rows = 0, col = 0, w = -1, slot = -1, errors = 0, seen_w = 0, i; reg p_de = 0, p_vs = 0;
    integer fw [0:15]; integer fs [0:15];
    task bad(input [8*48-1:0] m, input integer v); begin errors = errors + 1; if (errors < 12) $display("FAIL: frame %0d: %0s (%0d)", frame, m, v); end endtask
    always @(posedge clk_vid) begin
        #300;
        if (!reset) begin
            clks = clks + 1;
            if (vs && !p_vs) begin
                if (frame >= 1) begin
                    if (clks !== 400000) bad("clocks in the frame", clks);
                    if (rows !== 360) bad("active lines", rows);
                end
                fw[frame] = w; fs[frame] = slot; frame = frame + 1; clks = 0; rows = 0; w = -1; slot = -1;
            end
            if (de) begin
                if (!p_de) begin col = 0; rows = rows + 1; end
                if (frame >= 1 && rgb !== ex(pat(rows - 1, col))) bad("a wrong pixel in column", col);
                col = col + 1;
            end else if (p_de) begin
                if (w < 0) w = col; else if (w !== col) bad("two widths in one frame", col);
                if (rgb[23:16] !== 0 || rgb[12:0] !== 0) bad("not a set-slot word", rgb);
                if (slot < 0) slot = rgb[15:13]; else if (slot !== rgb[15:13]) bad("two slots in one frame", rgb[15:13]);
            end else if (rgb !== 24'd0) bad("not black outside the picture", rgb);
            p_de = de; p_vs = vs;
        end
    end
    initial begin
        repeat (10) @(posedge clk_vid); reset = 0; cmd_push = 1;
        wait (frame == 3); repeat (123456) @(posedge clk_vid); wide_req = 1;
        wait (frame == 7); repeat (150001) @(posedge clk_vid); wide_req = 0;
        wait (frame == 11);
        for (i = 1; i < 11; i = i + 1) begin
            if (fw[i] !== 400 && fw[i] !== 640) bad("width", fw[i]);
            if (fw[i] == 640) seen_w = seen_w + 1;
            if (i < 10 && fs[i] !== (fw[i + 1] == 640 ? 1 : 0)) begin errors = errors + 1; $display("FAIL: frame %0d asks for slot %0d, the next one is %0d wide", i, fs[i], fw[i + 1]); end
        end
        if (fw[1] !== 400 || fw[7] !== 640 || fw[10] !== 400 || seen_w !== 4) begin errors = errors + 1; $display("FAIL: the widths do not follow the request (%0d wide frames)", seen_w); end
        if (cnt !== 0) begin errors = errors + 1; $display("FAIL: late lines %0d", cnt); end
        if (errors == 0) $display("PASSED: tb_tau_scanout_modes (4 wide frames of 10, slot one frame ahead)"); else $display("FAILED: %0d errors", errors);
        $finish;
    end
    initial begin #300_000_000_000; $display("FAILED: timeout"); $finish; end
endmodule
