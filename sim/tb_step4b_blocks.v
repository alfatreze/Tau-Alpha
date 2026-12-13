// SPDX-License-Identifier: Apache-2.0
// Copyright 2026 alfatreze
// Bench for src/fpga/core/tau_target_block.vh and tau_settings_block.vh (break-away step 4b, B-1276).
// The harness declares the signals the blocks expect from their surroundings, with the
// same kinds and widths as core_top.v / core_game.vh (regs where core_top has regs), and
// `includes both blocks in one module scope, as core_game.vh does.
//
// Run (repo root):
//   iverilog -g2012 -Isrc/fpga/core -o /tmp/tb4b sim/tb_step4b_blocks.v src/fpga/core/tgt_cmd.v && vvp /tmp/tb4b
`timescale 1ns/1ps
`default_nettype none

module step4b_harness (
    input  wire        clk_sys,
    input  wire        clk_74a,
    input  wire        cpu_reset,
    // SoC side (core_game.vh section of wires driven by u_soc)
    input  wire        soc_tgt_go,
    input  wire [2:0]  soc_tgt_cmd_sel,
    input  wire [4:0]  soc_set_idx,
    input  wire        soc_set_wr,
    input  wire [31:0] soc_set_wdata,
    output wire [31:0] soc_set_rdata,
    input  wire [9:0]  soc_dt_addr,
    input  wire        soc_dt_wren,
    input  wire [31:0] soc_dt_wdata,
    input  wire [15:0] soc_tgt_id,
    input  wire [31:0] soc_tgt_slotoffset, soc_tgt_bridgeaddr, soc_tgt_length,
    output wire        soc_tgt_busy, soc_tgt_done,
    output wire [7:0]  soc_tgt_seq,
    output wire [2:0]  soc_tgt_err,
    // core_top side
    input  wire [31:0] bridge_addr,
    input  wire        bridge_wr,
    input  wire [31:0] bridge_wr_data,
    output wire [31:0] set_bridge_rd_data,
    output reg         target_dataslot_read,
    output reg         target_dataslot_write,
    output reg         target_dataslot_flush,
    output reg         target_dataslot_getfile,
    output reg         target_dataslot_openfile,
    input  wire        target_dataslot_ack,
    input  wire        target_dataslot_done,
    input  wire [2:0]  target_dataslot_err,
    output reg  [15:0] target_dataslot_id,
    output reg  [31:0] target_dataslot_slotoffset,
    output reg  [31:0] target_dataslot_bridgeaddr,
    output reg  [31:0] target_dataslot_length,
    output wire [31:0] target_buffer_param_struct,
    output wire [31:0] target_buffer_resp_struct,
    output wire [9:0]  datatable_addr,
    output wire        datatable_wren,
    output wire [31:0] datatable_data
);
`include "tau_target_block.vh"
`include "tau_settings_block.vh"
endmodule

