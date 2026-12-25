// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
`timescale 1ps/1ps
// tau_scanout_wide (docked 16:9, 640 x 360, 800 x 500 total at 24 MHz): geometry and protocol bench. An engine model answers every fill request by writing the requested line
// (a known pattern of line and column) into the line buffer, one word per clk_sdram cycle, then pulses the done line. The bench checks, on frames 2 and 3: exactly 400,000 pixel clocks per frame
// (60.000 Hz), 640 active pixels on each of 360 lines, the first active pixel and the sync positions, a 4-line vsync, one vblank toggle per frame, 360 fill requests per frame for lines 0..359 in
// order, every active pixel equal to the pattern of its own line and column (so the half and the address are right), nothing but black before the first cmd_push, and an underflow counter that stays 0.
// LATE=1: the engine answers each line 45 us late (more than a line period): the underflow counter must count. +BUG via -Ptb_tau_scanout_wide.BUG=n (the bench must FAIL).
module tb_tau_scanout_wide;
    parameter BUG = 0;
    parameter LATE = 0;
    reg clk_sdram = 0, clk_sys = 0, clk_vid = 0;
    always #5000  clk_sdram = ~clk_sdram;
    always #8333  clk_sys   = ~clk_sys;
    always #20833 clk_vid   = ~clk_vid;        // 41,666 ps period: 24.0004 MHz (counted in clocks, not in time)

    reg reset = 1, cmd_push = 0, lb_we = 0, fill_done_inc = 0, fill_seen = 0;
    reg [10:0] lb_waddr = 0; reg [15:0] lb_wdata = 0; reg [9:0] fill_done_line = 0;
    wire [15:0] cnt; wire rt, vt; wire [9:0] fl; wire [23:0] rgb; wire de, hs, vs; wire [8:0] svc;

    tau_scanout_wide #(.SLOT_WIDE(3'd0), .BUG_ACT_X(BUG==1), .BUG_ACT_W(BUG==2), .BUG_HS(BUG==3), .BUG_PARITY(BUG==4), .BUG_VBLANK(BUG==5), .BUG_NO_PAINT(BUG==6), .BUG_H_TOT(BUG==7), .BUG_REQ_EARLY(BUG==8)) dut (
        .wide_req(1'b1), .wide_act(), .reset(reset), .clk_sys(clk_sys), .clk_sdram(clk_sdram), .clk_vid(clk_vid), .cmd_push(cmd_push),
        .lb_we(lb_we), .lb_waddr(lb_waddr), .lb_wdata(lb_wdata),
        .fill_done_inc(fill_done_inc), .fill_done_line(fill_done_line), .fill_seen(fill_seen),
        .underflow_cnt(cnt), .fill_req_tgl(rt), .fill_line_req(fl), .vblank_tgl(vt),
        .video_rgb(rgb), .video_de(de), .video_hs(hs), .video_vs(vs), .scan_vc(svc));

    function [15:0] pat(input [9:0] line, input [9:0] x);
        pat = (line * 16'd7919 + x * 16'd31 + 16'd1);
    endfunction
    function [23:0] expand(input [15:0] w);
        expand = {w[15:11], 3'b000, w[10:5], 2'b00, w[4:0], 3'b000};
    endfunction

    // ---- engine model (clk_sdram)
    reg rt_s1 = 0, rt_s2 = 0, rt_p = 0;
    reg [9:0] cur_line = 0; integer wr_left = 0, wr_x = 0, late_wait = 0, n_req = 0; reg busy = 0;
    reg [9:0] q_line [0:7]; integer q_due [0:7]; integer qh = 0, qt = 0; integer tick = 0;
    always @(posedge clk_sdram) begin
        tick = tick + 1;
        rt_s1 <= rt; rt_s2 <= rt_s1; rt_p <= rt_s2;
        lb_we <= 0; fill_done_inc <= 0;
        if (rt_s2 !== rt_p && !reset) begin q_line[qt % 8] = fl; q_due[qt % 8] = tick + (LATE ? 4500 : 0); qt = qt + 1; end
        if (!busy && qh != qt && tick >= q_due[qh % 8]) begin cur_line = q_line[qh % 8]; qh = qh + 1; busy <= 1; wr_x = 0; end
        else if (busy) begin
            lb_we <= 1; lb_waddr <= {cur_line[0], wr_x[9:0]}; lb_wdata <= pat(cur_line, wr_x[9:0]); wr_x = wr_x + 1;
            if (wr_x == 640) begin busy <= 0; fill_done_line <= cur_line; fill_done_inc <= 1; fill_seen <= 1; end
        end
    end

    // ---- checks (clk_vid)
    integer errors = 0, vcl = 0, frame = 0, frame_clk = 0, row = -1, col = 0, de_rows = 0, bad_px = 0, nonblack_pre = 0, reqs = 0, vts = 0;
    integer gclk = 0, t_de = -1, t_vt = 0, hs_pos_bad = 0, vb_pos_bad = 0;
    integer hs_start = -1, hs_len = 0, vs_lines = 0, first_de_col = -1, line_clk = 0, req_ok = 1, last_req_line = -1, de_run = 0, hs_chk = 0, pix = 0, bad_cnt = 0;
    reg p_de = 0, p_hs = 0, p_vs = 0, p_vt = 0, p_rt = 0; reg frame_ok = 1;
    integer frame_len [0:7]; integer rows_len [0:7]; integer fr_reqs [0:7];
    always @(posedge clk_vid) begin
        #300;
        if (!reset) begin
            frame_clk = frame_clk + 1;
            if (!cmd_push && rgb !== 24'd0) nonblack_pre = nonblack_pre + 1;
            if (vt !== p_vt) vts = vts + 1;
            if (rt !== p_rt) begin
                reqs = reqs + 1;
                if (frame >= 1 && !(fl === last_req_line + 1 || (fl === 0 && last_req_line == 359))) req_ok = 0;
                last_req_line = fl;
            end
            if (vs && !p_vs) begin                      // a frame boundary at each vsync start
                if (frame >= 0) begin frame_len[frame % 8] = frame_clk; rows_len[frame % 8] = de_rows; fr_reqs[frame % 8] = reqs; end
                frame = frame + 1; frame_clk = 0; de_rows = 0; reqs = 0; vts = 0;
            end
            if (de && !p_de) begin row = row + 1; col = 0; de_rows = de_rows + 1; de_run = 0; line_clk = 0; end
            if (de) begin
                if (frame >= 2 && cmd_push && LATE == 0) begin
                    if (rgb !== expand(pat(de_rows - 1, col[9:0]))) bad_px = bad_px + 1;
                end
                col = col + 1; de_run = de_run + 1;
            end
            if (!de && p_de) begin if (de_run !== 640) errors = errors + 1; end
            gclk = gclk + 1;
            if (de && !p_de) t_de = gclk;
            if (hs && !p_hs) begin hs_start = 1; if (t_de >= 0 && frame >= 2 && gclk - t_de !== 660) hs_pos_bad = hs_pos_bad + 1; t_de = -1; end
            if (vt !== p_vt) t_vt = gclk;
            if (vs && !p_vs && frame >= 2) begin if (gclk - t_vt !== 1) vb_pos_bad = vb_pos_bad + 1; end
            if (hs) hs_len = hs_len + 1;
            if (!hs && p_hs) begin if (hs_len !== 40) hs_chk = hs_chk + 1; hs_len = 0; end
            if (vs) begin end
            p_de = de; p_hs = hs; p_vs = vs; p_vt = vt; p_rt = rt;
        end
    end

    // vsync length in lines: count hs pulses while vs is high
    integer vs_hs = 0; reg p_hs2 = 0, p_vs2 = 0; integer vs_len_ok = 1;
    always @(posedge clk_vid) begin
        #300;
        if (!reset) begin
            if (hs && !p_hs2 && vs) vs_hs = vs_hs + 1;
            if (!vs && p_vs2) begin if (vs_hs !== 4) vs_len_ok = 0; vs_hs = 0; end
            p_hs2 = hs; p_vs2 = vs;
        end
    end

    integer i;
    initial begin
        repeat (10) @(posedge clk_vid);
        reset = 0;
        repeat (100) @(posedge clk_vid);
        // a first frame with nothing painted: the picture must stay black
        wait (frame == 1);
        repeat (50000) @(posedge clk_vid);
        cmd_push = 1; @(posedge clk_sys); #1; cmd_push = 1;
        wait (frame == 5);
        repeat (200) @(posedge clk_vid);
        if (LATE == 0) begin
            for (i = 2; i < 4; i = i + 1) begin
                if (frame_len[i] !== 400000) begin $display("FAIL: frame %0d is %0d clocks (want 400000)", i, frame_len[i]); errors = errors + 1; end
                if (rows_len[i] !== 360) begin $display("FAIL: frame %0d has %0d active lines (want 360)", i, rows_len[i]); errors = errors + 1; end
                if (fr_reqs[i] !== 360) begin $display("FAIL: frame %0d has %0d fill requests (want 360)", i, fr_reqs[i]); errors = errors + 1; end
            end
            if (bad_px != 0) begin $display("FAIL: %0d active pixels differ from the pattern of their line and column", bad_px); errors = errors + 1; end
            if (req_ok != 1) begin $display("FAIL: fill requests not in line order"); errors = errors + 1; end
            if (hs_pos_bad != 0) begin $display("FAIL: hsync not 660 clocks after the first active pixel on %0d lines", hs_pos_bad); errors = errors + 1; end
            if (vb_pos_bad != 0) begin $display("FAIL: vblank toggle not 1 clock before vsync (%0d frames)", vb_pos_bad); errors = errors + 1; end
            if (hs_chk != 0) begin $display("FAIL: hsync not 40 clocks wide"); errors = errors + 1; end
            if (vs_len_ok != 1) begin $display("FAIL: vsync not 4 lines"); errors = errors + 1; end
            if (nonblack_pre != 0) begin $display("FAIL: %0d non-black pixels before the first cmd_push", nonblack_pre); errors = errors + 1; end
            if (cnt !== 16'd0) begin $display("FAIL: underflow counter %0d (want 0)", cnt); errors = errors + 1; end
        end else begin
            if (cnt === 16'd0) begin $display("FAIL: engine 45 us late but the underflow counter stayed 0"); errors = errors + 1; end
        end
        if (errors == 0) $display("PASSED: tb_tau_scanout_wide (frames of %0d clocks, underflow %0d)", frame_len[2], cnt); else $display("FAILED: %0d errors", errors);
        $finish;
    end
    initial begin #400_000_000_000; $display("FAIL: timeout"); $finish; end
endmodule
