// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tau_dbg_port testbench: directed cases for the pad override and the counters, then 100,000 random cycles against a separate model.
// Prints PASSED or FAIL lines; run with the MUT_* defines to prove each mutant is killed (Makefile test-rtl-dbg-port).
`timescale 1ns/1ps
module tb_dbg_port;
    reg clk = 0, rst = 1; always #5 clk = ~clk;
    reg [31:0] src = 0; reg [15:0] keys = 0; reg busy = 0; reg [15:0] slots = 0; reg under = 0;
    wire [15:0] keys_out; wire [128:0] probe;
    tau_dbg_port dut (.clk(clk), .rst(rst), .src(src), .keys_in(keys), .keys_out(keys_out), .busy_in(busy), .slots_in(slots), .under_in(under), .probe(probe));
    integer fails = 0;
    task check(input ok, input [511:0] what); begin if (!ok) begin fails = fails + 1; $display("FAIL %0s (t=%0t)", what, $time); end end endtask
    wire [31:0] p_cycles = probe[47:16], p_busy = probe[79:48], p_under = probe[127:96]; wire [15:0] p_slots = probe[95:80], p_keys = probe[15:0]; wire p_ovr = probe[128];

    integer i; reg [31:0] m_cyc, m_busy, m_under; reg [15:0] m_slots, m_base; reg m_ud; reg [15:0] m_keys;
    task step; begin
        // the model advances with the same inputs sampled at the clock edge
        if (src[17] || rst) begin m_cyc = 0; m_busy = 0; m_under = 0; m_base = slots; m_slots = 0; end
        else begin m_cyc = m_cyc + 1; if (busy) m_busy = m_busy + 1; m_slots = slots - m_base; if (under && !m_ud) m_under = m_under + 1; end
        m_ud = under;
        @(posedge clk); #1;
    end endtask

    initial begin
        m_cyc = 0; m_busy = 0; m_under = 0; m_base = 0; m_slots = 0; m_ud = 0;
        repeat (3) @(posedge clk); #1; rst = 0; src = 32'h0002_0000; step; src = 0; step;   // clear pulse
        // pad override: off passes the real pad through, on ORs, never removes a real press
        keys = 16'h0011; src = 32'h0000_00F0; #1; check(keys_out == 16'h0011, "override disabled: real pad only (src bits ignored)");
        src = 32'h0001_00F0; #1; check(keys_out == 16'h00F1, "override enabled: OR of real and override");
        keys = 16'h8000; src = 32'h0001_0000; #1; check(keys_out == 16'h8000, "override enabled with no bits: real pad kept");
        keys = 16'h0000; src = 32'h0001_0010; #1; check(keys_out == 16'h0010 && p_keys == 16'h0010 && p_ovr, "A pressed by the override, read back in the probe");
        src = 32'h0000_0010; #1; check(keys_out == 16'h0000 && !p_ovr, "release: enable low drops the press");
        // counters
        src = 32'h0002_0000; step; step; check(p_cycles == 0 && p_busy == 0 && p_slots == 0 && p_under == 0, "clear holds the counters at zero");
        slots = 16'd7; src = 32'h0002_0000; step; src = 0; step;    // base taken at the clear: 7
        busy = 1; repeat (10) step; busy = 0; repeat (5) step; slots = 16'd9; step; step;
        check(p_slots == 16'd2, "slots count from the value at the clear");
        under = 1; repeat (4) step; under = 0; repeat (2) step; under = 1; step; under = 0; step; step;
        check(p_under == 32'd2, "under-runs count rising edges, not cycles");
        check(p_busy == m_busy && p_cycles == m_cyc, "busy and cycle counts equal the model");
        // random
        for (i = 0; i < 100000; i = i + 1) begin
            src = {14'd0, ($random % 40 == 0), ($random % 3 != 0), $random}; if (i % 5000 == 0) src[17] = 1; else src[17] = 0;
            keys = $random; busy = $random; under = ($random % 5 == 0); if ($random % 7 == 0) slots = slots + 1;
            m_keys = src[16] ? (keys | src[15:0]) : keys;
            #1; check(keys_out == m_keys, "random: keys_out");
            step;
            check(p_cycles == m_cyc && p_busy == m_busy && p_under == m_under && p_slots == m_slots, "random: counters");
        end
        if (fails == 0) $display("PASSED"); else $display("FAIL %0d", fails);
        $finish;
    end
endmodule
