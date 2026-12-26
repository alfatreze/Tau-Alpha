// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
`timescale 1ps/1ps
// tau_dock_probe (the docked-raster test picture) feeding the real tau_scanout_wide: after the first frames the picture on the video outputs must show, at known pixels chosen from the
// description (not from the code): a white border, grey grid lines every 40 pixels, eight colour bars at the top (white first, black last), the 1-pixel column pattern, the 1-pixel row
// pattern, the checkers, both diagonals through (320, 180), a black background elsewhere, exactly 400,000 clocks per frame and no late line.
module tb_tau_dock_probe;
    reg clk_sdram = 0, clk_sys = 0, clk_vid = 0;
    always #5000 clk_sdram = ~clk_sdram;
    always #8333 clk_sys = ~clk_sys;
    always #20833 clk_vid = ~clk_vid;
    reg reset = 1;
    wire lb_we, fdi, fseen, rt, vt, de, hs, vs; wire [10:0] lba; wire [15:0] lbd, cnt; wire [9:0] fdl, fl; wire [23:0] rgb; wire [8:0] svc;
    tau_dock_probe p (.clk_sdram(clk_sdram), .fill_req_tgl(rt), .fill_line_req(fl), .lb_we(lb_we), .lb_waddr(lba), .lb_wdata(lbd), .fill_done_inc(fdi), .fill_done_line(fdl), .fill_seen(fseen));
    tau_scanout_wide #(.SLOT_WIDE(3'd0)) s (.wide_req(1'b1), .wide_act(), .reset(reset), .clk_sys(clk_sys), .clk_sdram(clk_sdram), .clk_vid(clk_vid), .cmd_push(1'b1), .lb_we(lb_we), .lb_waddr(lba), .lb_wdata(lbd),
        .fill_done_inc(fdi), .fill_done_line(fdl), .fill_seen(fseen), .underflow_cnt(cnt), .fill_req_tgl(rt), .fill_line_req(fl), .vblank_tgl(vt),
        .video_rgb(rgb), .video_de(de), .video_hs(hs), .video_vs(vs), .scan_vc(svc));

    reg [23:0] fb [0:360*640-1];
    integer frame = 0, frame_clk = 0, flen = 0, row = -1, col = 0, errors = 0; reg p_de = 0, p_vs = 0;
    always @(posedge clk_vid) begin
        #300;
        if (!reset) begin
            frame_clk = frame_clk + 1;
            if (vs && !p_vs) begin flen = frame_clk; frame_clk = 0; frame = frame + 1; row = -1; end
            if (de && !p_de) begin row = row + 1; col = 0; end
            if (de) begin if (frame == 3 && row < 360 && col < 640) fb[row * 640 + col] = rgb; col = col + 1; end
            p_de = de; p_vs = vs;
        end
    end
    task chk_px(input integer x, input integer y, input [23:0] want, input [255:0] what);
        begin if (fb[y * 640 + x] !== want) begin $display("FAIL: (%0d,%0d) %0s is %06X, want %06X", x, y, what, fb[y * 640 + x], want); errors = errors + 1; end end
    endtask
    integer i;
    initial begin
        repeat (10) @(posedge clk_vid); reset = 0;
        wait (frame == 4); repeat (100) @(posedge clk_vid);
        if (flen !== 400000) begin $display("FAIL: frame is %0d clocks", flen); errors = errors + 1; end
        if (cnt !== 16'd0) begin $display("FAIL: %0d late lines", cnt); errors = errors + 1; end
        for (i = 0; i < 640; i = i + 1) begin chk_px(i, 0, 24'hF8FCF8, "top border"); chk_px(i, 359, 24'hF8FCF8, "bottom border"); end
        for (i = 0; i < 360; i = i + 1) begin chk_px(0, i, 24'hF8FCF8, "left border"); chk_px(639, i, 24'hF8FCF8, "right border"); end
        chk_px(5, 10, 24'hF8FCF8, "bar 0 white"); chk_px(100, 10, 24'hF8FC00, "bar 1 yellow"); chk_px(180, 10, 24'h00FCF8, "bar 2 cyan"); chk_px(260, 10, 24'h00FC00, "bar 3 green");
        chk_px(340, 10, 24'hF800F8, "bar 4 magenta"); chk_px(420, 10, 24'hF80000, "bar 5 red"); chk_px(500, 10, 24'h0000F8, "bar 6 blue"); chk_px(580, 10, 24'h000000, "bar 7 black");
        chk_px(40, 100, 24'h808080, "grid column x=40"); chk_px(200, 80, 24'h808080, "grid row y=80"); chk_px(200, 40, 24'h808080, "grid row y=40");
        chk_px(101, 130, 24'hF8FCF8, "1-px columns odd x"); chk_px(102, 130, 24'h000000, "1-px columns even x"); chk_px(103, 170, 24'h000000, "1-px rows even y = 170 -> black");
        chk_px(103, 171, 24'hF8FCF8, "1-px rows odd y"); chk_px(101, 201, 24'h000000, "1-px checker (odd,odd) black"); chk_px(102, 201, 24'hF8FCF8, "1-px checker (even,odd) white");
        chk_px(321, 245, 24'hF8FCF8, "4-px checker block (x bit2 0, y bit2 1)"); chk_px(325, 245, 24'h000000, "4-px checker next block");
        chk_px(48, 27, 24'hF8FCF8, "diagonal x*9 == y*16"); chk_px(112, 63, 24'hF8FCF8, "diagonal, further"); chk_px(591, 27, 24'hF8FCF8, "other diagonal"); chk_px(527, 63, 24'hF8FCF8, "other diagonal, further");
        chk_px(300, 350, 24'h000000, "black background"); chk_px(33, 345, 24'h000000, "black background 2");
        if (errors == 0) $display("PASSED: tb_tau_dock_probe (frame %0d clocks)", flen); else $display("FAILED: %0d errors", errors);
        $finish;
    end
    initial begin #300_000_000_000; $display("FAIL: timeout"); $finish; end
endmodule
