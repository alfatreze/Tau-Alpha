// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// =============================================================================
// tau_dock_probe.sv -- a test picture for the 640 x 360 docked raster (DOCKED_16_9_SPEC.md, RTL bundle R2): answers tau_scanout_wide's fill requests
// by writing the requested line of a fixed test pattern into the line buffer (no SDRAM, no draw engine), so a Dock and a TV can judge the raster on
// its own: border, 40-pixel grid, colour bars, a grey ramp, 1-pixel column, row and checker patterns, a 4-pixel checker, colour ramps and the two
// diagonals (square pixels: the diagonals reach all four corners). Macro TAU_DOCKPROBE, never in the shipped bundle.
// Protocol as the draw engine's fill: the request toggle arrives from clk_vid (two-flop synchroniser here), the line is written one word per
// clk_sdram cycle (640 cycles, about 6.4 us against a 33 us line), then fill_done_line / fill_done_inc, and fill_seen stays high after the first line.
// =============================================================================
`default_nettype none

module tau_dock_probe (
    input  wire        clk_sdram,
    input  wire        fill_req_tgl,
    input  wire [9:0]  fill_line_req,
    output reg         lb_we = 1'b0,
    output reg  [10:0] lb_waddr = 11'd0,
    output reg  [15:0] lb_wdata = 16'd0,
    output reg         fill_done_inc = 1'b0,
    output reg  [9:0]  fill_done_line = 10'd0,
    output reg         fill_seen = 1'b0
);
    reg t1 = 1'b0, t2 = 1'b0, t3 = 1'b0;
    reg [9:0] line = 10'd0;
    reg [9:0] x = 10'd0;
    reg busy = 1'b0;

    // pattern of (y, x), RGB565
    function [15:0] pix(input [9:0] y, input [9:0] x);
        reg [3:0] bar; reg [4:0] lv;
        begin
            lv  = {1'b0, x[9:6]} + {1'b0, x[9:6]} + {4'd0, x[5]};     // 0..20 steps across the ramp
            bar = x / 10'd80;
            pix = 16'h0000;
            if (y >= 10'd8 && y < 10'd72) begin
                case (bar[2:0])
                    3'd0: pix = 16'hFFFF; 3'd1: pix = 16'hFFE0; 3'd2: pix = 16'h07FF; 3'd3: pix = 16'h07E0;
                    3'd4: pix = 16'hF81F; 3'd5: pix = 16'hF800; 3'd6: pix = 16'h001F; default: pix = 16'h0000;
                endcase
            end else if (y >= 10'd80 && y < 10'd120) begin
                pix = {lv[4:0], lv[4:0], 1'b0, lv[4:0]};                  // grey ramp (a close approximation: the green LSB is 0)
            end else if (y >= 10'd120 && y < 10'd160) begin
                pix = x[0] ? 16'hFFFF : 16'h0000;                         // 1-pixel columns
            end else if (y >= 10'd160 && y < 10'd200) begin
                pix = y[0] ? 16'hFFFF : 16'h0000;                         // 1-pixel rows
            end else if (y >= 10'd200 && y < 10'd240) begin
                pix = (x[0] ^ y[0]) ? 16'hFFFF : 16'h0000;                // 1-pixel checker
            end else if (y >= 10'd240 && y < 10'd280) begin
                pix = (x[2] ^ y[2]) ? 16'hFFFF : 16'h0000;                // 4-pixel checker
            end else if (y >= 10'd280 && y < 10'd320) begin
                pix = (x < 10'd213) ? {x[7:3], 11'd0} : (x < 10'd426) ? {5'd0, x[7:2], 5'd0} : {11'd0, x[7:3]};   // red, green, blue ramps
            end
            if ({1'b0, x, 3'b000} + {4'd0, x} == {y, 4'b0000}) pix = 16'hFFFF;                     // diagonal: x * 9 == y * 16
            if ({1'b0, 10'd639 - x, 3'b000} + {4'd0, 10'd639 - x} == {y, 4'b0000}) pix = 16'hFFFF;   // the other diagonal
            if (x % 10'd40 == 10'd0 || y % 10'd40 == 10'd0) pix = 16'h8410;                        // grid
            if (x < 10'd2 || x >= 10'd638 || y < 10'd2 || y >= 10'd358) pix = 16'hFFFF;              // border
        end
    endfunction

    always @(posedge clk_sdram) begin
        t1 <= fill_req_tgl; t2 <= t1; t3 <= t2;
        lb_we <= 1'b0; fill_done_inc <= 1'b0;
        if (t2 != t3 && !busy) begin
            line <= fill_line_req; x <= 10'd0; busy <= 1'b1;
        end else if (busy) begin
            lb_we <= 1'b1; lb_waddr <= {line[0], x}; lb_wdata <= pix(line, x);
            if (x == 10'd639) begin busy <= 1'b0; fill_done_line <= line; fill_done_inc <= 1'b1; fill_seen <= 1'b1; end
            else x <= x + 10'd1;
        end
    end
endmodule

`default_nettype wire
