// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// =============================================================================
// tau_crossfeed.sv -- headphone crossfeed (0.9 goal 9.1; docs/specs/features/audio/CROSSFEED_SPEC.md, CYMO_HEADPHONE_PLAN.md section 4).
//
// Difference form, bit-exact with the integer reference tools/lab/cymo_crossfeed_model.py `crossfeed_int` (sim/test_crossfeed_rtl.py replays this module against it):
//   d = (R - L) << 8 (24-bit path), one-pole low-pass (Q30, fc 700 Hz at 48 kHz): y = (GQ*(d + d1) - AQ*y1 + 2^29) >>> 30,
//   c = (BQ * y[n-D] + 2^22) >>> 23 (gain in Q15, D = 4 samples), L' = L + c, R' = R - c, both saturated to 16 bits.
// A mono input (L == R) gives d = 0, so the output equals the input (c rounds to 0). `mode` 0 passes the input through and clears the state; 1, 2, 3 are the presets
// light 0.20, medium 0.30, strong 0.45.
//
// One tick (a new 48 kHz sample pair) starts a short sequence (7 clocks); ticks are at least 1,388 clocks apart at 66.667 MHz. In and out are 16-bit signed; both
// channels are published in the same clock edge with `done` high for one clock. No block RAM: the delay line is D registers. The products are plain `*` so Quartus
// maps them to DSP blocks; the sequence leaves a register between every product and its next use.
//
// BUG selects a deliberate mutation (sim/test_crossfeed_rtl.py must catch each one): 1 no rounding in the low-pass, 2 delay of D-1 samples, 3 R gets +c (not -c),
// 4 the gain is always the medium preset, 5 no saturation (a hot sample wraps), 6 the low-pass input memory is not updated, 7 mode 0 does not clear the state.
// =============================================================================
module tau_crossfeed #(
    parameter integer D   = 4,
    parameter integer BUG = 0
)(
    input  wire               clk,
    input  wire               rst,
    input  wire [1:0]         mode,        // 0 off (pass through), 1 light, 2 medium, 3 strong
    input  wire               tick,        // a new sample pair is on in_l/in_r (held until `done`)
    input  wire signed [15:0] in_l,
    input  wire signed [15:0] in_r,
    output reg  signed [15:0] out_l,
    output reg  signed [15:0] out_r,
    output reg                done,        // one clock: out_l/out_r hold the processed pair
    output wire               busy
);
    // The same constants the model computes: round(g * 2^30), round(a * 2^30) for fc 700 Hz at 48 kHz (a is negative), round(b * 2^15) for 0.20 / 0.30 / 0.45.
    localparam signed [31:0] GQ = 32'sd47069806;
    localparam signed [31:0] AQ = -32'sd979602211;
    localparam signed [31:0] B1 = 32'sd6554, B2 = 32'sd9830, B3 = 32'sd14746;

    localparam [2:0] S_IDLE = 3'd0, S_X = 3'd1, S_P = 3'd2, S_Y = 3'd3, S_C = 3'd4, S_OUT = 3'd5;
    reg [2:0] st;
    assign busy = (st != S_IDLE);

    reg signed [15:0] l_q, r_q;
    reg signed [31:0] x, x1, s, y, y1;
    reg signed [63:0] p1, p2, p3, ysum;
    reg signed [31:0] yd;
    reg signed [31:0] bq;
    reg signed [31:0] c;
    reg signed [31:0] ol, or_;
    reg signed [31:0] dl [0:D-1];         // dl[0] = y[n-1] ... dl[D-1] = y[n-D]
    integer i;

    function signed [15:0] sat16(input signed [31:0] v);
        if (BUG == 5) sat16 = v[15:0];
        else if (v > 32'sd32767) sat16 = 16'sh7FFF;
        else if (v < -32'sd32768) sat16 = 16'sh8000;
        else sat16 = v[15:0];
    endfunction

    always @(posedge clk) begin
        done <= 1'b0;
        if (rst) begin
            st <= S_IDLE; x1 <= 0; y1 <= 0; out_l <= 0; out_r <= 0;
            for (i = 0; i < D; i = i + 1) dl[i] <= 0;
        end else begin
            case (st)
            S_IDLE: if (tick) begin
                l_q <= in_l; r_q <= in_r;
                if (mode == 2'd0) begin
                    out_l <= in_l; out_r <= in_r; done <= 1'b1;
                    if (BUG != 7) begin
                        x1 <= 0; y1 <= 0;
                        for (i = 0; i < D; i = i + 1) dl[i] <= 0;
                    end
                end else begin
                    x  <= ($signed({{16{in_r[15]}}, in_r}) - $signed({{16{in_l[15]}}, in_l})) <<< 8;
                    bq <= (BUG == 4) ? B2 : (mode == 2'd1) ? B1 : (mode == 2'd2) ? B2 : B3;
                    st <= S_X;
                end
            end
            S_X: begin
                s  <= x + x1;
                st <= S_P;
            end
            S_P: begin
                p1 <= GQ * s;
                p2 <= AQ * y1;
                st <= S_Y;
            end
            S_Y: begin
                // y = (GQ*(x+x1) - AQ*y1 + 2^29) >>> 30
                ysum <= p1 - p2 + ((BUG == 1) ? 64'sd0 : 64'sd536870912);
                st <= S_C;
            end
            S_C: begin
                y <= ysum >>> 30;
                // the delay line takes y of this sample; yd is y[n-D] (D = 4: the oldest of the D registers, read before the shift)
                yd <= (BUG == 2) ? ((D > 1) ? dl[D-2] : ysum >>> 30) : dl[D-1];
                st <= S_OUT;
            end
            S_OUT: begin
                // advance the memories, then compute c = (BQ * yd + 2^22) >>> 23 and publish
                // (done in this one state: p3 is a combinational product here, registered into c's rounding in the same clock because the bridge is not timing critical
                // at 48 kHz; Quartus may add a register stage: the sequence has 1,388 free clocks)
                if (BUG != 6) x1 <= x;
                y1 <= y;
                for (i = D - 1; i > 0; i = i - 1) dl[i] <= dl[i-1];
                dl[0] <= y;
                p3 = bq * yd;
                c  = (p3 + 64'sd4194304) >>> 23;
                out_l <= sat16($signed({{16{l_q[15]}}, l_q}) + c);
                out_r <= sat16($signed({{16{r_q[15]}}, r_q}) + ((BUG == 3) ? c : -c));
                done  <= 1'b1;
                st    <= S_IDLE;
            end
            default: st <= S_IDLE;
            endcase
        end
    end
endmodule
