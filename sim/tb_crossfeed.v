// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// Bench for src/fpga/core/tau_crossfeed.sv: reads sample pairs from +STIM (one "l r m" line per sample: two 4-digit hex words and a decimal mode 0..3), plays them at 1,400-clock spacing in the
// preset +MODE (0..3), writes the processed pairs to +OUT (one "l r" pair per line, signed decimal). sim/test_crossfeed_rtl.py makes the stimulus and compares.
`timescale 1ns/1ps
module tb_crossfeed;
    parameter integer BUG = 0;
    reg clk = 0, rst = 1, tick = 0;
    reg [1:0] mode = 0;
    reg signed [15:0] in_l = 0, in_r = 0;
    wire signed [15:0] out_l, out_r;
    wire done, busy;
    tau_crossfeed #(.BUG(BUG)) dut (.clk(clk), .rst(rst), .mode(mode), .tick(tick), .in_l(in_l), .in_r(in_r), .out_l(out_l), .out_r(out_r), .done(done), .busy(busy));
    always #7.5 clk = ~clk;
    integer fin, fout, n, rc, k, gotdone;
    reg [15:0] a, b;
    integer mm;
    reg [1023:0] stim, outf;
    initial begin
        if (!$value$plusargs("STIM=%s", stim)) begin $display("FAILED no +STIM"); $finish; end
        if (!$value$plusargs("OUT=%s", outf)) begin $display("FAILED no +OUT"); $finish; end
        fin = $fopen(stim, "r"); fout = $fopen(outf, "w");
        repeat (8) @(posedge clk);
        rst = 0;
        repeat (4) @(posedge clk);
        n = 0;
        while (!$feof(fin)) begin
            rc = $fscanf(fin, "%h %h %d\n", a, b, mm);
            if (rc == 3) begin
                in_l = a; in_r = b; mode = mm[1:0];
                @(posedge clk); tick = 1; @(posedge clk); tick = 0;
                gotdone = 0;
                for (k = 0; k < 1400; k = k + 1) begin
                    @(posedge clk);
                    if (done) begin gotdone = 1; $fdisplay(fout, "%0d %0d", out_l, out_r); end
                end
                if (!gotdone) begin $display("FAILED no done at sample %0d", n); $finish; end
                n = n + 1;
            end
        end
        $fclose(fout);
        $display("PASSED %0d", n);
        $finish;
    end
endmodule