module tb_step4b;
    reg clk_sys = 0, clk_74a = 0;
    always #8.333 clk_sys = ~clk_sys;   // 60 MHz
    always #6.734 clk_74a = ~clk_74a;   // 74.25 MHz

    reg cpu_reset = 1;
    reg soc_tgt_go = 0; reg [2:0] soc_tgt_cmd_sel = 0;
    reg [4:0] soc_set_idx = 0; reg soc_set_wr = 0; reg [31:0] soc_set_wdata = 0;
    reg [9:0] soc_dt_addr = 0; reg soc_dt_wren = 0; reg [31:0] soc_dt_wdata = 0;
    reg [15:0] soc_tgt_id = 0; reg [31:0] soc_tgt_slotoffset = 0, soc_tgt_bridgeaddr = 0, soc_tgt_length = 0;
    reg [31:0] bridge_addr = 0, bridge_wr_data = 0; reg bridge_wr = 0;
    reg t_ack = 0, t_done = 0; reg [2:0] t_err = 0;

    wire [31:0] soc_set_rdata, set_bridge_rd_data, pstruct, rstruct, dt_data;
    wire soc_tgt_busy, soc_tgt_done, dt_wren; wire [7:0] soc_tgt_seq; wire [2:0] soc_tgt_err;
    wire [9:0] dt_addr;
    wire l_read, l_write, l_flush, l_getfile, l_openfile;
    wire [15:0] p_id; wire [31:0] p_off, p_adr, p_len;

    step4b_harness h (
        .clk_sys(clk_sys), .clk_74a(clk_74a), .cpu_reset(cpu_reset),
        .soc_tgt_go(soc_tgt_go), .soc_tgt_cmd_sel(soc_tgt_cmd_sel),
        .soc_set_idx(soc_set_idx), .soc_set_wr(soc_set_wr), .soc_set_wdata(soc_set_wdata), .soc_set_rdata(soc_set_rdata),
        .soc_dt_addr(soc_dt_addr), .soc_dt_wren(soc_dt_wren), .soc_dt_wdata(soc_dt_wdata),
        .soc_tgt_id(soc_tgt_id), .soc_tgt_slotoffset(soc_tgt_slotoffset), .soc_tgt_bridgeaddr(soc_tgt_bridgeaddr), .soc_tgt_length(soc_tgt_length),
        .soc_tgt_busy(soc_tgt_busy), .soc_tgt_done(soc_tgt_done), .soc_tgt_seq(soc_tgt_seq), .soc_tgt_err(soc_tgt_err),
        .bridge_addr(bridge_addr), .bridge_wr(bridge_wr), .bridge_wr_data(bridge_wr_data), .set_bridge_rd_data(set_bridge_rd_data),
        .target_dataslot_read(l_read), .target_dataslot_write(l_write), .target_dataslot_flush(l_flush),
        .target_dataslot_getfile(l_getfile), .target_dataslot_openfile(l_openfile),
        .target_dataslot_ack(t_ack), .target_dataslot_done(t_done), .target_dataslot_err(t_err),
        .target_dataslot_id(p_id), .target_dataslot_slotoffset(p_off), .target_dataslot_bridgeaddr(p_adr), .target_dataslot_length(p_len),
        .target_buffer_param_struct(pstruct), .target_buffer_resp_struct(rstruct),
        .datatable_addr(dt_addr), .datatable_wren(dt_wren), .datatable_data(dt_data));

    integer fails = 0, checks = 0;
    task check(input cond, input [8*80-1:0] what);
        begin checks = checks + 1; if (!cond) begin fails = fails + 1; if (fails < 20) $display("FAIL: %0s (t=%0t)", what, $time); end end
    endtask

    // ================= settings: independent model ==========================
    // A CPU write at clk_sys edge time T is committed at the third clk_74a edge strictly
    // after T (toggle sampled at edges 1, 2, 3 of the synchroniser; commit on edge 3).
    // The model keeps a list of pending CPU writes with the number of 74a edges seen.
    reg [31:0] mdl [0:31];
    reg        mdl_known [0:31];
    integer i;
    initial for (i = 0; i < 32; i = i + 1) mdl_known[i] = 0;

    integer   pend_n = 0;
    integer   pend_edges [0:7];
    reg [4:0] pend_idx   [0:7];
    reg [31:0] pend_dat  [0:7];
    integer n_coll = 0, n_cpu = 0, n_br = 0, n_rd = 0;

    // bench-chosen collision: the bridge process asks for a write on the commit edge
    reg force_coll = 0; reg [4:0] coll_idx_req = 0; reg coll_same = 0;

    always @(posedge clk_sys) if (soc_set_wr) begin
        pend_idx[pend_n] = soc_set_idx; pend_dat[pend_n] = soc_set_wdata; pend_edges[pend_n] = 0; pend_n = pend_n + 1;
    end

    // model update on each clk_74a edge: bridge write first, then committing CPU write (CPU wins, the bridge write of that edge is dropped)
    always @(posedge clk_74a) begin : mdl_upd
        integer k;
        if (bridge_wr && bridge_addr[31:28] == 4'h2 && !(pend_n > 0 && pend_edges[0] == 2)) begin   // a bridge write on the edge a CPU write commits is dropped
            mdl[bridge_addr[6:2]] = bridge_wr_data; mdl_known[bridge_addr[6:2]] = 1; n_br = n_br + 1;
        end
        for (k = 0; k < pend_n; k = k + 1) pend_edges[k] = pend_edges[k] + 1;
        if (pend_n > 0 && pend_edges[0] == 3) begin
            if (bridge_wr && bridge_addr[31:28] == 4'h2) n_coll = n_coll + 1;
            mdl[pend_idx[0]] = pend_dat[0]; mdl_known[pend_idx[0]] = 1; n_cpu = n_cpu + 1;
            for (k = 1; k < pend_n; k = k + 1) begin pend_idx[k-1] = pend_idx[k]; pend_dat[k-1] = pend_dat[k]; pend_edges[k-1] = pend_edges[k]; end
            pend_n = pend_n - 1;
        end
    end

    // compare the whole array after every clk_74a edge (reads are combinational)
    always @(negedge clk_74a) begin : cmp
        integer k;
        for (k = 0; k < 32; k = k + 1) if (mdl_known[k]) begin
            check(h.set_reg[k] === mdl[k], "array vs model");
        end
        if (mdl_known[bridge_addr[6:2]]) begin check(set_bridge_rd_data === mdl[bridge_addr[6:2]], "bridge read"); n_rd = n_rd + 1; end
        if (mdl_known[soc_set_idx])       check(soc_set_rdata === mdl[soc_set_idx], "cpu read");
    end

    // bridge driver (clk_74a): random writes in the 0x2 region and elsewhere, random read
    // addresses; on request, a write that lands on the edge where a CPU write commits.
    task br_cycle;
        reg [31:0] a; integer r;
        begin
            r = $urandom % 8;
            a = {4'h2, 21'($urandom), 5'($urandom), 2'b00};
            if (pend_n > 0 && pend_edges[0] == 2 && ($urandom % 2)) begin
                // next edge commits the CPU write: collide, half the time on the same word
                a[6:2] = ($urandom % 2) ? pend_idx[0] : 5'($urandom);
                bridge_addr <= a; bridge_wr_data <= $urandom; bridge_wr <= 1;
            end else if (r < 3) begin
                bridge_addr <= a; bridge_wr_data <= $urandom; bridge_wr <= 1;
            end else if (r == 3) begin
                a[31:28] = 4'($urandom % 16); if (a[31:28] == 4'h2) a[31:28] = 4'hF;
                bridge_addr <= a; bridge_wr_data <= $urandom; bridge_wr <= 1;   // other region: ignored
            end else begin
                bridge_addr <= a; bridge_wr <= 0;
            end
        end
    endtask

    // ================= target bridge model (core_bridge_cmd-like) ============
    reg [4:0] lines_q = 0; reg [4:0] rise;
    wire [4:0] lines = {l_flush, l_write, l_getfile, l_openfile, l_read};
    reg [4:0] seen_line; reg [15:0] seen_id; reg [31:0] seen_off, seen_adr, seen_len;
    integer m_cmds = 0, m_viol = 0, l_high = 0;
    reg m_busy = 0; reg [2:0] m_err_next = 0;
    always @(posedge clk_74a) begin
        lines_q <= lines;
        if (lines != 0) l_high = l_high + 1; else l_high = 0;
        if (l_high > 1) begin m_viol = m_viol + 1; $display("VIOL wide %b t=%0t", lines, $time); end     // each command line is a one-cycle pulse
        if ((lines & ~lines_q) != 0) begin
            rise = lines & ~lines_q;
            if (m_busy || $countones(rise) != 1) begin m_viol = m_viol + 1; $display("VIOL edge %b %b busy=%b t=%0t", lines, lines_q, m_busy, $time); end
            m_busy <= 1; m_cmds = m_cmds + 1;
            seen_line = lines & ~lines_q; seen_id = p_id; seen_off = p_off; seen_adr = p_adr; seen_len = p_len;
            fork
                begin
                    t_done <= 0;
                    repeat (2 + $urandom % 6) @(posedge clk_74a);
                    t_ack <= 1; repeat (2 + $urandom % 10) @(posedge clk_74a); t_ack <= 0;
                    t_err <= m_err_next; t_done <= 1;
                    m_busy <= 0;
                end
            join_none
        end
    end

    function [4:0] line_for(input [2:0] sel);
        case (sel) 3'd1: line_for = 5'b00010; 3'd2: line_for = 5'b00100; 3'd3: line_for = 5'b01000;
                   3'd4: line_for = 5'b10000; default: line_for = 5'b00001; endcase
    endfunction

    // ================= stimulus ==============================================
    integer n, cmds_ok = 0, t0;
    reg [7:0] seq0; reg [2:0] sel; reg [15:0] eid; reg [31:0] eoff, eadr, elen;
    reg [2:0] eerr;
    initial begin
        if (!$value$plusargs("seed=%d", n)) n = 1;
        void'($urandom(n));
        // constants
        #1;
        check(rstruct === 32'hF8002100, "resp struct = word 64");
        check(pstruct === 32'hF8002200, "param struct = word 128");
        check(rstruct === 32'hF8002000 + 4*64, "resp addr form");
        repeat (5) @(posedge clk_sys);
        cpu_reset <= 0;

        // datatable pass-through
        repeat (200) begin
            @(posedge clk_sys);
            soc_dt_addr <= $urandom; soc_dt_wdata <= $urandom; soc_dt_wren <= $urandom % 2;
            @(negedge clk_sys);
            check(dt_addr === soc_dt_addr && dt_wren === soc_dt_wren && dt_data === soc_dt_wdata, "datatable passthrough");
        end
        soc_dt_wren <= 0;

        // settings: bridge preload, then mixed traffic
        fork
            begin : bridge_drv
                repeat (40) begin @(posedge clk_74a); bridge_addr <= 32'h2000_0000 + 4*(($urandom) % 32); bridge_wr_data <= $urandom; bridge_wr <= 1; end
                repeat (20000) begin @(posedge clk_74a); #0.1; br_cycle; end
                @(posedge clk_74a); bridge_wr <= 0;
            end
            begin : cpu_drv
                repeat (1500) begin
                    repeat (6 + $urandom % 12) @(posedge clk_sys);
                    soc_set_idx <= $urandom; soc_set_wdata <= $urandom; soc_set_wr <= 1;
                    @(posedge clk_sys); soc_set_wr <= 0;
                    if ($urandom % 2) soc_set_idx <= $urandom;   // firmware moves idx to read straight after
                end
            end
        join
        repeat (10) @(posedge clk_74a);
        check(pend_n == 0, "all CPU writes committed");

        // target commands
        repeat (200) begin
            @(posedge clk_sys);
            eid = $urandom; eoff = $urandom; eadr = $urandom; elen = $urandom; sel = $urandom; eerr = $urandom;
            soc_tgt_id <= eid; soc_tgt_slotoffset <= eoff; soc_tgt_bridgeaddr <= eadr; soc_tgt_length <= elen;
            m_err_next = eerr;
            seq0 = soc_tgt_seq;
            @(posedge clk_sys); soc_tgt_go <= 1; soc_tgt_cmd_sel <= sel;
            @(posedge clk_sys); soc_tgt_go <= 0;
            t0 = 0;
            while (soc_tgt_seq == seq0 && t0 < 2000) begin @(posedge clk_sys); t0 = t0 + 1; end
            check(t0 < 2000, "command completed");
            check(seen_line === line_for(sel), "right command line");
            check(seen_id === eid && seen_off === eoff && seen_adr === eadr && seen_len === elen, "params at line rise");
            check(soc_tgt_err === eerr, "err returned");
            check(!soc_tgt_busy && soc_tgt_done, "busy low, done high");
            if (seen_line === line_for(sel)) cmds_ok = cmds_ok + 1;
            repeat ($urandom % 5) @(posedge clk_sys);
        end
        check(m_viol == 0, "bridge model protocol");
        check(m_cmds == 200, "one line pulse per go");

        $display("settings: %0d CPU commits, %0d bridge writes, %0d collisions on the commit edge, %0d bridge reads checked",
                 n_cpu, n_br, n_coll, n_rd);
        $display("target: %0d/200 commands ok; checks %0d, fails %0d", cmds_ok, checks, fails);
        if (fails == 0 && n_coll > 0) $display("PASS"); else $display("FAIL");
        $finish;
    end

    // a collision on the SAME word must leave the CPU value (covered by the model; count it)
    integer n_same = 0;
    always @(posedge clk_74a) if (h.set_cpu_apply && bridge_wr && bridge_addr[31:28] == 4'h2 && bridge_addr[6:2] == h.set_cpu_idx) n_same = n_same + 1;
    final $display("same-word collisions: %0d", n_same);
endmodule
`default_nettype wire
