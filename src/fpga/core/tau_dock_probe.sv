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
    reg [5:0] xm40 = 6'd0;       // x modulo 40 and x / 80 counted with x: no divider on the 100 MHz clock
    reg [6:0] xm80 = 7'd0;
    reg [2:0] bar = 3'd0;
    reg       gy = 1'b0;         // the line is a grid line (0, 40, ... 320)
    reg busy = 1'b0;

    // stage 1: position flags; stage 2: the pixel
    reg        s1_v = 1'b0, s1_last = 1'b0;
    reg [9:0]  s1_x = 10'd0, s1_y = 10'd0;
    reg [2:0]  s1_bar = 3'd0;
    reg        s1_grid = 1'b0, s1_edge = 1'b0, s1_diag = 1'b0;

    wire [13:0] x9  = {1'b0, x, 3'b000} + {4'd0, x};                     // x * 9
    wire [9:0]  xr  = 10'd639 - x;
    wire [13:0] xr9 = {1'b0, xr, 3'b000} + {4'd0, xr};
    wire [13:0] y16 = {line, 4'b0000};

    reg [15:0] pix;
    wire [4:0] lv = {1'b0, s1_x[9:6]} + {1'b0, s1_x[9:6]} + {4'd0, s1_x[5]};   // 0..19 steps across the ramp
    always @* begin
        pix = 16'h0000;
        if (s1_y >= 10'd8 && s1_y < 10'd72) begin
            case (s1_bar)
                3'd0: pix = 16'hFFFF; 3'd1: pix = 16'hFFE0; 3'd2: pix = 16'h07FF; 3'd3: pix = 16'h07E0;
                3'd4: pix = 16'hF81F; 3'd5: pix = 16'hF800; 3'd6: pix = 16'h001F; default: pix = 16'h0000;
            endcase
        end else if (s1_y >= 10'd80 && s1_y < 10'd120) begin
            pix = {lv, lv, 1'b0, lv};                                        // grey ramp (a close approximation: the green LSB is 0)
        end else if (s1_y >= 10'd120 && s1_y < 10'd160) begin
            pix = s1_x[0] ? 16'hFFFF : 16'h0000;                             // 1-pixel columns
        end else if (s1_y >= 10'd160 && s1_y < 10'd200) begin
            pix = s1_y[0] ? 16'hFFFF : 16'h0000;                             // 1-pixel rows
        end else if (s1_y >= 10'd200 && s1_y < 10'd240) begin
            pix = (s1_x[0] ^ s1_y[0]) ? 16'hFFFF : 16'h0000;                 // 1-pixel checker
        end else if (s1_y >= 10'd240 && s1_y < 10'd280) begin
            pix = (s1_x[2] ^ s1_y[2]) ? 16'hFFFF : 16'h0000;                 // 4-pixel checker
        end else if (s1_y >= 10'd280 && s1_y < 10'd320) begin
            pix = (s1_x < 10'd213) ? {s1_x[7:3], 11'd0} : (s1_x < 10'd426) ? {5'd0, s1_x[7:2], 5'd0} : {11'd0, s1_x[7:3]};   // red, green, blue ramps
        end
        if (s1_diag) pix = 16'hFFFF;                                          // the diagonals: x * 9 == y * 16
        if (s1_grid) pix = 16'h8410;                                          // grid
        if (s1_edge) pix = 16'hFFFF;                                          // border
    end

    always @(posedge clk_sdram) begin
        t1 <= fill_req_tgl; t2 <= t1; t3 <= t2;
        s1_v <= 1'b0; s1_last <= 1'b0;
        if (t2 != t3 && !busy) begin
            line <= fill_line_req; x <= 10'd0; xm40 <= 6'd0; xm80 <= 7'd0; bar <= 3'd0; busy <= 1'b1;
            gy <= (fill_line_req == 10'd0)   || (fill_line_req == 10'd40)  || (fill_line_req == 10'd80)  || (fill_line_req == 10'd120) || (fill_line_req == 10'd160) ||
                  (fill_line_req == 10'd200) || (fill_line_req == 10'd240) || (fill_line_req == 10'd280) || (fill_line_req == 10'd320);
        end else if (busy) begin
            s1_v <= 1'b1; s1_x <= x; s1_y <= line; s1_bar <= bar;
            s1_grid <= (xm40 == 6'd0) || gy;
            s1_edge <= (x < 10'd2) || (x >= 10'd638) || (line < 10'd2) || (line >= 10'd358);
            s1_diag <= (x9 == y16) || (xr9 == y16);
            s1_last <= (x == 10'd639);
            xm40 <= (xm40 == 6'd39) ? 6'd0 : xm40 + 6'd1;
            if (xm80 == 7'd79) begin xm80 <= 7'd0; bar <= bar + 3'd1; end else xm80 <= xm80 + 7'd1;
            if (x == 10'd639) busy <= 1'b0;
            else x <= x + 10'd1;
        end
        lb_we <= s1_v; lb_waddr <= {s1_y[0], s1_x}; lb_wdata <= pix;
        fill_done_inc <= s1_last;
        if (s1_last) begin fill_done_line <= s1_y; fill_seen <= 1'b1; end
    end
endmodule

`default_nettype wire
