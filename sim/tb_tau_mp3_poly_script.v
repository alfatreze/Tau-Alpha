// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tb_tau_mp3_poly_script.v -- drives tau_mp3_poly from a command script and writes a transcript (B-1200, for sim/test_mp3_poly_pipeline.py).
// The same script runs against every sequencer (SEQ 0, 1, 2) and the Python protocol + integer model; the transcripts must agree except the clock counts.
// Script (+script=<hex file>, one 36-bit command per line: op[35:32], arg[31:0]):
//   1 PUSH arg   one clock with push_we          2 GO      go for one clock, then one more clock (as the firmware's register write)
//   3 WAIT       until busy is 0; logs "W <clocks>"   4 READ   logs "R <k> <{R,L} hex>" for k = 0..31
//   5 IDLE arg   arg clocks                       6 CLEAR   clear for one clock, then one more clock (no wait)      7 STATUS logs "S <busy> <slots_done>"
//   0 END
// Plusargs: +script=<file> +out=<file>. Parameters SEQ and BUG are passed to the unit.
`timescale 1ns/1ps
module tb_tau_mp3_poly_script;
    parameter integer SEQ = 1;
    parameter integer BUG = 0;
    reg clk = 0; always #7.5 clk = ~clk;
    reg rst = 1, clear = 0, push_we = 0, go = 0, out_idx_we = 0;
    reg [31:0] push_data = 0;
    reg [4:0] out_idx = 0;
    wire busy; wire [31:0] rd_data; wire [15:0] slots_done;
    tau_mp3_poly #(.SEQ(SEQ), .BUG(BUG)) dut (.clk(clk), .rst(rst), .clear(clear), .push_we(push_we), .push_data(push_data), .go(go), .busy(busy),
                                             .out_idx_we(out_idx_we), .out_idx(out_idx), .rd_data(rd_data), .slots_done(slots_done));
    reg [35:0] cmd [0:262143];
    reg [1023:0] spath, opath;
    integer pc_, k, fo, cyc, n;
    initial begin
        if (!$value$plusargs("script=%s", spath)) begin $display("no +script"); $finish; end
        if (!$value$plusargs("out=%s", opath)) begin $display("no +out"); $finish; end
        for (k = 0; k < 262144; k = k + 1) cmd[k] = 36'd0;
        $readmemh(spath, cmd);
        fo = $fopen(opath, "w");
        repeat (4) @(posedge clk); rst <= 0; repeat (4) @(posedge clk);
        pc_ = 0;
        while (cmd[pc_][35:32] != 4'd0) begin
            case (cmd[pc_][35:32])
            4'd1: begin push_data <= cmd[pc_][31:0]; push_we <= 1; @(posedge clk); push_we <= 0; end
            4'd2: begin go <= 1; @(posedge clk); go <= 0; @(posedge clk); end
            4'd3: begin
                cyc = 0;
                while (busy && cyc < 50000) begin @(posedge clk); cyc = cyc + 1; end
                $fdisplay(fo, "W %0d", busy ? -1 : cyc);
            end
            4'd4: for (k = 0; k < 32; k = k + 1) begin
                out_idx <= k; out_idx_we <= 1; @(posedge clk); out_idx_we <= 0; @(posedge clk); @(posedge clk);
                $fdisplay(fo, "R %0d %08x", k, rd_data);
            end
            4'd5: begin n = cmd[pc_][31:0]; repeat (n) @(posedge clk); end
            4'd6: begin clear <= 1; @(posedge clk); clear <= 0; @(posedge clk); end
            4'd7: $fdisplay(fo, "S %0d %0d", busy, slots_done);
            default: ;
            endcase
            pc_ = pc_ + 1;
        end
        $fclose(fo);
        $display("DONE");
        $finish;
    end
endmodule
