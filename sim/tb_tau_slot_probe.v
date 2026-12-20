// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// The 128 KiB slot probe (src/fpga/core/tau_slot_probe.sv) against a model of what the Pocket does with a nonvolatile slot: at boot it writes the file in word by word, at Quit it reads
// it out (one word late: the shell returns the word of the PREVIOUS strobe's address, so a file takes N+1 transactions) and writes the result over the file. Four boots:
//   1  a zero file (what the installer ships)             -> header at Quit: boots 1, 32768 words received, nothing compared yet
//   2  the file boot 1 produced, complete                 -> boots 2, 32768 words, last index 32767, 0 sequence errors, 0 mismatches
//   3  the file boot 2 produced with word 20000 flipped and the word 25000 missing from the load (a short load) -> mismatches >= 1 with first index 20000, sequence errors 1 at index 25001
//   4  the file boot 3 produced, but only the first 16384 words delivered (the KB-003 case)  -> 16384 words received, last index 16383
// Mutants (BUG): 1 no sequence check, 2 no value check, 3 read answers for the live address: each must FAIL one of the boots.
`timescale 1ns/1ps
`default_nettype none
module tb_tau_slot_probe;
    parameter BUG = 0;
    reg clk = 0; always #6.734 clk = ~clk;
    reg rst = 1;
    reg [31:0] addr = 0, wd = 0; reg rd = 0, wr = 0;
    wire [31:0] rdata;
    tau_slot_probe #(.BUG(BUG)) dut (.clk_74a(clk), .rst(rst), .bridge_addr(addr), .bridge_rd(rd), .bridge_wr(wr), .bridge_wr_data(wd), .bridge_rdata(rdata));
    reg [31:0] file [0:32767];
    reg [31:0] next [0:32767];
    integer errors = 0, i, t, fo;
    reg [1023:0] outf;
    task load(input integer n, input integer skip, input integer flip);   // write words 0..n-1 (skipping word `skip`, flipping the low bit of word `flip`)
        integer j;
        begin
            for (j = 0; j < n; j = j + 1) if (j != skip) begin
                @(posedge clk); addr <= 32'h50000000 + j*4; wd <= (j == flip) ? file[j] ^ 32'd1 : file[j]; wr <= 1;
                @(posedge clk); wr <= 0; repeat (3) @(posedge clk);
            end
            @(posedge clk); wr <= 0; addr <= 0;
            repeat (8) @(posedge clk);
        end
    endtask
    task quit;   // read N+1 transactions, the word of strobe t-1 is sampled in transaction t
        integer q;
        begin
            for (q = 0; q <= 32768; q = q + 1) begin
                @(posedge clk); addr <= 32'h50000000 + q*4;
                repeat (4) @(posedge clk);
                if (q > 0) next[q-1] = rdata;
                rd <= 1; @(posedge clk); rd <= 0; repeat (2) @(posedge clk);
            end
        end
    endtask
    task boot(input integer n, input integer skip, input integer flip, input [8*40-1:0] what, input [31:0] w_boots, input [31:0] w_rx, input [31:0] w_max, input [31:0] w_seq, input [31:0] w_mis, input [31:0] w_fmis);
        integer k;
        begin
            rst <= 1; repeat (4) @(posedge clk); rst <= 0; repeat (4) @(posedge clk);
            load(n, skip, flip);
            quit;
            if (next[2] !== w_boots || next[4] !== w_rx || next[5] !== w_max || next[6] !== w_seq || next[8] !== w_mis || (w_mis != 0 && next[9] !== w_fmis) || next[0] !== 32'h32315354 || next[10] !== 0) begin
                $display("FAIL: %0s: boots %0d rx %0d max %0d seq %0d mis %0d firstmis %0d over %0d (want %0d %0d %0d %0d %0d %0d 0)", what, next[2], next[4], next[5], next[6], next[8], next[9], next[10], w_boots, w_rx, w_max, w_seq, w_mis, w_fmis);
                errors = errors + 1;
            end else $display("ok: %0s: boots %0d rx %0d max %0d seq %0d mis %0d", what, next[2], next[4], next[5], next[6], next[8]);
            for (k = 0; k < 32768; k = k + 1) file[k] = next[k];
        end
    endtask
    initial begin
        for (i = 0; i < 32768; i = i + 1) file[i] = 0;
        boot(32768, -1, -1,      "boot 1, zero file", 1, 32768, 32767, 0, 0, 0);
        boot(32768, -1, -1,      "boot 2, the complete file", 2, 32768, 32767, 0, 0, 0);
        // the pattern of word 20000 must differ from its flipped self: boot 3 flips it, drops word 25000
        if ($value$plusargs("OUT=%s", outf)) begin fo = $fopen(outf, "w"); for (i = 0; i < 32768; i = i + 1) $fwrite(fo, "%08x\n", file[i]); $fclose(fo); end   // the file boot 2 wrote: sim/test_slot_probe.py decodes it
        boot(32768, 25000, 20000, "boot 3, a flipped word and a missing word", 3, 32767, 32767, 1, 1, 20000);
        boot(16384, -1, -1,      "boot 4, only the first 16384 words", 4, 16384, 16383, 0, 0, 0);
        if (errors == 0) $display("PASSED: tb_tau_slot_probe"); else $display("FAILED: %0d errors", errors);
        $finish;
    end
    initial begin #4_000_000_000; $display("FAIL: timeout"); $finish; end
endmodule
