// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// Testbench for tgt_cmd (APF target-command issuer). Written from the contract in
// src/fpga/core/tgt_cmd.v. A small behavioural model plays the bridge: it detects the rising
// edge of a t_* line, clears done, raises ack for a few cycles, then sets done with a result.
`timescale 1ns/1ps
module tb_tgt_cmd;
    reg clk_sys = 0, clk_74a = 0;
    always #6.9  clk_sys = ~clk_sys;     // ~72 MHz
    always #6.73 clk_74a = ~clk_74a;     // ~74.25 MHz, unrelated phase

    reg rst_sys = 1, go = 0;
    reg [2:0] cmd_sel = 0;
    wire busy, done; wire [7:0] seq; wire [2:0] err;
    wire t_read, t_openfile, t_getfile, t_write, t_flush;
    reg  t_ack = 0, t_done = 0; reg [2:0] t_err = 0;

    tgt_cmd dut (.clk_sys(clk_sys), .rst_sys(rst_sys), .clk_74a(clk_74a), .go(go), .cmd_sel(cmd_sel),
                 .busy(busy), .done(done), .seq(seq), .err(err),
                 .t_read(t_read), .t_openfile(t_openfile), .t_getfile(t_getfile), .t_write(t_write), .t_flush(t_flush),
                 .t_ack(t_ack), .t_done(t_done), .t_err(t_err));

    // ---- bridge model ----
    reg [2:0] m_err = 0;          // result the next command returns
    integer   m_delay = 5;        // cycles from edge to ack
    integer   m_work = 8;         // cycles ack stays up before done
    reg       m_noack = 0;        // skip the ack (done only)
    reg [4:0] lines, lines_q = 0;
    integer   m_cmds = 0;
    reg [4:0] m_last = 0;
    integer   viol = 0;           // a line that rose while the model was busy
    reg       m_busy = 0;
    always @(posedge clk_74a) begin
        lines   <= {t_flush, t_write, t_getfile, t_openfile, t_read};
    end
    always @(posedge clk_74a) begin
        lines_q <= lines;
        if (!m_busy && (lines & ~lines_q) != 0) begin
            m_busy <= 1; m_cmds <= m_cmds + 1; m_last <= lines & ~lines_q;
            if ($countones(lines & ~lines_q) != 1) viol <= viol + 1;
            fork : cmdproc
                begin
                    t_done <= 0;
                    repeat (m_delay) @(posedge clk_74a);
                    if (!m_noack) begin t_ack <= 1; repeat (m_work) @(posedge clk_74a); t_ack <= 0; end
                    else repeat (m_work) @(posedge clk_74a);
                    t_err <= m_err; t_done <= 1;
                    repeat (2) @(posedge clk_74a);
                    m_busy <= 0;
                end
            join_none
        end else if (m_busy && (lines & ~lines_q) != 0) viol <= viol + 1;
    end

    integer fails = 0;
    task check(input cond, input [511:0] what);
        begin if (!cond) begin fails = fails + 1; $display("FAIL: %0s (t=%0t)", what, $time); end end
    endtask

    task pulse_go(input [2:0] sel);
        begin
            @(posedge clk_sys); cmd_sel <= sel; go <= 1;
            @(posedge clk_sys); go <= 0;
        end
    endtask

    task wait_idle;
        integer n;
        begin repeat (3) @(posedge clk_sys); n = 0; while (busy && n < 2000) begin @(posedge clk_sys); n = n + 1; end
              check(!busy, "busy cleared (timeout)"); repeat (4) @(posedge clk_sys); end
    endtask

    task run_cmd(input [2:0] sel, input [4:0] expect_line, input [2:0] res);
        reg [7:0] s0; integer c0;
        begin
            m_err = res; s0 = seq; c0 = m_cmds;
            pulse_go(sel);
            repeat (2) @(posedge clk_sys);
            check(busy, "busy after go");
            wait_idle;
            check(seq == s0 + 8'd1, "seq incremented once");
            check(err == res, "err matches bridge result");
            check(done, "done set");
            check(m_cmds == c0 + 1, "exactly one bridge command");
            check(m_last == expect_line, "correct t_ line");
            check({t_flush,t_write,t_getfile,t_openfile,t_read} == 5'd0, "lines released");
        end
    endtask

    integer i, pw; reg [7:0] s;
    initial begin
        repeat (6) @(posedge clk_sys); rst_sys <= 0; repeat (6) @(posedge clk_sys);
        check(!busy && !done && seq == 0 && err == 0, "reset state");

        run_cmd(3'd0, 5'b00001, 3'd0);
        run_cmd(3'd1, 5'b00010, 3'd0);
        run_cmd(3'd2, 5'b00100, 3'd0);
        run_cmd(3'd3, 5'b01000, 3'd0);
        run_cmd(3'd4, 5'b10000, 3'd0);
        run_cmd(3'd0, 5'b00001, 3'd5);          // error code carried
        run_cmd(3'd2, 5'b00100, 3'd0);          // done stays set across commands, err returns to 0

        // an accepted go clears done; completion sets it again
        m_err = 0; pulse_go(3'd1); repeat (3) @(posedge clk_sys);
        check(!done && busy, "done cleared while next command runs"); wait_idle; check(done, "done set again");

        // go while busy is ignored
        s = seq; m_cmds = 0; pulse_go(3'd0); repeat (2) @(posedge clk_sys);
        pulse_go(3'd3); wait_idle;
        check(m_cmds == 1 && m_last == 5'b00001 && seq == s + 8'd1, "go while busy ignored");

        // selectors 5..7 behave like read
        run_cmd(3'd5, 5'b00001, 3'd0);
        run_cmd(3'd6, 5'b00001, 3'd0);
        run_cmd(3'd7, 5'b00001, 3'd0);

        // t_* line is a one-period pulse, independent of the ack
        m_delay = 40; m_work = 10; m_err = 0; pulse_go(3'd1);
        pw = 0; for (i = 0; i < 20; i = i + 1) begin @(posedge clk_74a); if (t_openfile) pw = pw + 1; end
        check(pw == 1 && busy, "t_openfile is a single-clk_74a pulse");
        wait_idle; m_delay = 5; m_work = 8;

        // bridge that finishes without ever showing an ack
        m_noack = 1; run_cmd(3'd0, 5'b00001, 3'd2); m_noack = 0;

        // slow and fast bridge timings
        m_delay = 40; m_work = 60; run_cmd(3'd4, 5'b10000, 3'd1);
        m_delay = 1;  m_work = 1;  run_cmd(3'd3, 5'b01000, 3'd0);

        // seq wraps modulo 256
        m_delay = 2; m_work = 2;
        for (i = 0; i < 260; i = i + 1) begin
            s = seq; pulse_go(3'd0); wait_idle;
            if (seq != s + 8'd1) begin fails = fails + 1; $display("FAIL: seq step at %0d", i); i = 1000; end
        end

        // reset clears the sys-side state
        rst_sys <= 1; repeat (3) @(posedge clk_sys); rst_sys <= 0; repeat (3) @(posedge clk_sys);
        check(!busy && !done && seq == 0 && err == 0, "reset clears busy/done/seq/err");
        m_delay = 5; m_work = 8;
        run_cmd(3'd1, 5'b00010, 3'd0);
        check(seq == 8'd1, "seq restarts after reset");

        check(viol == 0, "bridge saw only clean single-line rising edges");
        if (fails == 0) $display("tb_tgt_cmd: PASS");
        else begin $display("tb_tgt_cmd: %0d FAILURES", fails); $fatal(1); end
        $finish;
    end

    initial begin #20_000_000; $display("tb_tgt_cmd: TIMEOUT"); $fatal(1); end
endmodule
