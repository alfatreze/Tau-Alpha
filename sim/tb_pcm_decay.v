// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// tb_pcm_decay.v -- output behaviour of pcm_fifo: delivery order, the glide to zero on an empty FIFO, flush and the flags.
// Contract being checked (see the header of src/fpga/core/pcm_fifo.v): pairs come out in order as out_l = low half, out_r = high
// half; once primed an empty FIFO makes the output register glide x <= x - (x >>> 7), snapping inside +-128 to 0; a flush leaves
// the output register alone; the sticky underrun flag is set by an empty tick after priming and cleared by a flush.
`timescale 1ns/1ps
`default_nettype none
module tb_pcm_decay;
    localparam AW = 11, DEPTH = 1 << AW;
    reg clk = 0, rst = 1, flush = 0, push = 0;
    reg [31:0] pdata = 0;
    wire full, empty, underrun, tick, adv;
    wire [AW:0] level;
    wire signed [15:0] out_l, out_r;
    always #5 clk = ~clk;
    pcm_fifo #(.AW(AW)) dut (.clk(clk), .rst(rst), .flush(flush), .push(push), .pdata(pdata), .full(full), .empty(empty),
        .level(level), .rate_inc(32'h1000_0000), .out_l(out_l), .out_r(out_r), .underrun(underrun),
        .sample_tick(tick), .adv(adv));      // a tick every 16 clocks

    integer errors = 0;
    task chk(input ok, input [511:0] what);
        begin if (!ok) begin errors = errors + 1; $display("FAIL: %0s", what); end end
    endtask
    task put(input signed [15:0] l, input signed [15:0] r);
        begin @(negedge clk); pdata = {r, l}; push = 1; @(negedge clk); push = 0; end
    endtask
    task ticks(input integer n);
        integer i;
        begin for (i = 0; i < n; i = i + 1) begin @(posedge clk); while (!tick) @(posedge clk); end end
    endtask

    // reference model of one glide step
    function signed [15:0] ref_glide(input signed [15:0] x);
        reg signed [15:0] y;
        begin y = x - (x >>> 7); ref_glide = (x > -128 && x < 128) ? 16'sd0 : y; end
    endfunction

    integer i, n_tick, bad;
    reg signed [15:0] expl, exp_r;
    reg signed [15:0] last_l;
    initial begin
        repeat (4) @(negedge clk); rst = 0; repeat (2) @(negedge clk);
        chk(empty && !full && level == 0 && out_l == 0 && out_r == 0 && !underrun, "idle after reset");

        // distinct pairs, enough to prime; the first ones must come out in order
        for (i = 0; i < DEPTH/2 + 8; i = i + 1) put(i[15:0] + 16'sd300, -(i[15:0] + 16'sd300));
        bad = 0;
        @(negedge clk); while (!(tick && adv)) @(negedge clk);
        @(posedge clk); #1;
        last_l = out_l;
        for (i = 0; i < 20; i = i + 1) begin
            @(negedge clk); while (!(tick && adv)) @(negedge clk);
            @(posedge clk); #1;
            if (out_l !== last_l + 16'sd1 || out_r !== -out_l) bad = bad + 1;
            last_l = out_l;
        end
        chk(bad == 0, "pairs are delivered in order, left = low half");
        chk(!underrun, "no underrun while data is queued");

        // drain, then watch the glide step by step from a known large value
        while (!empty) @(negedge clk);
        put(16'sd30000, -16'sd30000);
        @(negedge clk); while (!(tick && adv)) @(negedge clk);
        @(posedge clk); #1;
        chk(out_l == 16'sd30000 && out_r == -16'sd30000, "the last sample arrives");
        chk(empty, "FIFO empty after the last pop");
        expl = 16'sd30000; exp_r = -16'sd30000; bad = 0; n_tick = 0;
        while (expl != 0 && n_tick < 1000) begin
            ticks(1); @(posedge clk); #1;
            expl = ref_glide(expl); exp_r = ref_glide(exp_r); n_tick = n_tick + 1;
            if (out_l !== expl || out_r !== exp_r) bad = bad + 1;
        end
        chk(bad == 0, "empty FIFO: output follows x - (x>>>7) and snaps to zero");
        $display("      glide ticks %0d", n_tick);
        chk(n_tick > 500 && n_tick < 800, "the glide from 30000 takes hundreds of ticks");
        chk(out_l == 0 && out_r == 0, "glide ends at silence");
        chk(underrun, "the empty ticks raised the sticky underrun flag");
        ticks(5);
        chk(underrun && out_l == 0, "flag stays set, silence holds");

        // flush: clears the flag and re-arms priming, leaves the output register as it is
        @(negedge clk); flush = 1; @(negedge clk); flush = 0;
        chk(!underrun, "flush clears the underrun flag after a glide");
        put(16'sd5000, 16'sd5000);          // not primed: single sample must not be consumed
        ticks(4);
        chk(level == 1 && out_l == 0, "unprimed: a lone sample waits");
        @(negedge clk); flush = 1; @(negedge clk); flush = 0;
        chk(empty, "flush empties the FIFO");

        // a held non-zero output survives a flush's own clock, then glides (unprimed)
        for (i = 0; i < DEPTH/2 + 4; i = i + 1) put(16'sd20000, 16'sd20000);
        @(negedge clk); while (!(tick && adv)) @(negedge clk);
        @(posedge clk); #1;
        last_l = out_l;
        chk(last_l == 16'sd20000, "primed FIFO delivers");
        @(negedge clk); flush = 1; @(negedge clk); flush = 0; #1;
        chk(out_l == last_l || out_l == ref_glide(last_l), "flush does not clear the output register");
        ticks(3); @(posedge clk); #1;
        chk(out_l != 0 && out_l < last_l, "after a flush the held value glides, not jumps");
        chk(!underrun, "unprimed ticks never flag an underrun");

        // a tick in the same clock as a flush leaves the output register untouched
        for (i = 0; i < DEPTH/2 + 4; i = i + 1) put(16'sd20000, 16'sd20000);
        @(negedge clk); while (!(tick && adv)) @(negedge clk);
        @(posedge clk); #1;
        last_l = out_l;
        while (!tick) @(negedge clk);
        @(negedge clk); while (!tick) @(negedge clk);
        flush = 1; #1;
        @(posedge clk); #1;
        flush = 0;
        chk(out_l == last_l || out_l == 16'sd20000, "tick coinciding with flush neither pops nor glides");

        if (errors == 0) $display("PASSED"); else $display("FAILED %0d", errors);
        $finish;
    end
    initial begin #50000000; $display("TIMEOUT"); $finish; end
endmodule
`default_nettype wire
