// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tau_dbg_watch: watch-store capture for the Diagnostic Build's debug port (docs/features/AUTOMATED_POCKET_TESTING_PLAN.md step 5b).
// The Mac names up to N word addresses; for each one this keeps the last value the CPU stored there, which bytes of it have been stored since the clear,
// and how many stores hit it. That reads a firmware variable (MP DEC AVG and the other counters live in CPU RAM) without any bus master and without a
// firmware change: the CPU only ever stores to its counters, and the capture sees the store. A variable that is only read is never seen.
//
// Bus view (the CPU data bus in tau_soc.v): a transaction completes on the cycle where ack is high (tau_soc's dACK is a one-cycle pulse set when the
// target serves the request; CYC and STB are still high then). A store is counted once, on that cycle, however many wait states it had.
//   adr      word address (byte address >> 2), 30 bits, the full CPU address space including the region bits
//   sel      byte enables of the store (a byte or halfword store merges into the kept word)
//   watch_adr[30*i +: 30] and watch_en[i]: the Mac's choice for slot i (a disabled slot keeps nothing and shows zeros)
// probe, per slot i, 52 bits at [52*i +: 52]: {count[15:0], vmask[3:0], value[31:0]}; value bytes whose vmask bit is 0 have not been stored since the clear.
module tau_dbg_watch #(parameter N = 4) (
    input  wire               clk,
    input  wire               rst,
    input  wire               clear,
    input  wire               cyc, stb, we, ack,
    input  wire [29:0]        adr,
    input  wire [3:0]         sel,
    input  wire [31:0]        dat,
    input  wire [30*N-1:0]    watch_adr,
    input  wire [N-1:0]       watch_en,
    output wire [52*N-1:0]    probe
);
`ifdef MUT_FIRE_ON_REQ
    wire fire = cyc & stb & we & ~ack;
`elsif MUT_FIRE_ON_READ
    wire fire = cyc & stb & ack;
`else
    wire fire = cyc & stb & we & ack;
`endif
    reg [31:0] value [0:N-1];
    reg [3:0]  vmask [0:N-1];
    reg [15:0] count [0:N-1];
    genvar g;
    generate for (g = 0; g < N; g = g + 1) begin : slot
`ifdef MUT_ADR_LOW_BITS
        wire hit = fire & watch_en[g] & (adr[11:0] == watch_adr[30*g +: 12]);
`else
        wire hit = fire & watch_en[g] & (adr == watch_adr[30*g +: 30]);
`endif
        always @(posedge clk) begin
            if (rst || clear || !watch_en[g]) begin value[g] <= 32'd0; vmask[g] <= 4'd0; count[g] <= 16'd0; end
            else if (hit) begin
`ifdef MUT_NO_BYTE_MERGE
                value[g] <= dat; vmask[g] <= 4'hF;
`else
                value[g] <= {sel[3] ? dat[31:24] : value[g][31:24], sel[2] ? dat[23:16] : value[g][23:16],
                             sel[1] ? dat[15:8]  : value[g][15:8],  sel[0] ? dat[7:0]   : value[g][7:0]};
                vmask[g] <= vmask[g] | sel;
`endif
                count[g] <= count[g] + 16'd1;
            end
        end
        assign probe[52*g +: 52] = {count[g], vmask[g], value[g]};
    end endgenerate
endmodule
