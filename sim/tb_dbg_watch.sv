// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tau_dbg_watch testbench: directed cases, then 60,000 random bus transactions with wait states against a separate model. Run with MUT_* to prove each mutant is killed.
`timescale 1ns/1ps
module tb_dbg_watch;
    localparam N = 4;
    reg clk = 0, rst = 1; always #5 clk = ~clk;
    reg clear = 0, cyc = 0, stb = 0, we = 0, ack = 0; reg [29:0] adr = 0; reg [3:0] sel = 0; reg [31:0] dat = 0;
    reg [30*N-1:0] wadr = 0; reg [N-1:0] wen = 0; wire [52*N-1:0] probe;
    tau_dbg_watch #(.N(N)) dut (.clk(clk), .rst(rst), .clear(clear), .cyc(cyc), .stb(stb), .we(we), .ack(ack), .adr(adr), .sel(sel), .dat(dat), .watch_adr(wadr), .watch_en(wen), .probe(probe));
    integer fails = 0;
    task check(input ok, input [511:0] what); begin if (!ok) begin fails = fails + 1; $display("FAIL %0s (t=%0t)", what, $time); end end endtask
    function [31:0] pv(input integer s); pv = probe[52*s +: 32]; endfunction
    function [3:0]  pm(input integer s); pm = probe[52*s+32 +: 4]; endfunction
    function [15:0] pc(input integer s); pc = probe[52*s+36 +: 16]; endfunction
    reg [31:0] mv [0:N-1]; reg [3:0] mm [0:N-1]; reg [15:0] mc [0:N-1];
    integer i, j, w, s;
    // one bus transaction: `ws` wait cycles, then the ack pulse; CYC/STB held throughout, released after the ack (as the CPU does)
    task xact(input w_, input [29:0] a, input [3:0] sl, input [31:0] d, input integer ws);
        integer k;
        begin
            cyc = 1; stb = 1; we = w_; adr = a; sel = sl; dat = d; ack = 0;
            for (k = 0; k < ws; k = k + 1) @(posedge clk);
            #1; ack = 1; @(posedge clk); #1; ack = 0; cyc = 0; stb = 0; we = 0;
            for (k = 0; k < 2; k = k + 1) @(posedge clk);
            #1;
            // model
            if (w_) for (s = 0; s < N; s = s + 1) if (wen[s] && wadr[30*s +: 30] == a) begin
                if (sl[0]) mv[s][7:0] = d[7:0]; if (sl[1]) mv[s][15:8] = d[15:8]; if (sl[2]) mv[s][23:16] = d[23:16]; if (sl[3]) mv[s][31:24] = d[31:24];
                mm[s] = mm[s] | sl; mc[s] = mc[s] + 1;
            end
        end
    endtask
    task mclear; begin for (s = 0; s < N; s = s + 1) begin mv[s] = 0; mm[s] = 0; mc[s] = 0; end end endtask
    task cmp(input [255:0] tag); begin for (s = 0; s < N; s = s + 1) begin
        check(pv(s) == mv[s] && pm(s) == mm[s] && pc(s) == mc[s], tag);
    end end endtask
    initial begin
        mclear; repeat (3) @(posedge clk); #1; rst = 0;
        wadr = {30'h0000_0F00, 30'h0000_0C00, 30'h0000_0B00, 30'h0000_0A00}; wen = 4'b0111;   // slot 3 disabled
        xact(1, 30'hA00, 4'hF, 32'hDEADBEEF, 0); cmp("word store captured");
        xact(1, 30'hA00, 4'hF, 32'h12345678, 3); cmp("a later store replaces it; wait states count once");
        check(pc(0) == 16'd2, "two stores counted, not three");
        xact(1, 30'hA00, 4'h2, 32'hFFFFAAFF, 1); cmp("a byte store merges into the kept word");
        check(pv(0) == 32'h1234AA78, "byte lane merged (0x1234AA78)");
        xact(0, 30'hA00, 4'hF, 32'h0, 0); cmp("a read is never captured");
        xact(1, 30'hD00, 4'hF, 32'h11111111, 0); cmp("an unwatched address is ignored");
        xact(1, 30'hF00, 4'hF, 32'h22222222, 0); cmp("a disabled slot keeps nothing");
        xact(1, 30'h10000A00, 4'hF, 32'h33333333, 0); cmp("same low bits, different region: not captured");
        xact(1, 30'hB00, 4'h1, 32'h000000AB, 0); check(pm(1) == 4'h1, "vmask shows only the stored byte");
        clear = 1; @(posedge clk); #1; clear = 0; mclear; cmp("clear zeroes values, masks and counts");
        // random
        for (i = 0; i < 60000; i = i + 1) begin
            if (i % 3000 == 0) begin
                wen = $random; for (j = 0; j < N; j = j + 1) wadr[30*j +: 30] = ($random % 3 == 0) ? wadr[30*((j+1)%N) +: 30] : ($random & 30'h7);
                mclear;                                    // a changed watch list: model restarts (disabled slots read zero)
                clear = 1; @(posedge clk); #1; clear = 0;
            end
            xact($random, $random & 30'h7, $random, $random, $random & 3);
            if (i % 50 == 0) cmp("random");
        end
        cmp("random end");
        if (fails == 0) $display("PASSED"); else $display("FAIL %0d", fails);
        $finish;
    end
endmodule
