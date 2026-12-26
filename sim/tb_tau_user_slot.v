// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// The 128 KiB user-state slot (src/fpga/core/tau_user_slot.sv) behind the REAL PSRAM controller (tau_psram_probe + tau_psram_async) and the strict chip model.
//   1  power-up: controller reset released, the CPU stays in reset
//   2  BOOT: the Pocket writes file F1 (32,768 random words, one word every WGAP clk_74a cycles)
//   3  RUN (cpu_reset low): "firmware" through the CPU window: reads every word back (must be F1 byte-swapped to memcpy order), then rewrites every 7th word, reading some words while the slot is idle
//   4  QUIT: cpu_reset high; after SETTLE us the Pocket reads the file, N+1 transactions, one word late, a transaction every RGAP cycles (clk_74a): must be F2 exactly, with 0 misses and 0 FIFO overruns
//   5  the extra cases, one bit each in CASES (all on by default; a case can be run alone):
//      bit 0  a SECOND DELIVERY of the file in the same reset: the "file loaded" flag (status bit 15) is still set, and the second file is the one in memory
//      bit 1  the Pocket reads the WHOLE SLOT WHILE THE CPU RUNS (no 00A0), then a normal Quit follows: the Quit read-out must be exact (the prefetch stood near the end of the file when the reset began)
//      bit 2  RE-READ from word 0 in the same reset, after a whole and after a partial read-out: exact, no miss
//      bit 3  SHORT RESET PULSES (670, 1000, 1500 clk_sys cycles; the prefetch is still in its first blocks when they end), then a Quit after a long and after a very short CPU run
//      bit 4  SLEEP: 00A0 with the CPU running and hammering the window (other PSRAM words and the file's second half): the read-out has no miss, its first half is exact, every word of its second
//             half is the old or the new one, the PSRAM holds what the CPU wrote; a second 00A0 and then a Quit serve the new words
//   6  (JUMP=1) a second read-out: sequential from 0 to block 5, then a jump to block 100 and on to the end: the words at the jump are BADBAD01 and counted as misses, and from two blocks after the jump on the file is correct again
// The memory is the chip model, so the controller's real timing (about 30 clocks per word) and its owner lock with the window are what is exercised.
`timescale 1ns/1ps
`default_nettype none
module tb_tau_user_slot;
    parameter BUG   = 0;
    parameter WGAP  = 75;     // clk_74a cycles between bridge writes
    parameter RGAP  = 75;     // clk_74a cycles between bridge read transactions
    parameter NB    = 4;
    parameter JUMP  = 1;
    parameter SETTLE_US = 20;
    parameter CASES = 31;     // which extra cases run (see 5 above)
    parameter HGAP  = (RGAP >= 75) ? 0 : 200;    // clk_sys cycles between the hammering CPU's window operations in the sleep case (0: its request is never low)
    reg clk_sys = 0, clk_74a = 0;
    always #7.5 clk_sys = ~clk_sys;          // 66.7 MHz
    always #6.734 clk_74a = ~clk_74a;
    reg rst_ctl = 1, cpu_reset = 1, ss = 0;

    reg [31:0] baddr = 0, bwd = 0; reg brd = 0, bwr = 0;
    wire [31:0] brdata;
    wire        s_req, s_burst, s_we, s_done, mem_idle;
    wire [22:0] s_word;
    wire [31:0] s_wdata, s_rdata, st1, st2;
    wire [3:0]  s_be;
    reg         win_req = 0, win_we = 0; reg [22:0] win_word = 0; reg [31:0] win_wdata = 0;
    wire        win_done, win_guard; wire [31:0] win_rdata;
    wire [21:16] a0, a1;  wire [15:0] dq0, dq1;
    wire adv0, adv1, ce00, ce01, ce10, ce11, oe0, oe1, we0, we1, ub0, ub1, lb0, lb1, clk0, clk1, cre0, cre1;

    tau_user_slot #(.REGION(4'h5), .BASE_WORD(23'h280000), .NB(NB), .BUG(BUG)) slot (
        .clk_74a(clk_74a), .bridge_addr(baddr), .bridge_rd(brd), .bridge_wr(bwr), .bridge_wr_data(bwd), .bridge_rdata(brdata), .savestate_start(ss),
        .clk_sys(clk_sys), .cpu_reset(cpu_reset), .s_req(s_req), .s_burst(s_burst), .s_we(s_we), .s_word(s_word), .s_wdata(s_wdata), .s_be(s_be), .s_done(s_done), .s_rdata(s_rdata),
        .mem_idle(mem_idle), .status(st1), .status2(st2));
    tau_psram_probe #(.INIT_CYC(100), .WIN_PRESENT(1)) psram (
        .clk(clk_sys), .rst(cpu_reset), .rst_ctl(rst_ctl), .xm_reg(8'd0), .xm_wr(1'b0), .xm_wdata(32'd0), .xm_rdata(),
        .win_req(win_req), .win_we(win_we), .win_word(win_word), .win_wdata(win_wdata), .win_be(4'hF), .win_done(win_done), .win_rdata(win_rdata), .win_guard(win_guard),
        .slot_req(s_req), .slot_burst(s_burst && BUG != 11), .slot_we(s_we), .slot_word(s_word), .slot_wdata(s_wdata), .slot_be(s_be), .slot_done(s_done), .slot_rdata(s_rdata), .ctl_idle(mem_idle), .slot_st1(st1), .slot_st2(st2),
        .cram0_a(a0), .cram0_dq(dq0), .cram0_wait(1'b1), .cram0_clk(clk0), .cram0_adv_n(adv0), .cram0_cre(cre0), .cram0_ce0_n(ce00), .cram0_ce1_n(ce01), .cram0_oe_n(oe0),
        .cram0_we_n(we0), .cram0_ub_n(ub0), .cram0_lb_n(lb0),
        .cram1_a(a1), .cram1_dq(dq1), .cram1_wait(1'b1), .cram1_clk(clk1), .cram1_adv_n(adv1), .cram1_cre(cre1), .cram1_ce0_n(ce10), .cram1_ce1_n(ce11), .cram1_oe_n(oe1),
        .cram1_we_n(we1), .cram1_ub_n(ub1), .cram1_lb_n(lb1));
    wire drv0, drv1, gt0, gt1;
    psram_chip_model #(.NAME("chip0"), .EARLY_FILL(16'h0000)) c0 (.a(a0), .dq(dq0), .adv_n(adv0), .ce0_n(ce00), .ce1_n(ce01), .oe_n(oe0), .we_n(we0), .ub_n(ub0), .lb_n(lb0), .drv_en(drv0), .guard_touched(gt0));
    psram_chip_model #(.NAME("chip1"), .EARLY_FILL(16'h0000)) c1 (.a(a1), .dq(dq1), .adv_n(adv1), .ce0_n(ce10), .ce1_n(ce11), .oe_n(oe1), .we_n(we1), .ub_n(ub1), .lb_n(lb1), .drv_en(drv1), .guard_touched(gt1));

    function [31:0] sw(input [31:0] d); sw = {d[7:0], d[15:8], d[23:16], d[31:24]}; endfunction
    reg [31:0] f1 [0:32767];     // bridge order (first byte in bits 31:24)
    reg [31:0] f2 [0:32767];
    reg [31:0] got [0:32767];
    integer errors = 0, i, k, bad, pw, pg, hn, fresh;
    reg [31:0] lfsr = 32'h1badc0de;
    function [31:0] nxt(input [31:0] x); begin x = x ^ (x << 13); x = x ^ (x >> 17); x = x ^ (x << 5); nxt = x; end endfunction

    task bwrite(input integer idx, input [31:0] d);
        begin
            @(posedge clk_74a); baddr <= 32'h50000000 + idx*4; bwd <= d; bwr <= 1;
            @(posedge clk_74a); bwr <= 0; repeat (WGAP - 2) @(posedge clk_74a);
        end
    endtask
    task win_op(input we, input integer widx, input [31:0] d, output [31:0] q);
        begin
            @(posedge clk_sys); win_word <= 23'h280000 + widx; win_we <= we; win_wdata <= d; win_req <= 1;
            @(posedge clk_sys); while (!win_done) @(posedge clk_sys);
            q = win_rdata; win_req <= 0; repeat (3) @(posedge clk_sys);
        end
    endtask
    task quit_read(input integer jump_from_blk, input integer jump_to_blk); quit_read_n(32768, jump_from_blk, jump_to_blk); endtask
    task quit_read_n(input integer n, input integer jump_from_blk, input integer jump_to_blk);      // transactions until the address passes word n; the word of strobe t-1 is sampled in transaction t
        integer a, prev_a, first;
        begin
            a = 0; prev_a = 0; first = 1;
            while (prev_a < n) begin
                @(posedge clk_74a); baddr <= 32'h50000000 + a*4;
                repeat (4) @(posedge clk_74a);
                if (!first && prev_a < n) got[prev_a] = brdata;
                first = 0;
                brd <= 1; @(posedge clk_74a); brd <= 0; repeat (RGAP - 6) @(posedge clk_74a);
                prev_a = a;
                a = a + 1;
                if (jump_from_blk >= 0 && a == jump_from_blk*16) a = jump_to_blk*16;
            end
        end
    endtask
    task clear_got; for (i = 0; i < 32768; i = i + 1) got[i] = 32'hDEADDEAD; endtask
    reg [15:0] m0, ns0;
    task expect_n(input integer n, input [639:0] what);      // the first n words read are f2, and no miss since m0 was taken
        begin
            bad = 0; for (i = 0; i < n; i = i + 1) if (got[i] !== f2[i]) begin if (bad < 3) $display("  word %0d: got %08x want %08x", i, got[i], f2[i]); bad = bad + 1; end
            repeat (200) @(posedge clk_sys);
            if (bad != 0 || st1[31:16] !== m0) begin $display("FAIL: %0s: %0d of %0d words wrong, %0d misses", what, bad, n, st1[31:16] - m0); errors = errors + 1; end
            else $display("ok: %0s: %0d words exact, 0 misses", what, n);
            stop_mutant;
        end
    endtask
    task stop_mutant; if (BUG != 0 && errors != 0) begin $display("FAILED: %0d errors (mutant run, stopped at the first)", errors); $finish; #1; end endtask
    task sleep_cmd; begin @(posedge clk_74a); ss <= 1; repeat (4) @(posedge clk_74a); ss <= 0; repeat (SETTLE_US * 74) @(posedge clk_74a); end endtask
    // the CPU of the sleep case: window writes without a pause, alternately far from the file and into the file's second half (the generation the firmware is writing)
    reg hammer = 0; reg hammer_idle = 1; integer hk = 0, hc = 0;
    reg [31:0] f3 [0:32767];
    always @(posedge clk_sys) if (!hammer_idle || hammer) begin
        hammer_idle <= 0;
        if (hc != 0) hc = hc - 1;
        else if (!win_req || win_done) begin
            if (win_req) hk = hk + 1;
            if (!hammer) begin win_req <= 0; hammer_idle <= 1; end
            else if (HGAP != 0 && win_req) begin win_req <= 0; hc = HGAP; end
            else begin
                win_req <= 1; win_we <= 1;
                if (hk[0]) begin win_word <= 23'h280000 + 16384 + ((hk >> 1) * 5) % 16384; win_wdata <= sw(f3[16384 + ((hk >> 1) * 5) % 16384]); end
                else begin win_word <= 23'h100000 + (hk >> 1) % 4096; win_wdata <= 32'hC0DE0000 + (hk >> 1) % 4096; end
            end
        end
    end
    reg [31:0] q32;
    initial begin
        for (i = 0; i < 32768; i = i + 1) begin lfsr = nxt(lfsr); f1[i] = lfsr; f2[i] = lfsr; end
        repeat (10) @(posedge clk_sys); rst_ctl <= 0;
        repeat (400) @(posedge clk_sys);
        // BOOT
        if (CASES & 1) for (i = 0; i < 32768; i = i + 1) bwrite(i, ~f1[i]);
        for (i = 0; i < 32768; i = i + 1) begin
            if (i == 32767 && !(CASES & 1)) begin
                repeat (50) @(posedge clk_74a);
                if (st1[15] !== 1'b0) begin $display("FAIL: the file counts as loaded before its last word"); errors = errors + 1; end
            end
            bwrite(i, f1[i]);
        end
        repeat (2000) @(posedge clk_74a);
        $display("boot written: wr %0d overruns %0d", st1[15:0], st2[31:16]);
        if (st1[15:0] !== 16'd32768 || st2[31:16] !== 16'd0) begin $display("FAIL: boot counters wr %0d overrun %0d", st1[15:0], st2[31:16]); errors = errors + 1; end
        else if (CASES & 1) $display("ok: a second delivery leaves the file-loaded flag set");
        stop_mutant;
        // RUN: the firmware reads everything back through the window, then rewrites every 7th word
        @(posedge clk_sys); cpu_reset <= 0; repeat (50) @(posedge clk_sys);
        bad = 0;
        for (i = 0; i < 32768; i = i + 97) begin win_op(0, i, 0, q32); if (q32 !== sw(f1[i])) bad = bad + 1; end
        if (bad != 0) begin $display("FAIL: window read-back of the booted file: %0d bad words (want memcpy order)", bad); errors = errors + 1; end else $display("ok: the booted file is in PSRAM in memcpy order (spot check, step 97)");
        for (i = 0; i < 32768; i = i + 7) begin lfsr = nxt(lfsr); f2[i] = lfsr; win_op(1, i, sw(lfsr), q32); end
        if (CASES & 2) quit_read(-1, 0);          // the Pocket reads the slot with the CPU running and no 00A0: nothing useful can be answered, but the next Quit must not suffer
        // QUIT
        m0 = st1[31:16]; ns0 = st2[15:0]; clear_got;
        @(posedge clk_sys); cpu_reset <= 1;
        repeat (SETTLE_US * 67) @(posedge clk_sys);
        quit_read(-1, 0);
        bad = 0; for (i = 0; i < 32768; i = i + 1) if (got[i] !== f2[i]) begin if (bad < 3) $display("  word %0d: got %08x want %08x", i, got[i], f2[i]); bad = bad + 1; end
        repeat (200) @(posedge clk_sys);
        if (bad != 0 || st1[31:16] !== m0 || st2[15:0] !== ns0) begin $display("FAIL: quit read-out: %0d bad words, misses %0d, non-sequential %0d", bad, st1[31:16] - m0, st2[15:0] - ns0); errors = errors + 1; end
        else $display("ok: the whole file read out at Quit equals what the firmware left (RGAP %0d, NB %0d), 0 misses", RGAP, NB);
        stop_mutant;
        if (CASES & 4) begin
            m0 = st1[31:16]; clear_got; quit_read_n(400, -1, 0); expect_n(400, "re-read from word 0 in the same reset");
            repeat (RGAP >= 75 ? 100 : 2000) @(posedge clk_74a);         // at the stress pace the fetch still in flight must end first, or block 1 comes a word or two late
            m0 = st1[31:16]; clear_got; quit_read_n(200, -1, 0); expect_n(200, "re-read after a partial read-out");
        end
        if (CASES & 8) for (pg = 0; pg < 2; pg = pg + 1) for (pw = 0; pw < 3; pw = pw + 1) begin
            @(posedge clk_sys); cpu_reset <= 0; repeat (3000) @(posedge clk_sys);
            cpu_reset <= 1; repeat (pw == 0 ? 670 : pw == 1 ? 1000 : 1500) @(posedge clk_sys);
            cpu_reset <= 0; repeat (pg == 0 ? 2000 : 60) @(posedge clk_sys);
            cpu_reset <= 1; repeat (SETTLE_US * 67) @(posedge clk_sys);
            $display("short reset pulse of %0d cycles, CPU run of %0d", pw == 0 ? 670 : pw == 1 ? 1000 : 1500, pg == 0 ? 2000 : 60);
            m0 = st1[31:16]; clear_got; quit_read_n(200, -1, 0); expect_n(200, "Quit after a short reset pulse");
        end
        if (CASES & 16) begin
            for (i = 0; i < 32768; i = i + 1) begin lfsr = nxt(lfsr); f3[i] = lfsr; end
            @(posedge clk_sys); cpu_reset <= 0; repeat (3000) @(posedge clk_sys);
            m0 = st1[31:16]; clear_got; hammer <= 1; sleep_cmd; quit_read(-1, 0);
            hammer <= 0; @(posedge clk_sys); while (!hammer_idle) @(posedge clk_sys);
            hn = hk; fresh = 0; bad = 0;
            for (i = 0; i < 16384; i = i + 1) if (got[i] !== f2[i]) bad = bad + 1;
            for (i = 16384; i < 32768; i = i + 1) if (got[i] === f3[i]) fresh = fresh + 1; else if (got[i] !== f2[i]) bad = bad + 1;
            for (k = 0; k < hn; k = k + 1) if (k[0]) f2[16384 + ((k >> 1) * 5) % 16384] = f3[16384 + ((k >> 1) * 5) % 16384];
            repeat (200) @(posedge clk_sys);
            if (bad != 0 || st1[31:16] !== m0) begin $display("FAIL: sleep read-out: %0d bad words, misses %0d (the CPU did %0d window writes)", bad, st1[31:16] - m0, hn); errors = errors + 1; end
            else $display("ok: the read-out at sleep is complete with the CPU running (%0d window writes meanwhile, %0d words already new), 0 misses", hn, fresh);
            bad = 0;
            for (i = 0; i < 32768; i = i + 41) begin win_op(0, i, 0, q32); if (q32 !== sw(f2[i])) bad = bad + 1; end
            for (i = 0; i < 4096 && i < (hn >> 1); i = i + 37) begin win_op(0, -23'h180000 + i, 0, q32); if (q32 !== 32'hC0DE0000 + i) bad = bad + 1; end
            if (bad != 0) begin $display("FAIL: after the sleep read-out %0d PSRAM words are not what the CPU wrote", bad); errors = errors + 1; end else $display("ok: the PSRAM holds what the CPU wrote");
            stop_mutant;
            win_op(1, 3, sw(~f2[3]), q32); f2[3] = ~f2[3];
            m0 = st1[31:16]; clear_got; sleep_cmd; quit_read_n(200, -1, 0); expect_n(200, "a second 00A0 serves the new words");
            win_op(1, 5, sw(~f2[5]), q32); f2[5] = ~f2[5];
            @(posedge clk_sys); cpu_reset <= 1; repeat (SETTLE_US * 67) @(posedge clk_sys);
            m0 = st1[31:16]; clear_got; quit_read_n(200, -1, 0); expect_n(200, "a Quit after a sleep serves the new words");
        end
        if (JUMP) begin
            m0 = st1[31:16]; ns0 = st2[15:0];
            // second read-out after another CPU run: sequential to block 5, jump to block 100
            @(posedge clk_sys); cpu_reset <= 0; repeat (200) @(posedge clk_sys); cpu_reset <= 1; repeat (SETTLE_US * 67) @(posedge clk_sys);
            for (i = 0; i < 32768; i = i + 1) got[i] = 32'hDEADDEAD;
            quit_read(5, 100);
            // words before the jump are right; at the jump some are misses; from block 100+2 on they are right again
            bad = 0; for (i = 0; i < 5*16; i = i + 1) if (got[i] !== f2[i]) bad = bad + 1;
            for (i = ((RGAP >= 75) ? 102 : 106)*16; i < 32768; i = i + 1) if (got[i] !== f2[i]) begin if (bad < 8) $display("  jump read-out: word %0d (block %0d) got %08x want %08x", i, i/16, got[i], f2[i]); bad = bad + 1; end      // recovery: 2 blocks at the real pace (75); at a stress pace near the PSRAM fetch rate (40) the stream needs about 4 (the data is never wrong, only BADBAD01 misses)
            if (bad != 0) begin $display("FAIL: jump read-out: %0d bad words outside the recovery window", bad); errors = errors + 1; end
            if (got[100*16] !== 32'hBADBAD01) begin $display("FAIL: the first word after the jump is %08x, want BADBAD01", got[100*16]); errors = errors + 1; end
            repeat (200) @(posedge clk_sys);
            if (st1[31:16] - m0 < 16'd1 || st2[15:0] - ns0 < 16'd1) begin $display("FAIL: the jump was not counted: misses %0d non-sequential %0d", st1[31:16], st2[15:0]); errors = errors + 1; end
            else $display("ok: a jump is counted (misses %0d, non-sequential %0d) and the stream recovers", st1[31:16] - m0, st2[15:0] - ns0);
        end
        if (errors == 0) $display("PASSED: tb_tau_user_slot"); else $display("FAILED: %0d errors", errors);
        $finish;
    end
    initial begin #3_000_000_000; $display("FAIL: timeout"); $finish; end
endmodule
