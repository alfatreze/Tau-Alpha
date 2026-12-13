// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// prints the real probe and source packing of tau_dbg_port / tau_dbg_watch for one scenario; sim/test_dbg_tools.py decodes it with tools/dbg/pocket_dbg.py
`timescale 1ns/1ps
module tb_dbg_layout;
    reg clk = 0, rst = 1; always #5 clk = ~clk;
    reg [31:0] src = 0; reg [15:0] keys = 16'h0011; reg busy = 0; reg [15:0] slots = 0; reg under = 0;
    wire [15:0] keys_out; wire [128:0] probe;
    tau_dbg_port p (.clk(clk), .rst(rst), .src(src), .keys_in(keys), .keys_out(keys_out), .busy_in(busy), .slots_in(slots), .under_in(under), .probe(probe));
    reg cyc = 0, stb = 0, we = 0, ack = 0; reg [29:0] adr = 0; reg [3:0] sel = 0; reg [31:0] dat = 0; reg [123:0] wsrc = 0; reg clr = 0;
    wire [207:0] wprobe;
    tau_dbg_watch #(.N(4)) w (.clk(clk), .rst(rst), .clear(clr), .cyc(cyc), .stb(stb), .we(we), .ack(ack), .adr(adr), .sel(sel), .dat(dat), .watch_adr(wsrc[119:0]), .watch_en(wsrc[123:120]), .probe(wprobe));
    task store(input [29:0] a, input [3:0] s, input [31:0] d); begin cyc = 1; stb = 1; we = 1; adr = a; sel = s; dat = d; @(posedge clk); #1; ack = 1; @(posedge clk); #1; ack = 0; cyc = 0; stb = 0; we = 0; end endtask
    initial begin
        repeat (2) @(posedge clk); #1; rst = 0;
        // port: pad A (bit 4) and start (bit 15) with enable; clear first, then 10 busy cycles, 3 slots, 2 under-run edges
        src = 32'h0002_0000; @(posedge clk); #1; src = {14'd0, 1'b0, 1'b1, 16'h8010}; slots = 16'd5;   // base taken at the clear is 0 while slots was 0; slots jump after
        busy = 1; repeat (10) @(posedge clk); #1; busy = 0; slots = 16'd8;
        under = 1; @(posedge clk); #1; under = 0; @(posedge clk); #1; under = 1; @(posedge clk); #1; under = 0; repeat (3) @(posedge clk); #1;
        $display("PORTSRC %h", src); $display("PORT %h", probe);
        // watch: slot 0 = byte address 0x2000_0100, slot 2 = 0x0000_0040; enable 0 and 2
        wsrc = 0; wsrc[29:0] = 30'h2000_0100 >> 2; wsrc[30*2 +: 30] = 30'h0000_0040 >> 2; wsrc[120] = 1; wsrc[122] = 1;
        clr = 1; @(posedge clk); #1; clr = 0;
        store(30'h2000_0100 >> 2, 4'hF, 32'hCAFEF00D); store(30'h2000_0100 >> 2, 4'h1, 32'h000000EE);
        store(30'h0000_0040 >> 2, 4'h4, 32'h00AB0000); store(30'h0000_0123, 4'hF, 32'h1);
        @(posedge clk); #1;
        $display("WATCHSRC %h", wsrc); $display("WATCH %h", wprobe);
        $finish;
    end
endmodule
